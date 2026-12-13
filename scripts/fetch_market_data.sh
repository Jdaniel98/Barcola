#!/usr/bin/env bash
# Downloads daily prices from Tiingo into a data folder, one <SYMBOL>.csv per symbol.
#
# Usage: scripts/fetch_market_data.sh [--out DIR] [--from DATE] [--to DATE] [SYMBOL ...]
#   --out DIR    folder for the CSV files, relative to the repository root (default: data/market)
#   --from DATE  first date, YYYY-MM-DD (default: 2012-01-01)
#   --to DATE    last date, YYYY-MM-DD (default: 2024-12-31)
#   SYMBOL       defaults to the Phase 3 study universe: SPY AAPL MSFT JPM XOM KO
#
# Phase 6 Dow 30 universe:
#   scripts/fetch_market_data.sh --out data/dow30 $(grep -v '^#' scripts/universes/dow30_2014.txt)
#   (lines starting with # are skipped, including excluded symbols)
#
# Phase 7 fresh test data (2025 onward, with a year of history before it):
#   scripts/fetch_market_data.sh --out data/fresh/market --from 2023-06-01 --to 2026-09-30
#   scripts/fetch_market_data.sh --out data/fresh/dow30 --from 2023-06-01 --to 2026-09-30 \
#       $(grep -v '^#' scripts/universes/dow30_2014.txt)
#
# Needs a free Tiingo API token (https://www.tiingo.com/account/api/token). The script
# reads it from TIINGO_API_TOKEN or asks for it without echoing. It reaches curl as a config
# on stdin, which keeps it off the command line, where other users could see it in a process
# listing. It is only sent in the Authorization header, over HTTPS only, and never written to
# disk. Child processes don't inherit it. Error messages never print a raw response: only a
# short excerpt of Tiingo's own JSON message, with the token removed. SECURITY.md explains how
# to replace a token and how to supply one to unattended runs. Needs curl and python3.
#
# Output columns are Date,Open,High,Low,Close,Adj Close. PriceHistory::loadFromCsv scales
# the raw prices by Adj Close / Close, so splits and dividends are accounted for.
#
# A symbol that fails is reported and skipped. A rejected token or a used-up request allowance
# stops the whole run, since every later request would fail the same way. Exit status:
#   0  every symbol downloaded
#   1  a symbol failed, Tiingo couldn't be reached or the token was rejected
#   2  bad arguments or a malformed token; nothing was sent
#   3  Tiingo's hourly or daily request allowance is used up; try again later
set -euo pipefail

START_DATE="2012-01-01"  # two years of history before 2014, enough to form 200-day averages
END_DATE="2024-12-31"
API="https://api.tiingo.com"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

OUT_DIR="${REPO_ROOT}/data/market"
while [ $# -gt 0 ]; do
    case "$1" in
        --out | --from | --to)
            if [ -z "${2:-}" ]; then
                echo "$1 needs a value" >&2
                exit 2
            fi
            case "$1" in
                --out)
                    case "$2" in
                        /*) OUT_DIR="$2" ;;
                        *) OUT_DIR="${REPO_ROOT}/$2" ;;
                    esac
                    ;;
                --from) START_DATE="$2" ;;
                --to) END_DATE="$2" ;;
            esac
            shift 2
            ;;
        *) break ;;
    esac
done
for date in "$START_DATE" "$END_DATE"; do
    if ! printf '%s' "$date" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'; then
        echo "Dates must be YYYY-MM-DD: $date" >&2
        exit 2
    fi
done

if [ $# -eq 0 ]; then
    set -- SPY AAPL MSFT JPM XOM KO
fi
# Symbols become part of the request path and the output file name, so allow only what a
# ticker can contain. Tiingo writes share classes with a dash (BRK-B).
for symbol in "$@"; do
    if ! printf '%s' "$symbol" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9-]{0,14}$'; then
        echo "Not a ticker symbol: $symbol (letters, digits and dashes only)" >&2
        exit 2
    fi
done
mkdir -p "$OUT_DIR"

if [ -z "${TIINGO_API_TOKEN:-}" ]; then
    read -r -s -p "Tiingo API token: " TIINGO_API_TOKEN
    echo
fi
# Drop whitespace a paste may have picked up
TIINGO_API_TOKEN="$(printf '%s' "$TIINGO_API_TOKEN" | tr -d '[:space:]')"
if [ -z "$TIINGO_API_TOKEN" ]; then
    echo "No token entered." >&2
    exit 2
fi
# curl's config syntax would silently alter a token containing either of these
case "$TIINGO_API_TOKEN" in
    *\"* | *\\*)
        echo "That doesn't look like a Tiingo token: it contains a quote or a backslash." >&2
        exit 2
        ;;
esac
# Keep the token in this shell only: curl gets it on stdin, and python3 never needs it
declare +x TIINGO_API_TOKEN

response="$(mktemp)"
trap 'rm -f "$response"' EXIT
# Bash skips the EXIT trap when a signal kills it, so turn those signals into an exit
trap 'exit 130' INT
trap 'exit 143' TERM HUP

# Print $1 (text from Tiingo) with every copy of the token replaced. Both go to python3 on
# stdin from the printf builtin, so neither appears on a command line.
redact() {
    printf '%s\n%s' "$TIINGO_API_TOKEN" "$1" |
        python3 -I "${REPO_ROOT}/scripts/tiingo_response.py" redact
}

# GET $1 into $response and print the HTTP status, or 000 if curl got no answer. printf is a
# shell builtin, so the token stays off every command line. HTTPS only, TLS 1.2 or later, and
# no request waits more than two minutes.
fetch() {
    : > "$response"
    printf 'header = "Authorization: Token %s"\n' "$TIINGO_API_TOKEN" |
        curl -K - -sS --proto '=https' --tlsv1.2 --connect-timeout 15 --max-time 120 \
            -o "$response" -w '%{http_code}' \
            -H "Content-Type: application/json" \
            "$1" 2>/dev/null || true
}

# Sets kind and detail for the last response. $1 is test or prices, $2 the HTTP status.
classify() {
    local out raw=""
    out="$(python3 -I "${REPO_ROOT}/scripts/tiingo_response.py" classify "$1" "$2" "$response")"
    {
        IFS= read -r kind
        IFS= read -r raw || true
    } <<< "$out"
    detail="$(redact "$raw")"
}

# A trailing ": <Tiingo's message>" when there is one
said() {
    if [ -n "$detail" ]; then
        printf ': %s' "$detail"
    fi
}

stop_rate_limited() {
    echo "Tiingo says this account's request allowance is used up (HTTP ${status})$(said)." >&2
    echo "Hourly limits reset every hour and daily limits at midnight US Eastern time." >&2
    echo "Run the script again later." >&2
    exit 3
}

stop_token_rejected() {
    echo "Tiingo rejected the token (HTTP ${status})$(said)." >&2
    echo "Check that you copied the whole token from https://www.tiingo.com/account/api/token" >&2
    echo "and that your Tiingo account's email address is confirmed." >&2
    exit 1
}

# 1. Check the token before downloading anything. A rejected token can still get HTTP 200
#    here, so the JSON message has to say the request succeeded.
status="$(fetch "${API}/api/test")"
classify test "$status"
case "$kind" in
    ok) ;;
    token_rejected) stop_token_rejected ;;
    rate_limited) stop_rate_limited ;;
    network_error)
        echo "Could not reach ${API}. Check your internet connection and try again." >&2
        exit 1
        ;;
    service_error)
        echo "Tiingo is having problems (HTTP ${status})$(said). Try again later." >&2
        exit 1
        ;;
    *)
        echo "Unexpected answer to the token check (HTTP ${status})$(said)." >&2
        exit 1
        ;;
esac
echo "Token accepted. Saving to ${OUT_DIR}"

# 2. Download each symbol as JSON and convert it to CSV
failed=()
for symbol in "$@"; do
    status="$(fetch "${API}/tiingo/daily/${symbol}/prices?startDate=${START_DATE}&endDate=${END_DATE}")"
    classify prices "$status"
    case "$kind" in
        ok) ;;
        token_rejected) stop_token_rejected ;;
        rate_limited)
            if [ ${#failed[@]} -gt 0 ]; then
                echo "Failed before the limit: ${failed[*]}" >&2
            fi
            echo "Stopped at ${symbol}." >&2
            stop_rate_limited
            ;;
        *)
            case "$kind" in
                not_found) reason="Tiingo has no such symbol" ;;
                no_data) reason="no prices between ${START_DATE} and ${END_DATE}" ;;
                network_error) reason="could not reach Tiingo" ;;
                service_error) reason="Tiingo server error" ;;
                *) reason="unexpected response" ;;
            esac
            echo "${symbol}: download failed, ${reason} (HTTP ${status})$(said)" >&2
            failed+=("$symbol")
            continue
            ;;
    esac

    if ! error="$(python3 -I "${REPO_ROOT}/scripts/tiingo_response.py" convert \
        "$response" "${OUT_DIR}/${symbol}.csv" 2>&1)"; then
        echo "${symbol}: could not convert the response: $(redact "$error")" >&2
        failed+=("$symbol")
        continue
    fi

    csv="${OUT_DIR}/${symbol}.csv"
    echo "${symbol}: $(($(wc -l < "$csv") - 1)) rows, $(sed -n 2p "$csv" | cut -d, -f1) to $(tail -1 "$csv" | cut -d, -f1)"
done

if [ ${#failed[@]} -gt 0 ]; then
    echo "Failed: ${failed[*]}" >&2
    exit 1
fi
