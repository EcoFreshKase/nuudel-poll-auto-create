"""Helper for .github/workflows/monthly-poll.yml. Standard library only.

    monthly_poll.py prepare   check inputs and secrets, output month and title
    monthly_poll.py notify    post the public poll link to Discord

All input comes from environment variables. The Actions logs are public, so
nothing here may print the email address, the webhook URL or a poll link.
"""
import json
import os
import re
import sys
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


def fail(message):
    print(f"::error::{message}")
    sys.exit(1)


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


def prepare(env, today):
    create = env.get("CREATE") == "true"
    if create and env.get("RUN_ATTEMPT") != "1":
        fail("This is a re-run, so no poll is created: it could be a "
             "duplicate. Check the email from Nuudel. If there is no poll "
             "yet, start a new run instead.")
    if not env.get("NUUDEL_MAIL", "").strip():
        fail("The repository secret NUUDEL_MAIL is missing.")
    if create:
        webhook = env.get("DISCORD_WEBHOOK_URL", "").strip()
        if not webhook:
            fail("The repository secret DISCORD_WEBHOOK_URL is missing.")
        if not WEBHOOK.fullmatch(webhook):
            fail("The repository secret DISCORD_WEBHOOK_URL is not a Discord "
                 "webhook URL.")
    try:
        year, month = poll_month(env.get("INPUT_MONTH", ""), today)
    except ValueError as e:
        fail(e)
    title = poll_title(year, month)
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"month={year}-{month:02}\ntitle={title}\n")
    print(f"{'Create' if create else 'Dry run'}: {title}")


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


def notify(env):
    link = Path(env["LINK_FILE"]).read_text(encoding="utf-8").strip()
    if not post_to_discord(env["DISCORD_WEBHOOK_URL"].strip(),
                           discord_payload(env["MONTH"], link)):
        sys.exit("The Discord message could not be posted.")
    print("Discord message posted.")


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare(os.environ, datetime.now(ZoneInfo("Europe/Berlin")).date())
    elif sys.argv[1:] == ["notify"]:
        notify(os.environ)
    else:
        sys.exit("Usage: monthly_poll.py prepare|notify")
