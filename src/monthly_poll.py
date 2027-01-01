# /// script
# requires-python = ">=3.10"
# dependencies = ["requests"]
# ///
"""Create the monthly poll with main.py and post its public link to Discord.

Run by the CronJob in k8s/cronjob.yaml. Settings come from the environment:

    NUUDEL_MAIL          Required. Author's email address.
    DISCORD_WEBHOOK_URL  Required to create a poll, not for a dry run.
    CREATE               "true" creates and posts the poll, else dry run.
    MONTH                YYYY-MM. Default: two months from now.

Nothing here may print the email address, the webhook URL or a poll link, so
that they do not end up in the cluster's logs.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

MONTHS_DE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
             "August", "September", "Oktober", "November", "Dezember"]
WEBHOOK = re.compile(r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com"
                     r"/api/(?:v[0-9]+/)?webhooks/[0-9]+/[\w-]+/?(?:\?\S*)?",
                     re.ASCII)
ATTEMPTS = 4
MAIN = Path(__file__).with_name("main.py")


def poll_month(text, today):
    """Return (year, month) from YYYY-MM, or two months after today."""
    if text:
        if not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", text):
            raise ValueError("The month must look like YYYY-MM, e.g. 2027-03.")
        return int(text[:4]), int(text[5:])
    index = today.year * 12 + today.month - 1 + 2
    return index // 12, index % 12 + 1


def poll_title(year, month):
    return f"DSA MBO {year} {MONTHS_DE[month - 1]}"


def settings(env, today):
    """Check the environment. Return (create, mail, webhook, month, title)."""
    create = env.get("CREATE") == "true"
    mail = env.get("NUUDEL_MAIL", "").strip()
    webhook = env.get("DISCORD_WEBHOOK_URL", "").strip()
    if not mail:
        sys.exit("NUUDEL_MAIL is missing.")
    if create and not webhook:
        sys.exit("DISCORD_WEBHOOK_URL is missing.")
    if create and not WEBHOOK.fullmatch(webhook):
        sys.exit("DISCORD_WEBHOOK_URL is not a Discord webhook URL.")
    try:
        year, month = poll_month(env.get("MONTH", ""), today)
    except ValueError as e:
        sys.exit(str(e))
    return create, mail, webhook, f"{year}-{month:02}", poll_title(year, month)


def discord_payload(month, link):
    """Build the message for a month given as YYYY-MM."""
    name = MONTHS_DE[int(month[5:]) - 1]
    text = link or "Link nicht gefunden, er steht in der E-Mail von Nuudel."
    return {"content": f"@everyone Umfrage für {name}: {text}",
            # Only @everyone may notify; user and role mentions may not.
            "allowed_mentions": {"parse": ["everyone"]}}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a redirected POST would become a GET and post nothing


def send(webhook, payload):
    parts = urllib.parse.urlsplit(webhook)
    query = dict(urllib.parse.parse_qsl(parts.query), wait="true")
    url = parts._replace(query=urllib.parse.urlencode(query)).geturl()
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "User-Agent": "nuudel-poll-auto-create/1.0"})
    with urllib.request.build_opener(NoRedirect).open(request, timeout=30):
        pass


def post_to_discord(webhook, payload):
    """Post with a few retries. Return whether it worked."""
    for attempt in range(1, ATTEMPTS + 1):
        delay = 5 * attempt
        try:
            send(webhook, payload)
            return True
        except urllib.error.HTTPError as e:
            print(f"Discord attempt {attempt}: HTTP {e.code}")
            if e.code != 429 and e.code < 500:
                return False
            try:
                delay = min(max(float(e.headers.get("Retry-After")), 1), 60)
            except (TypeError, ValueError):
                pass
        except Exception as e:  # the message could contain the webhook URL
            print(f"Discord attempt {attempt}: {type(e).__name__}")
        if attempt < ATTEMPTS:
            time.sleep(delay)
    return False


def run(env, today):
    create, mail, webhook, month, title = settings(env, today)
    print(f"{'Create' if create else 'Dry run'}: {title}", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        link_file = Path(tmp, "public-link.txt")
        command = [sys.executable, str(MAIN), f"--mail={mail}", "--name=Alex",
                   f"--title={title}", f"--month={month}",
                   f"--link-file={link_file}"]
        # Never retry this: a second attempt could create a duplicate poll.
        code = subprocess.run(command + ["--create"] * create).returncode
        if code:
            sys.exit(code)
        if not create:
            return
        link = link_file.read_text(encoding="utf-8").strip()
    if not post_to_discord(webhook, discord_payload(month, link)):
        sys.exit("The poll already exists, only the Discord post failed. Do "
                 "NOT run this again. Share the public link from Nuudel's "
                 "email by hand.")
    print("Discord message posted.")


if __name__ == "__main__":
    run(os.environ, datetime.now(ZoneInfo("Europe/Berlin")).date())
