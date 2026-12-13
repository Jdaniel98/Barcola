# Changelog

All notable changes to Barcola are recorded here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.2.0] - 2026-12-13

### Added

- `Trade::netReturn`: pnl divided by the entry cost including the entry commission. `Trade::returnPct` is unchanged and is now documented as the price return, before commissions.
- `trades.csv` has a `net_return` column.
- Regression tests for a trade whose price gain falls short of its commissions, and for a break-even trade.

### Changed

- `trades.csv`'s `return` column is renamed `price_return`, so it can't be mistaken for the new `net_return`.
- `fetch_market_data.sh` exit status: bad arguments or a malformed token now exit with 2 (was 1), and a used-up Tiingo request allowance stops the run with 3. Other failures still exit with 1.
- The README's test count and coverage now match the code: 257 tests in 23 programs (was 214 in 20) and 94% line coverage (was 91%).

### Fixed

- The holding-period tables in the study report counted a trade as a win when its price rose, while the main statistics counted a win only when the trade made money after commissions. A price rise smaller than the two commissions was a win in one report and a loss in the other. Both now use `isWinningTrade()` (`pnl > 0`), and the tables' "Average return" column is now "Average net return". Equity curves, summary metrics, parameter grids and charts are unchanged.

  Rerunning both universes on the real data changed only the holding-period tables in `results/study_output.md` and `results/dow30/study_output.md`: average returns fall by about 0.2 points, and six win rates fall (the largest from 28.6% to 14.3%, one trade of seven). Before the change, the same rerun on Linux x86-64 reproduced every published results file byte for byte. The tables in the Phase 3 and Phase 4 write-ups and the results explorer are updated; none of their conclusions change.

### Security

- `fetch_market_data.sh` no longer prints raw Tiingo responses. Errors show only a short excerpt of Tiingo's JSON message, with the token removed, so an HTML error page or a response that echoes the token can't reach the terminal or a log.
- The script tells a rejected token, a used-up request allowance and an outage apart, decides from the HTTP status before the message, and checks the token test's JSON `message` field instead of searching the raw body.
- Symbols must look like tickers (letters, digits and dashes) before they become part of a request path or a file name.
- curl is limited to HTTPS with TLS 1.2 or later and a two-minute timeout, and child processes no longer inherit the token.
- An interrupt or termination now removes the temporary response file too.
- `tests/test_fetch_market_data.py` checks the downloader offline with a fake curl and a dummy token, including under `/bin/bash` when it differs (bash 3.2 on macOS).
- SECURITY.md explains how the token is handled, how to replace one that may have leaked, and how to supply one to unattended runs.

## [2.1.0] - 2026-12-04

### Added

- An interactive results explorer, `docs/index.html`: one static page that filters the summary tables and charts by universe, period and metric. `scripts/build_explorer.py` generates it from the committed results, and a test fails if it is out of date. It holds summary statistics only, no prices.

### Changed

- The README now opens with a four-line summary: what the project is, what the study found, the engineering checks, and how it was built.

### Removed

- Dependabot. The pinned GitHub Action versions are now updated by hand.

## [2.0.1] - 2026-11-07

### Changed

- Builds now use `-ffp-contract=off`, so a compiler can't fuse `a*b + c` into a single multiply-add that rounds once instead of twice. Fused instructions were in use on both CI platforms, in the z-score, the Sharpe and Sortino ratios, percentiles and the backtest engine.
- CMake now refuses `-ffast-math`, `-Ofast`, `-fassociative-math` and `-funsafe-math-optimizations`.
- The README's reproducibility claim now covers other platforms and states the maths-library exception: CAGR and Calmar use the platform's `pow()`, which can differ in the last digit.

Published results are unchanged: rerunning both study programs on the real data reproduced all 32 output files byte for byte. That rerun was on an Intel Mac, whose builds never used fused instructions, so the flag changes nothing there; a separate build with them forced on reproduced the same 32 files. The real data has not been run on arm64.

### Added

- Golden outputs: both study programs run on committed synthetic prices in `data/golden/`, and CI checks the results against `tests/golden/` on Linux and macOS.
- A decision-margin report, written when `BARCOLA_MARGIN_REPORT=<path>` is set. It shows how close each run came to deciding the other way on some bar, without changing any result.
- `apps/decision_values`, which prints the values behind every decision so two builds can be compared.

### Security

- Pinned every GitHub Action and GoogleTest to a full commit SHA, and added Dependabot updates for the action pins.
- Limited the CI workflow's token to read-only.
- Added `SECURITY.md` and an OpenSSF Scorecard workflow, which runs once the repository is public.
- Added a libFuzzer target for `PriceHistory::loadFromCsv`, run for 60 seconds in CI under ASan and UBSan.
- `scripts/fetch_market_data.sh` now gives curl the Tiingo token on stdin, keeping it off the command line, where other users could see it in a process listing.

## [2.0.0] - 2026-10-21

### Removed

- `DynamicHedging`. It only computed and printed two moving averages, which `indicators/moving_average` already provides.
- `PriceHistory::fetchHistoricalData`. Yahoo's endpoint now refuses unauthenticated downloads; use `loadFromCsv` with `scripts/fetch_market_data.sh` instead.

There was no deprecation release first: Barcola has no known downstream users, and one of the two APIs no longer worked.

### Changed

- libcurl is no longer required to build.

## [1.0.0] - 2026-10-17

### Added

- Phase 1: Foundation hardening (CMake, tests, CI, bug fixes, CSV support)
- Phase 2: Backtesting engine (strategy interface, engine, performance metrics)
- Phase 3: Mean reversion backtest with documented results
- Phase 4: Second strategy (dual MA crossover) + comparison
- Phase 5: Charts and a results-first README
- Phase 6: Robustness: bootstrap intervals, walk-forward, cost sensitivity, 29 Dow stocks
- Phase 7: Pre-registered test on fresh 2025–2026 data
- Phase 8: Release polish: MIT license, stricter CI (warnings as errors, sanitizers, formatting, lint, coverage), v1.0

[Unreleased]: https://github.com/Jdaniel98/Barcola/compare/v2.2.0...HEAD
[2.2.0]: https://github.com/Jdaniel98/Barcola/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/Jdaniel98/Barcola/compare/v2.0.1...v2.1.0
[2.0.1]: https://github.com/Jdaniel98/Barcola/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/Jdaniel98/Barcola/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/Jdaniel98/Barcola/releases/tag/v1.0.0
