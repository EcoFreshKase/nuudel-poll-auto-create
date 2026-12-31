#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["requests"]
# ///
"""Create a monthly weekend date poll on Nuudel (Framadate) with plain HTTP.

Dry run (stops at the review page, creates nothing):
    uv run main.py --mail you@example.org --name "Your name" --title "My poll"
Really create the poll:
    uv run main.py --mail you@example.org --name "Your name" --title "My poll" --create
Other month:
    uv run main.py --mail you@example.org --name "Your name" --title "My poll" --month 2027-04

Arguments:
    --mail MAIL    Required. Email address of the poll's author. Nuudel sends
                   the poll links and a notice for each new vote to it.
                   Expects one address, e.g. you@example.org
    --name NAME    Required. Author name given to Nuudel for the poll.
                   Expects text, in quotes if it has spaces.
    --month YYYY-MM
                   Month whose Saturdays and Sundays are offered as dates.
                   Expects year and month, e.g. 2027-04
                   Default: two months after the current month
    --title TITLE  Required. Title of the poll.
                   Expects text, in quotes if it has spaces.
    --create       Really create the poll. Takes no value. Without it, the
                   script stops at the review page and creates nothing.
    --base URL     Address of the Nuudel (Framadate) site to use.
                   Expects a URL with https:// and no slash at the end.
                   Default: https://nuudel.digitalcourage.de
    --link-file PATH
                   For automation with public logs. Prints neither poll link
                   and hides error details that may contain them. After the
                   poll is created, writes only the public link to PATH, or
                   an empty file if that link is not clearly found.
                   Default: off, both links are printed
    -h, --help     Show a short version of this help and exit.

Needs uv, which installs the dependencies listed above on first run.
"""
import argparse
import calendar
import html
import re
import sys
from datetime import date

import requests

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]


def target_month(arg):
    if arg:
        year, month = map(int, arg.split("-"))
        return year, month
    today = date.today()
    index = today.year * 12 + today.month - 1 + 2  # two months ahead
    return index // 12, index % 12 + 1


def weekends(year, month):
    last = calendar.monthrange(year, month)[1]
    days = (date(year, month, d) for d in range(1, last + 1))
    return [d for d in days if d.weekday() >= 5]


def text_of(page):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def post(session, url, data):
    r = session.post(url, data=data, timeout=30)
    r.raise_for_status()
    return r


def safe_public_link(base, admin_url, page):
    """Return the public link, or None unless it is surely not the admin link.

    Nuudel redirects to BASE/ADMIN_ID/admin after creating a poll. Without
    that form the two links cannot be told apart, so nothing is returned.
    """
    host = re.escape(base)
    admin = re.fullmatch(rf"{host}/([A-Za-z0-9-]+)/admin/?", admin_url)
    if not admin:
        return None
    admin_ids = {admin.group(1)}
    admin_ids |= set(re.findall(r"/([A-Za-z0-9-]+)/admin\b", page))
    admin_ids |= set(re.findall(r"\badmin=([A-Za-z0-9-]+)", page))
    ids = set(re.findall(rf'{host}/([A-Za-z0-9-]{{8,}})(?=["\'<\s])', page))
    ids = [i for i in ids if not any(x in i for x in admin_ids)]
    return f"{base}/{ids[0]}" if len(ids) == 1 else None


def safe_error(error):
    """Describe an exception without its message, which can contain URLs."""
    response = getattr(error, "response", None)
    status = f" (HTTP {response.status_code})" if response is not None else ""
    return type(error).__name__ + status


def main():
    ap = argparse.ArgumentParser(
        description="Create a monthly weekend date poll on Nuudel.")
    ap.add_argument("--mail", required=True,
                    help="author's email address, gets the poll links and "
                         "vote notices, e.g. you@example.org")
    ap.add_argument("--name", required=True,
                    help="author name for the poll")
    ap.add_argument("--month", metavar="YYYY-MM",
                    help="month whose weekends are offered, e.g. 2027-04 "
                         "(default: two months after the current month)")
    ap.add_argument("--title", required=True,
                    help="poll title")
    ap.add_argument("--create", action="store_true",
                    help="really create the poll; takes no value "
                         "(default: dry run, creates nothing)")
    ap.add_argument("--base", default="https://nuudel.digitalcourage.de",
                    metavar="URL",
                    help="Nuudel site, with https:// and no slash at the end "
                         "(default: %(default)s)")
    ap.add_argument("--link-file", metavar="PATH",
                    help="print no poll links; write only the public link to "
                         "this file, empty if not found (for public logs)")
    a = ap.parse_args()
    a.submitted = False

    if not a.link_file:
        run(a)
        return
    try:
        run(a)
    except (Exception, KeyboardInterrupt) as e:
        sys.exit(f"Failed: {safe_error(e)}. " + (
            "The poll may already exist. Check the email from Nuudel and do "
            "not run this again before that." if a.submitted
            else "Nothing was created."))


def run(a):
    year, month = target_month(a.month)
    days = weekends(year, month)
    print(f"{a.title}: {', '.join(map(str, days))}")

    s = requests.Session()  # keeps the PHP session cookie between steps
    s.headers.update({"Accept-Language": "en",
                      "User-Agent": "nuudel-poll-auto-create/1.0"})
    step1 = f"{a.base}/create_poll.php?type=date"
    step2 = f"{a.base}/create_date_poll.php"

    s.get(step1, timeout=30).raise_for_status()

    # Step 1: poll details
    r = post(s, step1, {
        "name": a.name, "mail": a.mail, "title": a.title, "description": "",
        "editable": "2",          # voters can change their own vote
        "receiveNewVotes": "on",  # email for each new vote
        "type": "$poll_type",     # sent literally like this by the real form
        "gotostep2": "date",
    })
    if 'name="choixheures"' not in r.text:
        sys.exit("Step 1 was not accepted. Nothing was created.")

    # Step 2: dates, each with one empty time field
    data = []
    for i, d in enumerate(days):
        data += [("days[]", d.isoformat()), (f"horaires{i}[]", "")]
    data.append(("choixheures", "Next"))
    r = post(s, step2, data)
    if 'name="confirmation"' not in r.text:
        sys.exit("Step 2 was not accepted. Nothing was created.")

    review = text_of(r.text)
    missing = [str(d) for d in days
               if f"{MONTHS_EN[d.month - 1]} {d.day}, {d.year}" not in review]
    if missing:
        sys.exit(f"Not on the review page: {missing}. Nothing was created.")

    # Step 3: review. Keep the expiry date that Nuudel suggests.
    tag = re.search(r'<input[^>]*name="enddate"[^>]*>', r.text)
    end = tag and re.search(r'value="([^"]+)"', tag.group())
    if not end:
        sys.exit("No expiry date on the review page. Nothing was created.")
    print(f"Review page OK, expiry date {end.group(1)}")

    if not a.create:
        print("Dry run: nothing created. Add --create to create the poll.")
        return

    # No automatic retry here: a second POST could create a duplicate.
    a.submitted = True
    r = post(s, step2, {"enddate": end.group(1),
                        "confirmation": "confirmation"})
    if r.url.split("?")[0] == step2:
        sys.exit("Still on the creation page. Check your email before retrying.")
    if a.link_file:
        link = safe_public_link(a.base, r.url, r.text)
        with open(a.link_file, "w", encoding="utf-8") as f:
            f.write(link or "")
        print("Poll created. Public link " + (
            "written to the link file." if link
            else "not clearly found, see the email from Nuudel."))
        return
    print(f"Admin link (private): {r.url}")
    host = re.escape(a.base)
    links = set(re.findall(rf'{host}/[A-Za-z0-9-]{{8,}}(?=["\'<\s])', r.text))
    links = [u for u in links if u != r.url]
    print("Public link:", links[0] if len(links) == 1
          else "not clearly found, see the email from Nuudel")


if __name__ == "__main__":
    main()
