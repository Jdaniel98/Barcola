# Security Policy

## Supported versions

Only the latest 2.x release gets security fixes.

| Version | Supported |
|---|---|
| Latest 2.x | Yes |
| Anything older | No |

## Reporting a vulnerability

Please report it privately through GitHub's private vulnerability reporting: open this repository's **Security** tab and choose **Report a vulnerability**. Please don't open a public issue.

Include what is affected, how to reproduce it, and what an attacker could do with it.

## Scope

- **Library:** `src/` and `strategies/`, especially the CSV loader, which is the only input from outside the program.
- **Scripts:** `scripts/`, including how `fetch_market_data.sh` handles the Tiingo token.
- **CI:** `.github/workflows/` and the pinned build dependencies.

Tiingo's own service and the accuracy of research conclusions are out of scope.

## The Tiingo token

Only `scripts/fetch_market_data.sh` uses a credential: a Tiingo API token for downloading prices. The C++ library and the studies read local CSV files and need no token, and CI runs on synthetic prices without one.

How the script handles the token:

- It reads it from `TIINGO_API_TOKEN` or a prompt that doesn't echo, and rejects a token containing a quote or a backslash before sending anything.
- It passes the token to curl as a config on stdin, so it never appears on a command line. curl sends it only in the `Authorization` header, over HTTPS with TLS 1.2 or later.
- Child processes don't inherit it, and it is never written to disk.
- Error messages show only a short excerpt of Tiingo's own JSON message, with the token removed. Raw responses, such as HTML error pages, are never printed.
- A rejected token, a used-up request allowance (exit status 3) and an outage each get their own message, so a rate limit isn't mistaken for a bad token.

`tests/test_fetch_market_data.py` checks all of this offline, with a fake curl and a dummy token. It doesn't test how Tiingo's live service behaves.

### Replacing a token that may have leaked

1. Get a new token from [Tiingo's token page](https://www.tiingo.com/account/api/token). If that page offers no way to replace it, ask Tiingo support to revoke the old token.
2. Remove the old token wherever you stored it: shell profiles, `.env` files, password managers, CI secrets.
3. Check your shell history. A line like `export TIINGO_API_TOKEN=...` stays in it, so delete those lines. The script's hidden prompt avoids this.
4. Check the new token with a one-symbol download: `scripts/fetch_market_data.sh --out /tmp/tiingo-check SPY`.

### Unattended runs

Don't keep the token in a shell profile or in a file inside the repository. Read it from a secret store when the run starts:

- **macOS Keychain.** Store it once with `security add-generic-password -a "$USER" -s tiingo-api-token -w` (the trailing `-w` makes it prompt for the value), then run
  `TIINGO_API_TOKEN="$(security find-generic-password -s tiingo-api-token -w)" scripts/fetch_market_data.sh`.
- **GitHub Actions.** Store it as a repository secret and set `TIINGO_API_TOKEN: ${{ secrets.TIINGO_API_TOKEN }}` in the `env` of the one step that runs the script. GitHub hides the value in logs.

Exit status 3 means Tiingo's hourly or daily allowance is used up. A scheduled job should try again later rather than retry in a loop.

## What to expect

Barcola has one maintainer, so responses are best-effort, with no guaranteed response time and no bug bounty.

## Not investment advice

Barcola is a research library. It places no orders, holds no money and gives no investment advice.
