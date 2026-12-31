"""Offline tests. Nuudel is a fake server on 127.0.0.1, Discord is mocked.

    uv run --no-project --with requests python -m unittest discover tests
"""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


main = load("main", "main.py")
monthly = load("monthly_poll", ".github/scripts/monthly_poll.py")

PUBLIC = "abcdEFGH12345678"
ADMIN = PUBLIC + "SECRET99"  # Framadate: public ID plus 8 random characters
MAIL = "author@example.org"
HOOK = "https://discord.com/api/webhooks/123/hook-token"


class MonthAndTitle(unittest.TestCase):
    def test_default_month(self):
        for today, expected in [(date(2026, 1, 1), (2026, 3)),
                                (date(2026, 10, 1), (2026, 12)),
                                (date(2026, 11, 1), (2027, 1)),
                                (date(2026, 12, 31), (2027, 2))]:
            self.assertEqual(monthly.poll_month("", today), expected)

    def test_given_month(self):
        self.assertEqual(monthly.poll_month("2027-12", date(2026, 1, 1)),
                         (2027, 12))

    def test_bad_months(self):
        for text in ["2027-13", "2027-00", "2027-3", "27-03", "2027-03\n",
                     " 2027-03", "2027-03; id", "$(id)", "٢٠٢٧-03"]:
            with self.subTest(text), self.assertRaises(ValueError):
                monthly.poll_month(text, date(2026, 1, 1))

    def test_titles(self):
        self.assertEqual(monthly.poll_title(2027, 3), "DSA MBO 2027 März")
        self.assertEqual(monthly.poll_title(2027, 1), "DSA MBO 2027 Januar")
        self.assertEqual(monthly.poll_title(2026, 12), "DSA MBO 2026 Dezember")


class Prepare(unittest.TestCase):
    def prepare(self, **env):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp, "output")
            output.touch()
            log, code = io.StringIO(), 0
            with contextlib.redirect_stdout(log):
                try:
                    monthly.prepare({"GITHUB_OUTPUT": str(output),
                                     "RUN_ATTEMPT": "1", **env},
                                    date(2026, 11, 1))
                except SystemExit as e:
                    code = e.code
            for secret in (MAIL, "hook-token"):
                self.assertNotIn(secret, log.getvalue() + output.read_text())
            return code, log.getvalue(), output.read_text()

    def test_dry_run_needs_no_webhook_and_may_be_rerun(self):
        code, _, output = self.prepare(CREATE="false", NUUDEL_MAIL=MAIL,
                                       RUN_ATTEMPT="2")
        self.assertEqual(code, 0)
        self.assertEqual(output, "month=2027-01\ntitle=DSA MBO 2027 Januar\n")

    def test_create(self):
        code, _, _ = self.prepare(CREATE="true", NUUDEL_MAIL=MAIL,
                                  DISCORD_WEBHOOK_URL=HOOK)
        self.assertEqual(code, 0)

    def test_refusals(self):
        good = {"CREATE": "true", "NUUDEL_MAIL": MAIL,
                "DISCORD_WEBHOOK_URL": HOOK}
        for change, message in [
                ({"RUN_ATTEMPT": "2"}, "re-run"),
                ({"NUUDEL_MAIL": ""}, "NUUDEL_MAIL is missing"),
                ({"DISCORD_WEBHOOK_URL": ""}, "DISCORD_WEBHOOK_URL is missing"),
                ({"DISCORD_WEBHOOK_URL": "https://example.org/hook-token"},
                 "not a Discord webhook"),
                ({"INPUT_MONTH": "2027-13"}, "YYYY-MM")]:
            with self.subTest(message):
                code, log, output = self.prepare(**{**good, **change})
                self.assertEqual((code, output), (1, ""))
                self.assertIn(message, log)


class FakeNuudel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body="", location=None):
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if "/admin" in self.path:
            self.reply(self.server.admin_status, self.server.admin_page)
        else:
            self.reply(200, "form")

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if "gotostep2" in data:
            self.reply(200, '<input name="choixheures">')
        elif "choixheures" in data:
            days = " ".join(f"January {d}, 2027" for d in range(1, 32))
            self.reply(200, f'{days} <input name="confirmation">'
                            '<input name="enddate" value="2027-07-01">')
        else:
            self.server.created += 1
            self.reply(302, location=f"{self.server.base}/{ADMIN}/admin")


class MainPy(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), FakeNuudel)
        self.server.base = f"http://127.0.0.1:{self.server.server_port}"
        self.server.created = 0
        self.server.admin_status = 200
        self.server.admin_page = (
            f'<a href="{self.server.base}/{PUBLIC}">public</a>'
            f'<a href="{self.server.base}/{ADMIN}/admin">admin</a>')
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name, "link")

    def run_main(self, *args):
        result = subprocess.run(
            [sys.executable, str(ROOT / "main.py"), f"--mail={MAIL}",
             "--name=Alex", "--title=Test", "--month=2027-01",
             f"--base={self.server.base}", *args],
            capture_output=True, text=True,
            env={**os.environ, "NO_PROXY": "127.0.0.1"})
        return result.returncode, result.stdout + result.stderr

    def run_private(self, *args):
        code, log = self.run_main(f"--link-file={self.file}", *args)
        for private in (PUBLIC, ADMIN, MAIL, self.server.base, "Traceback"):
            self.assertNotIn(private, log)
        return code, log

    def test_local_default_still_prints_both_links(self):
        code, log = self.run_main("--create")
        self.assertEqual(code, 0)
        self.assertIn(f"Admin link (private): {self.server.base}/{ADMIN}/admin",
                      log)
        self.assertIn(f"Public link: {self.server.base}/{PUBLIC}\n", log)

    def test_link_file_gets_only_the_public_link(self):
        code, _ = self.run_private("--create")
        self.assertEqual((code, self.server.created), (0, 1))
        self.assertEqual(self.file.read_text(), f"{self.server.base}/{PUBLIC}")

    def test_dry_run_creates_nothing(self):
        code, _ = self.run_private()
        self.assertEqual((code, self.server.created), (0, 0))
        self.assertFalse(self.file.exists())

    def test_no_public_link_leaves_file_empty(self):
        self.server.admin_page = f'<a href="{self.server.base}/{ADMIN}">x</a>'
        code, _ = self.run_private("--create")
        self.assertEqual(code, 0)
        self.assertEqual(self.file.read_text(), "")

    def test_error_after_creation_hides_urls(self):
        self.server.admin_status = 500
        code, log = self.run_private("--create")
        self.assertEqual((code, self.server.created), (1, 1))
        self.assertIn("HTTPError (HTTP 500). The poll may already exist", log)
        self.assertFalse(self.file.exists())

    def test_connection_error_hides_urls(self):
        code, log = self.run_private("--create", "--base=http://127.0.0.1:1")
        self.assertEqual(code, 1)
        self.assertIn("ConnectionError. Nothing was created.", log)
        self.assertNotIn("127.0.0.1", log)


class SafePublicLink(unittest.TestCase):
    base = "https://nuudel.example"

    def link(self, url, page):
        return main.safe_public_link(self.base, url, page)

    def test_never_returns_an_admin_link(self):
        admin = f"{self.base}/{ADMIN}/admin"
        bare = f'"{self.base}/{ADMIN}"'
        self.assertIsNone(self.link(admin, bare))
        self.assertIsNone(self.link(f"{self.base}/other", bare))
        self.assertIsNone(self.link(f"{self.base}/{PUBLIC}/admin",
                                    f'{bare} "x.php?admin={ADMIN}"'))

    def test_ambiguous_links(self):
        self.assertIsNone(self.link(
            f"{self.base}/{ADMIN}/admin",
            f'"{self.base}/{PUBLIC}" "{self.base}/something-else"'))


class Discord(unittest.TestCase):
    def notify(self, link, effects):
        log = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp, "link")
            file.write_text(link)
            with mock.patch.object(monthly, "send", side_effect=effects) as send, \
                    mock.patch.object(monthly.time, "sleep"), \
                    contextlib.redirect_stdout(log):
                code = 0
                try:
                    monthly.notify({"LINK_FILE": str(file), "MONTH": "2027-03",
                                    "DISCORD_WEBHOOK_URL": HOOK})
                except SystemExit as e:
                    code = e.code
        for private in ("hook-token", PUBLIC):
            self.assertNotIn(private, log.getvalue() + str(code))
        return code, send

    def error(self, status):
        return urllib.error.HTTPError(HOOK, status, "x", {}, io.BytesIO())

    def test_message_with_link(self):
        code, send = self.notify(f"https://n.example/{PUBLIC}", [None])
        payload = send.call_args.args[1]
        self.assertEqual(code, 0)
        self.assertEqual(
            payload["content"],
            f"@everyone Umfrage für März: https://n.example/{PUBLIC}")
        self.assertEqual(payload["allowed_mentions"], {"parse": ["everyone"]})

    def test_message_without_link(self):
        _, send = self.notify("", [None])
        content = send.call_args.args[1]["content"]
        self.assertIn("E-Mail von Nuudel", content)
        self.assertNotIn("http", content)

    def test_retries_temporary_errors(self):
        code, send = self.notify("", [self.error(429), OSError(HOOK), None])
        self.assertEqual((code, send.call_count), (0, 3))

    def test_gives_up(self):
        code, send = self.notify("", [self.error(503)] * 4)
        self.assertEqual((bool(code), send.call_count), (True, 4))
        code, send = self.notify("", [self.error(404)])
        self.assertEqual((bool(code), send.call_count), (True, 1))

    def test_request(self):
        with mock.patch.object(monthly.urllib.request, "build_opener") as build:
            monthly.send(HOOK + "?thread_id=5", {"content": "ü"})
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, HOOK + "?thread_id=5&wait=true")
        self.assertEqual(request.get_method(), "POST")


if __name__ == "__main__":
    unittest.main()
