"""Reads Tiingo responses for fetch_market_data.sh.

Usage:
  python3 -I scripts/tiingo_response.py classify test|prices <http_status> <response_file>
  python3 -I scripts/tiingo_response.py convert <response_file> <csv_file>
  python3 -I scripts/tiingo_response.py redact   (stdin: the token, a newline, then the text)

classify prints two lines: a kind, then a detail. kind is one of:
  ok              the request worked
  token_rejected  Tiingo did not accept the token
  rate_limited    the account's hourly or daily request allowance is used up
  not_found       Tiingo has no such symbol (prices only)
  no_data         Tiingo returned no rows for the dates asked (prices only)
  service_error   Tiingo answered with a server error (HTTP 5xx)
  network_error   curl got no HTTP answer at all (status 000)
  unexpected      anything else
detail is a short excerpt of the provider's own message, taken only from a JSON "detail",
"message" or "error" string, with control characters removed and cut to 160 characters. It is
empty when the body is not JSON, so an HTML error page or an echoed request never reaches the
terminal. The caller still removes the token from it before printing anything.

Tiingo does not document its error responses, so the HTTP status decides first and the message
is only used to tell a rejected token from a used-up allowance when the status alone can't.

convert writes Date,Open,High,Low,Close,Adj Close rows. On a bad response it prints a fixed
message and exits 1, never the response itself.

redact prints the text with every copy of the token replaced by [REDACTED]. The token comes on
stdin, not as an argument, so it never shows up in a process listing.
"""

import json
import re
import sys

MAX_DETAIL = 160
RATE_LIMIT_WORDS = re.compile(r"rate.?limit|request allocation|too many requests|allowance",
                              re.IGNORECASE)
TOKEN_WORDS = re.compile(r"token|authenticat|credential|unauthori[sz]ed", re.IGNORECASE)


def load(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def detail_of(body):
    if not isinstance(body, dict):
        return ""
    for key in ("detail", "message", "error"):
        value = body.get(key)
        if isinstance(value, str):
            printable = "".join(c if c.isprintable() else " " for c in value)
            return " ".join(printable.split())[:MAX_DETAIL]
    return ""


def classify(mode, status_text, path):
    status = int(status_text) if status_text.isdigit() else 0
    if status == 0:
        return "network_error", ""
    body = load(path)
    detail = detail_of(body)

    if status == 200:
        if mode == "test" and "successfully" in detail.lower():
            return "ok", ""
        if mode == "prices" and isinstance(body, list):
            return ("ok", "") if body else ("no_data", "")
    if status == 429 or RATE_LIMIT_WORDS.search(detail):
        return "rate_limited", detail
    if status in (401, 403) or TOKEN_WORDS.search(detail):
        return "token_rejected", detail
    if status == 404 and mode == "prices":
        return "not_found", detail
    if status >= 500:
        return "service_error", detail
    return "unexpected", detail


def convert(source, target):
    rows = load(source)
    if not isinstance(rows, list) or not rows:
        sys.exit("expected a non-empty list of daily prices")
    try:
        lines = [f"{row['date'][:10]},{row['open']},{row['high']},{row['low']},"
                 f"{row['close']},{row['adjClose']}\n" for row in rows]
    except (KeyError, TypeError):
        sys.exit("a price row is missing date, open, high, low, close or adjClose")
    with open(target, "w", encoding="utf-8") as out:
        out.write("Date,Open,High,Low,Close,Adj Close\n")
        out.writelines(lines)


def redact(stream):
    token, _, text = stream.read().partition("\n")
    return text.replace(token, "[REDACTED]") if token else text


def main(argv):
    if len(argv) == 5 and argv[1] == "classify" and argv[2] in ("test", "prices"):
        kind, detail = classify(argv[2], argv[3], argv[4])
        print(f"{kind}\n{detail}")
        return 0
    if len(argv) == 2 and argv[1] == "redact":
        sys.stdout.write(redact(sys.stdin))
        return 0
    if len(argv) == 4 and argv[1] == "convert":
        convert(argv[2], argv[3])
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
