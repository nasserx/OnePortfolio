# Development

Use a branch per change and keep application behavior changes separate from documentation, styling, and cleanup changes.

## Setup

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

### Linux/macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Fill `.env` with local values. Do not commit `.env`. `SECRET_KEY` must be set — a copied `.env.example` leaves it blank and startup fails with `SECRET_KEY environment variable must be set`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## Running the App

```bash
python app.py
```

Open `http://127.0.0.1:5000`.

`app.py` is the local entry point and selects the debug development configuration; production serves the base configuration through `wsgi.py`. The database is created and migrated by the application factory at startup, so there is no separate initialization script to run.

For local development only, `DEV_AUTO_LOGIN=1` can auto-login as the first user.
The application rejects this setting outside debug/test mode. Production has no
demo, password, or OAuth authentication bypass.

Normal authentication is email plus a six-digit one-time code delivered through
the configured mail provider. Login codes expire after 10 minutes, allow five
failed attempts, and are replaced on resend. Sessions have a rolling seven-day
idle lifetime and a 30-day absolute lifetime; sensitive account changes require
authentication within 15 minutes.

## Validation Commands

Run the full test suite:

```bash
python -m pytest -v
```

The Book Value layout tests run a local Chromium-based browser with a disposable
profile and generated HTML, without starting the application server. Set
`ONEPORTFOLIO_TEST_BROWSER` to an executable path or command to select a browser.
Otherwise discovery prefers Google Chrome and checks Edge and Chromium as
fallbacks, including the standard Windows Edge installation. Local runs skip if no
browser is installed; CI and invalid explicit paths fail instead of skipping.
The Ubuntu 24.04 CI job explicitly selects packaged Google Chrome because its
AppArmor profile supports the browser sandbox. It does not use `--no-sandbox`
or change the host's security settings. Browser launch and layout failures
remain test failures; the supported Python matrix is unchanged.

Tests use disposable databases; do not point diagnostic application instances
at the working database. Node.js 22 is used for the frontend checks below and
the Python-to-JavaScript preview arithmetic parity test; CI configures it for
both jobs. The JavaScript assertion scripts need no npm install or browser.
Run all assertion scripts using
the same `tests/*.js` discovery pattern as CI (POSIX shell):

```bash
for file in tests/*.js; do node "$file" || exit; done
```

Or in PowerShell:

```powershell
Get-ChildItem tests/*.js | ForEach-Object { node $_.FullName; if ($LASTEXITCODE -ne 0) { throw "JavaScript assertions failed: $($_.Name)" } }
```

This includes precision boundaries, cash-account Max, portfolio transfers,
form feedback, chart contracts, overlay/keyboard contracts, and the isolated
[numeric editor](NUMERIC_INPUTS.md) event-model checks and exact transaction
preview integration. These scripts use deterministic DOM/event stubs, not a
browser; native editing and visual acceptance remain user checks.

Check syntax for every application and assertion script (PowerShell):

```powershell
Get-ChildItem portfolio_app/static/js/*.js, tests/*.js | ForEach-Object { node --check $_.FullName }
```

Or in a POSIX shell:

```bash
for file in portfolio_app/static/js/*.js tests/*.js; do node --check "$file" || exit; done
```

CI runs the complete Python suite on the declared Python versions plus these
JavaScript assertions and syntax checks. No Python linter is configured.

Compile Python files:

```bash
python -m compileall portfolio_app
```

Check whitespace errors in the diff:

```bash
git diff --check
```

Check changed files:

```bash
git status --short
```

## Manual QA

For behavior changes, manually exercise the affected page or route. For financial behavior, verify:

- Realized Trading P&L remains limited to completed sales.
- Dividend Income records represent investment dividends/distributions and remain separate from trading P&L.
- Cash Balance includes Dividend Income.
- Internal transfers add signed portfolio cash without changing external Net
  Contributions. Validate both endpoints through the shared daily ledger; never
  simulate a transfer with independent funding rows. Run
  `node tests/portfolio_transfers.js` for exact edit-payload checks.
- Cash-account service acceptance validates every recorded day's closing cash.
  Seed raw legacy fixtures explicitly when testing negative-history reads;
  new Buy/Withdrawal service tests must record funding on or before the spend.
  Run `node tests/cash_account_max.js` for date-aware Max and stale-response checks.
- Book Value is Cash Balance plus the recorded cost basis of current positions.
- Position Cost Basis does not change because of Dividend Income.
- Realized Trading Return is trading P&L / released cost basis × 100 at every scope.
- For trading-return fields, aggregate trading P&L and released basis first; never average percentages.
- Funding, open positions and Dividend Income do not dilute or increase trading return.
- Total Realized Earnings includes trading P&L plus Dividend Income. It supplies displayed Cumulative P&L and the numerator of summary Return.
- No sales means undefined trading return (dash). Summary Return can still be defined when its historical capital denominator is positive; dividends contribute even without sales. A break-even sale gives genuine 0% trading return.
- Summary labels are Cumulative P&L / Return; sale-row labels are Realized P&L / Return. The shared Buy/Sell column is Total Amount. The sell form preview is Net Proceeds (after fees); the buy preview is Purchase Cost (including fees).

Visual acceptance belongs to the user. In addition to template, JavaScript
and accessibility checks, agents verify affected README screenshots as
described in [AGENTS.md](../AGENTS.md#readme-screenshots).

## README screenshots

Use `create_app` with a disposable in-memory SQLite database, disabled email
delivery and a synthetic user whose initial is N. Record the following
events through the application services using decimal inputs. Capture at
1440 × 960 with 2× device scale (2880 × 1920 PNG). Use both themes for
Overview, dark for Stocks funding and AAPL history, and light for Stocks
holdings with **All** selected and no search. Close menus before capture.

For **Stocks**, enter these five deposits in order.

| Date | Amount | Note |
| --- | ---: | --- |
| 2023-01-04 | 10,000.00 | Opening deposit |
| 2023-04-03 | 4,000.00 | Spring contribution |
| 2023-10-02 | 3,000.00 | Quarterly savings |
| 2024-01-08 | 2,500.00 | Annual contribution |
| 2024-06-03 | 2,500.00 | Midyear top-up |

Track all six symbols. Each trade below lists quantity × unit price and
the fee separately. Use “Quarterly dividend” for dividend notes.

| Symbol | Activity |
| --- | --- |
| AAPL | Buy 60 × 120.00 + 2.00 on 2023-01-09 (Opening position) and 40 × 145.00 + 3.00 on 2023-04-10 (Added 40 shares). Sell 40 × 214.35 − 2.50 on 2024-07-09 (Partial sale). Record 24.00 each on 2023-11-16 and 2024-02-15, then 15.00 each on 2024-08-15 and 2024-11-14. |
| NVDA | Buy 80 × 75.25 + 2.00 on 2024-07-15. Sell 40 × 135.00 − 1.50 on 2024-10-02. |
| MSFT | Buy 20 × 322.50 + 2.00 on 2024-07-16. Record a dividend of 16.60 on 2024-09-12. |
| GOOGL | Buy 30 × 165.50 + 2.50 on 2024-10-03. |
| TSLA | Buy 10 × 240.00 + 1.00 on 2024-11-18. Sell 10 × 240.20 − 1.00 on 2024-11-22 to close at break-even. |
| V | Track without buying. |

For the other portfolios, deposit on 2023-01-04. Where shown, buy on
2023-01-10 and sell the entire lot on 2024-05-01. Buy the remaining
position on 2024-05-06 and record dividends on 2024-11-15. Fees are zero
unless specified.

| Portfolio | Symbol | Deposit | Closed lot (quantity × buy price → sell price per unit) | Open lot | Dividend |
| --- | --- | ---: | --- | --- | ---: |
| Long-Term | COST | 28,000.00 | 10 × 100.00 → 547.60 | 100 × 268.45 + 2.25 | 87.50 |
| ETFs | VOO | 16,000.00 | 10 × 100.00 → 300.92 | 50 × 307.25 | 182.85 |
| Crypto | BTC | 8,500.00 | 0.1 × 20,000.00 → 39,721.00 | 0.1 × 50,454.00 | — |
| Income | O | 5,500.00 | — | 100 × 48.42 | 368.75 |

Check that Stocks shows four open positions, one closed position and one
symbol without purchases. Its cash of 5,618.10 and cost basis of 22,233.50
give a book value of 27,851.60. Check the account totals against the
[README example](../README.md#financial-terminology).

## Testing financial mutations

Use the `financial_mutation` service boundary, or `mutation_transaction()` when
composing multiple services. Start with a clean session; never manually begin a
deferred transaction before entering it. Repositories add/delete/flush only
inside this boundary. Do not commit in nested services or swallow a failed
sub-operation and continue writing. The owner commits validation, raw writes
and durable retry receipt and audit revisions together; any failed sub-operation rolls back all of
them. Existing nonfinancial authentication workflows retain their own commits.

All financial HTTP POSTs (including confirmed account removal) require the
hidden `mutation_token` issued with the rendered form, in addition to CSRF.
Keep the token unchanged on a network retry. After success, the existing page
reload issues new intents. Reusing a successful token with changed fields or a
different action is a conflict. Edits/removals require the account revision from
the form's render; a conflict uses the existing form-level error and asks for a
refresh. No formatted numeric value serves as a concurrency token.

`tests/_mutation_client.py` supplies fresh signed intents for existing route
tests, as a newly rendered form would. Set `auto_mutation_tokens=False` for
missing-token, stale-form and retry tests and reuse explicit tokens. This test
helper never bypasses production token verification. Direct service tests may
pass `expected_revision` when simulating an old read. Test concurrency with
separate application contexts/connections and inject failures after SQL writes,
not only before validation. Relevant groups:

```bash
pytest -q tests/test_mutation_integrity.py tests/test_mutation_migration.py tests/test_cash_account_policy.py tests/test_portfolio_transfers.py
```

The mutation receipt table has no automatic pruning: its history protects
successful retries and its monotonic IDs provide revisions. A future retention
change must preserve both contracts. Raw fixture seeding is for legacy/test
states only and deliberately bypasses these application guards.

Financial audit capture is automatic for the allowlisted ORM domain entities
inside the mutation owner. Do not issue bulk SQL financial updates/deletes that
bypass capture. Confirmed account removal is the deliberate exception: the
account's entire lifetime history is removed. When adding a persisted domain
field, review the audit allowlist; never serialize ORM internals or credentials.
Read through `Services(user_id).audit_repo.history(...)` or `get_by_id(...)`,
not an unscoped audit query. Returned revisions are immutable; JSON monetary
values are exact decimal strings. Do not add an audit commit or mutate revisions.

Test actual persisted before/after snapshots, no-op edits, receipt replay,
compound child deletion and failure **after audit INSERT**, not just failures
before business validation. Fixture cleanup deletes accounts to cascade lifetime
audit/receipt records; it must not disable append-only triggers. Use only
disposable database copies for migration tests.

```bash
pytest -q tests/test_financial_audit.py tests/test_financial_audit_migration.py tests/test_mutation_integrity.py
```

## Repository Safety

### Final-audit correction regressions

Run `pytest -q tests/test_final_audit_corrections.py
tests/test_session_identity_migration.py` and `node tests/overview_chart_ranges.js`.
Read-consistency regressions use separate connections and deterministic
interleaving. WAL is enabled only on disposable test databases so a writer can
commit while the read snapshot remains open; production journal policy is unchanged.
Session-identity migration tests preserve financial/audit rows and test failed
upgrade retry. Authentication helpers resolve the current random identity; do not
construct numeric/v1 sessions except when explicitly testing their rejection.

Do not open a standalone reporting boundary with pending ORM work. Compose
financial writes inside `mutation_transaction()` and let nested reporting join
that existing database transaction without owning its commit or rollback.

Never commit:

- `.env` or environment variants with secrets
- local SQLite databases
- virtual environments
- Python, pytest, or tool caches
- screenshots
- logs
- generated local artifacts such as `project-structure.txt`

## Workflow

1. Create or switch to a branch for the change.
2. Make focused edits.
3. Run validation commands.
4. Review `git diff`.
5. Commit with a concise message describing the behavior or documentation change.
6. Prefer squash-merge for a short-lived branch when the final branch history should be one coherent change.

Do not mix schema changes, financial calculation changes, UI redesigns, and documentation cleanup in one branch.
