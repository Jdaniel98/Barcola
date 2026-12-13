#!/usr/bin/env python3
"""Tests scripts/fetch_market_data.sh offline, with a fake curl and a dummy token.

The fake curl is put first on PATH. It records each call (its arguments, the config it read on
stdin and whether the token was in its environment) and answers with scripted responses, so no
request leaves the machine and no real Tiingo token is needed. These tests say nothing about
how Tiingo's live service behaves today.
"""

import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "fetch_market_data.sh"
TOKEN = "0123456789abcdef0123456789abcdef01234567"  # dummy, the shape of a Tiingo token

TEST_OK = (200, {"message": "You successfully sent a request"})
PRICES = [
    {"date": "2024-01-02T00:00:00.000Z", "open": 10.0, "high": 11.0, "low": 9.5, "close": 10.5,
     "adjClose": 10.4},
    {"date": "2024-01-03T00:00:00.000Z", "open": 10.5, "high": 12.0, "low": 10.0, "close": 11.5,
     "adjClose": 11.4},
]

FAKE_CURL = textwrap.dedent("""\
    #!{python} -I
    import json, os, sys
    args = sys.argv[1:]
    config = sys.stdin.read() if "-K" in args else ""
    url = args[-1]
    with open(os.environ["FAKE_CURL_LOG"], "a") as log:
        log.write(json.dumps({{"args": args, "config": config, "url": url,
                              "env_has_token": "TIINGO_API_TOKEN" in os.environ}}) + "\\n")
    with open(os.environ["FAKE_CURL_SCENARIO"]) as f:
        rules = json.load(f)
    for match, status, body in rules:
        if match in url:
            break
    else:
        status, body = 404, {{"detail": "Not found."}}
    if status == 0:
        sys.stderr.write("curl: (6) Could not resolve host\\n")
        sys.stdout.write("000")
        sys.exit(6)
    with open(args[args.index("-o") + 1], "w") as out:
        out.write(body if isinstance(body, str) else json.dumps(body))
    sys.stdout.write(str(status))
""")


class FetchMarketDataTest(unittest.TestCase):
    shell = shutil.which("bash")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.bin = self.root / "bin"
        self.out = self.root / "out"
        self.tmp = self.root / "tmp"
        for folder in (self.bin, self.tmp):
            folder.mkdir()
        curl = self.bin / "curl"
        curl.write_text(FAKE_CURL.format(python=sys.executable))
        curl.chmod(curl.stat().st_mode | stat.S_IXUSR)
        self.log = self.root / "calls.jsonl"
        self.scenario = self.root / "scenario.json"

    def run_script(self, rules, args=("AAPL",), env_token=TOKEN, typed=""):
        self.scenario.write_text(json.dumps(rules))
        env = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "TMPDIR": str(self.tmp),
            "FAKE_CURL_LOG": str(self.log),
            "FAKE_CURL_SCENARIO": str(self.scenario),
        }
        if env_token is not None:
            env["TIINGO_API_TOKEN"] = env_token
        result = subprocess.run([self.shell, str(SCRIPT), "--out", str(self.out), *args], env=env,
                                input=typed, capture_output=True, text=True, timeout=60)
        self.assertNotIn(TOKEN, result.stdout + result.stderr, "the token was printed")
        self.assertEqual(list(self.tmp.iterdir()), [], "a temporary file was left behind")
        return result

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def assert_token_handled_safely(self):
        for call in self.calls():
            self.assertEqual(call["config"], f'header = "Authorization: Token {TOKEN}"\n')
            self.assertNotIn(TOKEN, " ".join(call["args"]), "token on curl's command line")
            self.assertFalse(call["env_has_token"], "curl inherited the token")
            self.assertIn("=https", call["args"])
            self.assertTrue(call["url"].startswith("https://api.tiingo.com/"))

    # --- Success ---

    def test_token_from_environment(self):
        result = self.run_script([["/api/test", *TEST_OK], ["/AAPL/", 200, PRICES]])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.out / "AAPL.csv").read_text(),
                         "Date,Open,High,Low,Close,Adj Close\n"
                         "2024-01-02,10.0,11.0,9.5,10.5,10.4\n"
                         "2024-01-03,10.5,12.0,10.0,11.5,11.4\n")
        self.assertEqual(len(self.calls()), 2)
        self.assert_token_handled_safely()

    def test_token_typed_at_the_prompt(self):
        result = self.run_script([["/api/test", *TEST_OK], ["/AAPL/", 200, PRICES]],
                                 env_token=None, typed=f"  {TOKEN}  \n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.out / "AAPL.csv").exists())
        self.assert_token_handled_safely()

    # --- Rejected tokens ---

    def test_rejection_with_http_200_stops_after_one_request(self):
        result = self.run_script([["/api/test", 200, {"detail": f"Invalid token {TOKEN}."}]])
        self.assertEqual(result.returncode, 1)
        self.assertIn("rejected the token", result.stderr)
        self.assertIn("[REDACTED]", result.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_rejection_with_http_401(self):
        result = self.run_script([["/api/test", 401, {"detail": "Invalid token."}]])
        self.assertEqual(result.returncode, 1)
        self.assertIn("rejected the token (HTTP 401): Invalid token.", result.stderr)

    # --- Rate limits ---

    def test_rate_limit_at_token_check(self):
        result = self.run_script([["/api/test", 429, {"detail": "Too many requests."}]])
        self.assertEqual(result.returncode, 3)
        self.assertIn("allowance is used up", result.stderr)
        self.assertNotIn("rejected", result.stderr)

    def test_rate_limit_mid_batch_stops_the_run(self):
        allocation = {"detail": "Error: You have run over your hourly request allocation."}
        result = self.run_script(
            [["/api/test", *TEST_OK], ["/AAPL/", 200, PRICES], ["/MSFT/", 200, allocation]],
            args=("AAPL", "MSFT", "KO"))
        self.assertEqual(result.returncode, 3)
        self.assertIn("Stopped at MSFT", result.stderr)
        self.assertTrue((self.out / "AAPL.csv").exists())
        self.assertEqual([c["url"].split("/")[-2] for c in self.calls()[1:]], ["AAPL", "MSFT"])

    # --- Outages and other failures ---

    def test_server_error_is_not_called_a_rejected_token(self):
        result = self.run_script([["/api/test", 503, "<html>Service Unavailable</html>"]])
        self.assertEqual(result.returncode, 1)
        self.assertIn("Tiingo is having problems (HTTP 503)", result.stderr)
        self.assertNotIn("rejected", result.stderr)
        self.assertNotIn("<html>", result.stderr)

    def test_no_connection(self):
        result = self.run_script([["/api/test", 0, ""]])
        self.assertEqual(result.returncode, 1)
        self.assertIn("Could not reach", result.stderr)
        self.assertNotIn("curl:", result.stderr)

    def test_unknown_symbol_is_skipped(self):
        result = self.run_script(
            [["/api/test", *TEST_OK], ["/NOPE/", 404, {"detail": "Ticker not found."}],
             ["/MSFT/", 200, PRICES]],
            args=("NOPE", "MSFT"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("NOPE: download failed, Tiingo has no such symbol", result.stderr)
        self.assertIn("Failed: NOPE", result.stderr)
        self.assertTrue((self.out / "MSFT.csv").exists())

    def test_raw_response_bodies_are_never_printed(self):
        page = f"<html><body>Bad gateway for token {TOKEN}</body></html>"
        result = self.run_script([["/api/test", *TEST_OK], ["/AAPL/", 502, page]])
        self.assertEqual(result.returncode, 1)
        self.assertIn("AAPL: download failed, Tiingo server error (HTTP 502)", result.stderr)
        self.assertNotIn("Bad gateway", result.stderr)

    def test_malformed_price_rows(self):
        result = self.run_script([["/api/test", *TEST_OK], ["/AAPL/", 200, [{"date": "x"}]]])
        self.assertEqual(result.returncode, 1)
        self.assertIn("AAPL: could not convert the response: a price row is missing",
                      result.stderr)

    # --- Nothing is sent for bad input ---

    def test_malformed_token_sends_nothing(self):
        result = self.run_script([], env_token='abc"def')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_bad_symbol_sends_nothing(self):
        for symbol in ("AAPL/../../api/test", "AAPL?x=1", "-rf", ""):
            with self.subTest(symbol=symbol):
                result = self.run_script([], args=(symbol,))
                self.assertEqual(result.returncode, 2)
                self.assertEqual(self.calls(), [])

    def test_share_class_symbol_is_allowed(self):
        result = self.run_script([["/api/test", *TEST_OK], ["/BRK-B/", 200, PRICES]],
                                 args=("BRK-B",))
        self.assertEqual(result.returncode, 0, result.stderr)


# macOS ships bash 3.2 as /bin/bash, while "bash" on PATH is often a newer one. Run every test
# under both when they differ, so the script keeps working with the oldest bash it will meet.
if os.path.exists("/bin/bash") and os.path.realpath("/bin/bash") != os.path.realpath(
        FetchMarketDataTest.shell or ""):

    class SystemBashTest(FetchMarketDataTest):
        shell = "/bin/bash"


if __name__ == "__main__":
    unittest.main()
