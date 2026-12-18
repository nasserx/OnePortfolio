# Architecture

OnePortfolio is a Flask application built around an application factory and layered request handling.

## Application Factory

`portfolio_app/__init__.py` defines `create_app(config_class=Config)`. The factory loads configuration, initializes extensions, registers blueprints, wires context processors and error handlers, and calls `run_startup_schema()` in `portfolio_app/migrations.py`, which runs the migration pass and then creates missing tables inside one exclusive startup schema lock.

The same factory is used by `app.py`, `wsgi.py`, and tests.

## Request Layers

The main application flow is:

`Routes -> Services -> Repositories -> Models`

Supporting layers:

- **Forms** validate request data and normalize user input.
- **Calculators** perform financial calculations from persisted records.
- **Templates** render the current state.

Routes should stay thin: they parse HTTP concerns, call forms/services/calculators, and select templates or JSON responses.

Authentication is email plus a one-time code. `AuthService` stages new accounts
through `PendingRegistration` and owns persisted `AuthChallenge` records for
both existing and new email targets. Challenge digests are HMAC-bound to their
purpose and target; plaintext codes are never persisted. Login challenges
expire after 10 minutes, allow five failed attempts, rotate on resend, and are
claimed atomically for single-use verification. Request and verification routes
are rate-limited by both client origin and normalized email target and expose
generic responses for known and unknown addresses.

Flask-Login continues to use signed client-side Flask sessions; no server-side
session store or remember identity is used. Each serialized identity binds the
random account-lifetime `User.session_identity` to `User.auth_generation`, the revocation source
of truth. The signed session also carries authentication issue, last-seen, and
recent-auth timestamps. Sessions fail closed without those timestamps, use a
rolling seven-day inactivity timeout, have a 30-day absolute lifetime, and
consider authentication recent for 15 minutes. Successful verification clears
pre-login session state before establishing the authenticated session.

Password and Google OAuth runtime routes are absent. Legacy password hashes,
reset/lockout columns, and `OAuthIdentity` rows remain inert for a short rollback
window; migration 35 advances every user's `auth_generation` so pre-cutover
sessions and remember identities cannot survive. Flask-Limiter storage is
selected through `RATELIMIT_STORAGE_URI`; its default `memory://` storage is
authoritative only when one application process owns the counters, while
multi-process deployments must provide a supported shared backend.

Code-send limits use that same Flask-Limiter backend and its configured strategy
(fixed windows by default). Start and resend requests share these counters:

| Flow | Routes sharing the counter | Target/account limit | Shared origin limit |
| --- | --- | --- | --- |
| Login / registration | `POST /login`, `POST /resend-code` | 3/hour per normalized email target | 10/hour per IP |
| Recent authentication | `POST /reauthenticate`, `POST /reauthenticate/resend` | 3/hour per account | 10/hour per IP |
| Email change | `POST /update-email`, `POST /settings/email/resend` | 3/hour per account | None |
| Account deletion | `POST /settings/delete/request` (both initial send and resend) | 3/hour per account | None |

Each flow has its own scope. Authenticated account counters use the immutable
`User.session_identity`, so changing either the proposed or confirmed email,
renewing a session, cancelling a pending change, or switching start/resend routes
does not reset the budget. Different accounts have separate account counters;
the additional origin counters intentionally remain shared by users on one IP.
Anonymous login/registration is keyed by normalized email, not a caller-supplied
account ID. The former separate 5/hour start and 3/hour resend allowances now
form one 3/hour allowance. The 10/hour resend IP allowance now also counts start
requests; start routes additionally retain their existing 10/15-minute IP limit
to protect against bursts across hourly window boundaries.

Only POST attempts are counted, before the route invokes a service or mail
sender. Valid CSRF requests reaching the limiter count even if form validation,
recent-auth checks, reservation checks, or mail delivery subsequently fail;
rejected requests never generate/rotate a code or change a reservation. GETs and
cancellation/confirmation routes do not spend the sending budget. Existing
verification attempt limits, recent-auth checks and CSRF protection remain in
place (deletion's own OTP still does not require redundant recent authentication).
Exhaustion uses the existing verification-request rate-limit message and error
handler: JSON/AJAX receives HTTP 429; HTML receives the existing form/error page,
except `/resend-code`, which retains its warning flash and redirect to code entry.
Allowances return after the configured strategy's window expires; with the default
fixed-window strategy the hour starts at the first counted request. `memory://`
counters are process-local and reset on restart; shared enforcement across workers
requires the configured shared storage backend, not a process-local Python lock.

## Services Container

`portfolio_app/services/factory.py` provides a `Services` container. Routes call `get_services()`, which stores one container per request on Flask `g`.

The container creates repositories and services with the current `user_id`, so each request gets a consistent scoped set of collaborators.

## Repositories and User Scoping

Repositories wrap database access. User-owned records are scoped through `Portfolio.user_id`; repository reads that accept ids should return nothing when the id does not belong to the current user.

This is a core safety property. Service and route code should avoid bypassing repositories for user-scoped mutations unless it preserves the same scoping.

Application users manage their own accounts and tenant-scoped portfolio data. The public application exposes no privileged cross-user role; exceptional deployment or database maintenance is outside its authorization model.

## Models

Models live in `portfolio_app/models/`:

- `User`: accounts, random account-lifetime session identity, authentication generation, inert rollback password/reset/lockout state, and pending account-security state. The legacy application-admin column has no model field and is dropped from upgraded databases by migration Step 32.
- `PendingRegistration`: staged passwordless signup state.
- `AuthChallenge`: purpose-bound authentication-code digest, expiry, attempt, and atomic-consumption state.
- `OAuthIdentity`: inert rollback data for a former external provider link; no tokens or secrets.
- `Portfolio`: user-owned portfolio bucket.
- `PortfolioEvent`: funding entries.
- `PortfolioTransfer`: one exact cash movement linking two same-owner portfolios;
  restrictive foreign keys protect the other endpoint during portfolio deletion.
- `Symbol`: tracked asset symbol per portfolio.
- `Transaction`: buy/sell asset entries.
- `Dividend`: investment cash dividend/distribution records.
- `MutationReceipt`: durable submission replay and account revision records.
- `FinancialAudit`: append-only persisted-domain revisions linked to receipts.

Email ownership/reservations share one availability policy in `AuthService`:
an assigned `User.email`, a live 24-hour `PendingRegistration`, or another user's
live pending email-change OTP reserves an address. Email-change claims expire
with the 10-minute code, or after exhausted attempts; expired/incomplete state
does not reserve an address. Availability checks are read-only. Replacing or
explicitly cancelling a pending change releases its old address and invalidates
the old code. `POST /settings/email/cancel` requires login, recent authentication
and the existing CSRF protection; no navigation/back link implicitly cancels it.

A failed delivery of an email-change code returns the address form with an
error and the entered address. The service rechecks the pending address and
code under the writer lock before releasing that reservation. A later request
remains valid. The existing send budget still counts failed delivery attempts.

Registration, email-change staging, resends and confirmations recheck reservations
under a SQLite `BEGIN IMMEDIATE` writer reservation, including refreshing objects
loaded before the lock. Services hold it through their commit; failures/early
returns roll back. A resend can renew an expired change only if the address is
still available. Registration and email-change confirmations check again before
assigning email; uniqueness errors roll back the whole claim and account change.
No schema change or automatic reassignment of overlapping legacy claims occurs.

A registration request for another user's live pending address sends no email
and creates no signup/challenge. It retains the same public redirect and generic
message as other authentication requests (with an unpersisted random token).
Rejected signup confirmations use the generic invalid/expired-code message;
email-change confirmations can report the existing email-in-use message. Existing
account login still uses its assigned email, independent of pending changes.

The concise user-facing label is Dividends. The `Dividend` model remains accurate
for investment cash dividends/distributions, not generic income.

## Calculators

`portfolio_app/calculators/portfolio_calculator.py` is the database-facing calculator facade. It derives totals from source records:

- Net Contributions
- Cash Balance
- Position Cost Basis
- book value
- Realized Trading P&L
- Dividend Income
- total realized earnings (money) and realized trading return (percentage)
- asset-level summaries

`portfolio_app/calculators/financial_math.py` contains pure deterministic financial calculations, including Average Cost Method transaction-list math and return percentage/display math. It has no Flask, SQLAlchemy, repository, service, or model dependency.

Calculators should use `Decimal` for financial math and should not introduce cached financial totals without a clear invalidation strategy.

Retained trading fields use `calculate_realized_trading_return(pnl, released_basis)`
at sale, asset, portfolio and global scopes. It divides summed trading P&L by
summed released basis, never averages percentages. Dividend Income, funding and
open basis are not inputs. `calculate_realized_earnings_metrics` separately
exposes monetary `total_realized_earnings = realized_trading_pnl + dividend_income`.
Zero basis is `None`/JSON null/dash, distinct from a break-even sale's Decimal zero.
These are realized trading measures, not total performance, TWR, MWR or XIRR.

Summary displays use the authoritative cumulative-capital policy: the pure
`calculate_cumulative_return` helper receives earnings including dividends and
the historical capital supplied to the reporting scope. Snapshot builders add
`purchase_cost_return` to assets and `paid_in_capital`/`capital_return` to portfolio
and global metrics, preserving trading fields. Portfolio capital includes
incoming transfers; global capital excludes them. The glossary specifies
reinvestment and repeated-funding semantics. No persistence change is required.

Aggregate consumers now use immutable asset, portfolio, and global snapshots
from `calculators/financial_snapshots.py`. `PortfolioCalculator` loads scoped
inputs; the snapshot builders compose the existing pure arithmetic and canonical
ordering helper. Routes consume snapshot adapters instead of defining financial
formulas. See [Canonical financial reads](FINANCIAL_READ_MODEL.md) for the
canonical API contracts, exact storage and remaining calculation limits.

One `replay_symbol_transactions` call now produces both aggregate state and
immutable per-transaction financial projections. Asset snapshots expose those
projections by transaction ID; Assets uses them independently of presentation
order. Schema 36 removes stored `Transaction.average_cost` and `net_amount`
and their compatibility writers. Context-free model P&L properties are removed;
transaction serialization requires an explicit canonical projection and portfolio
name, with no hidden history/relationship queries. Raw edit inputs remain separate.

Financial persistence uses `utils/exact_decimal.py::ExactDecimalText`: finite
Decimal -> canonical ordinary decimal TEXT -> Decimal, without binary float or
scale quantization. It covers transaction price/quantity/fees, Dividend amount,
and PortfolioEvent amount_delta. Numeric sign CHECKs move to service validation;
NOT NULL, TEXT storage checks and ownership foreign keys remain in SQLite.
Services preserve quantity walks and cash validation without writing derived
history. Financial aggregation stays in Python, never SQL arithmetic on TEXT.
Calculation uses `utils/financial_arithmetic.py`, not the ambient Decimal context:
finite sums/differences/products are exact in operand-sized private contexts,
and each symbol replay fixes one deterministic half-even division budget from
all raw operands. Division precision is `max(28, 2*S + C) + 28`, where `S` is
the significant decimal-position span (including units) and `C` the operand-count
carry digits. The minimum 56 digits retains the former 28-digit resolution plus
28 guard digits; the dynamic term covers raw product widths and larger inputs.
No process-wide context is changed. Snapshot aggregation and mutation validation
share exact finite helpers; services do not silently round holdings/cash checks.

Three independent contracts now apply: **persistence** stores exact raw decimal
TEXT without a fixed scale; **calculation** preserves finite operations exactly
and rounds divisions under the documented local policy; **display** keeps all
existing visible precision/rounding/formatters. Recurring expansions remain
approximate, and extreme input spans remain bounded by platform/resources.
See [Calculation precision](FINANCIAL_READ_MODEL.md#phase-7-three-independent-precision-layers).
See [schema 36 conversion and rollback](MIGRATIONS.md#schema-36-exact-decimal-storage).

## Forms

Forms live in `portfolio_app/forms/`. They validate request payloads for auth, portfolios, funding entries, assets, asset entries, and Dividend Income. They also normalize common inputs before service code receives them.

## Main Data Flow

Internal transfers use `TransferService`/`PortfolioTransferRepository`, the same
cash mutation reservation and canonical daily ledger. A single row is projected
into two portfolio histories by `portfolio_history.py`; it is never rewritten as
Deposit/Withdrawal. Prospective edit/delete validation covers every old/new
endpoint before one commit. Portfolio snapshots expose signed internal flows
separately from external Net Contributions; global flows cancel. Schema 37 adds
the raw transfer table without changing existing financial rows.

Individual portfolio deletion is blocked while a transfer is linked. Confirmed
whole-account deletion resolves only transfers with both endpoints owned by that
account before the existing portfolio cascades, in the same transaction.

Cash-account validation uses `services/cash_account.py` and the pure
`calculators/daily_cash.py` ledger. All cash-affecting service mutations compare
complete pre/prospective end-of-day paths before changing ORM records. This is
separate from the unchanged canonical Buy-before-Sell cost-basis walk. Same-day
inflows/outflows net together; there is no intraday or settlement model. Legacy
deficits remain readable and can be repaired without worsening their historical
minimum. See [cash policy](FINANCIAL_READ_MODEL.md#cash-account-policy).

Typical asset-entry creation:

1. Authenticated, CSRF-protected POST supplies a signed form submission token.
2. `utils/mutation_requests.py` reserves the SQLite writer, checks a durable retry
   receipt, and checks the rendered account revision for edits/removals.
3. Form validates and cleans fields; route calls `TransactionService`.
4. Service checks ownership, cash, quantity, chronology, and business rules.
5. Repositories flush raw changes; the transaction owner saves the successful
   response receipt and commits both together. Errors roll everything back.
6. Subsequent reads replay raw facts into financial projections; no derived history is written.
7. Route returns JSON or redirects. Repeating the same successful submission
   returns its saved response without executing the service again.

## Financial mutation ownership

### Coherent financial reads

`repositories/read_snapshot.py` owns a real deferred SQLite `BEGIN` around a
complete report, rather than relying on SQLAlchemy's logical Session transaction.
Asset/portfolio/global snapshots, Assets and Portfolios history contexts, and
daily cash-ledger reads share this boundary. Nested reads join the same snapshot.
Standalone reads require a clean Session, refresh cached ORM data, and use
connection-local `query_only` protection. They release only their own physical
read transaction; they never commit pending application work. Reads inside an
existing database transaction join that owner without committing or rolling it
back. Mutation validation therefore retains its existing writer reservation.

No writer reservation or journal-mode change is introduced for reporting.
In SQLite rollback-journal mode a reader may briefly delay a writer's commit;
in WAL mode committed concurrent writes remain invisible to that read snapshot.
Assets also includes canonical dividend-only symbols in its history groups,
without persisting synthetic symbols, trades, or quantities.

Allocation chart calculations and totals remain Decimal until final chart
serialization. Values outside finite nonzero binary-number representation use
the existing chart empty-state surface with a numeric-range message. Canonical
metrics, exact API values, and the portfolio table are unaffected.

### Account-lifetime authentication

Schema 40 gives each account a unique random `session_identity`. Version-2
Flask-Login identities bind it to `auth_generation`; numeric IDs are solely
database relationships, not session authority. Existing sessions require a new
login at upgrade. Generation-based invalidation and account deletion still apply.
Protected financial submissions recheck that same lifetime identity under the
writer reservation, so account deletion/rowid reuse between authentication and
validation cannot retarget an in-flight request.
Authenticated financial GET responses also recheck the account identity inside
the read snapshot and retain that snapshot through response rendering. A read
already authenticated before account deletion cannot reveal a replacement account.

### Mutation owner

`services/mutation.py` owns `BEGIN IMMEDIATE`, flush, commit and rollback for
trades, dividends, funding, transfers, symbols, portfolios and confirmed account
removal. A direct top-level service call owns its transaction; an HTTP submission
owns the larger service-plus-receipt-plus-audit transaction. Nested services join that owner,
never commit independently, and poison the whole operation on failure. An
SQLAlchemy commit guard rejects accidental nested/helper commits. Entry requires
a clean session and no manually opened database transaction.

The SQLite reservation precedes current-state reads and lasts through commit.
It serializes cash and quantity validation together, including historical edits
and multi-record deletion. No financial mutation is performed by GET. Read-only
snapshot/Max endpoints do not reserve the writer. Non-SQLite mutation backends
are rejected until an equivalent locking contract is implemented.

Schema 38 adds `MutationReceipt`, with a unique `(user_id, operation_key)` and a
monotonic ID. It stores a payload digest and the successful HTTP response, not
financial calculations. Receipts are committed with the financial writes and
survive retries, separate workers and application restarts. Failed operations
do not consume their token. A changed payload/path cannot reuse a consumed token.
Each rendered form receives a new random signed intent, so intentionally
identical records remain possible. CSRF and ownership checks remain independent.

The latest receipt ID is the account's optimistic mutation revision. It is
captured before page financial records are read, so a concurrent write during
rendering cannot label stale fields with a newer revision. Edits and deletes
compare that signed revision under the writer reservation. This is deliberately
conservative: *any* intervening financial mutation in that account
requires refreshing an old edit/confirmation, including metadata edits and bulk
removals. Creates instead revalidate current cash/quantity and may coexist. A
successful retry is recognized before the stale check. Direct scoped service
calls advance the same revision and may pass `expected_revision`; without an
HTTP submission token, each direct invocation is a distinct intended operation.

Receipts are retained for the account lifetime and cascade on whole-account
deletion. The existing one-time deletion challenge and authentication checks
make retries after account removal ineffective. Individual portfolios linked to
transfers still cannot be removed. Direct SQL/ORM writes outside these services
remain unsupported application mutation paths and do not advance revisions.

Audited mutation surface (all state-changing routes are POST):

| Routes | Service | Records/repositories | Boundary |
| --- | --- | --- | --- |
| `/transactions/add`, `/edit/<id>`, `/delete/<id>` | TransactionService | TransactionRepository / Transaction | Shared mutation owner |
| `/transactions/dividends/add`, `/edit/<id>`, `/delete/<id>` | TransactionService | DividendRepository / Dividend | Shared mutation owner |
| `/transactions/symbols/add`, `/symbols/delete` | TransactionService | Symbol, Transaction, Dividend repositories | One atomic bulk operation |
| `/portfolios/add`, `/rename/<id>`, `/delete/<id>` | PortfolioService | PortfolioRepository and child cascades | Shared owner; linked transfers restrict deletion |
| `/portfolios/deposit/<id>`, `/withdraw/<id>`, `/events/edit/<id>`, `/events/delete/<id>` | PortfolioService | PortfolioEventRepository | Shared mutation owner |
| `/portfolios/transfers/add`, `/transfers/edit/<id>`, `/transfers/delete/<id>` | TransferService | PortfolioTransferRepository | Both endpoint validations and one linked write |
| `/settings/delete/verify` | AuthService | UserRepository, owned transfers and account cascades | OTP validation and complete removal under one owner |

Initial Funding is a legacy funding-entry type, not a separate current create
endpoint. Its edits/deletes use the same event service. The portfolio-summary,
holdings and withdrawal-Max JSON endpoints are read-only; no alternate financial
JSON write path bypasses these services. Registration/email/login/challenge
operations are nonfinancial and retain their existing authentication boundaries.

Assets Sell Max accepts a holdings response only for the latest request and the
current portfolio, symbol and sale date while its dialog is open. Changing the
selection or closing the dialog invalidates the cached quantity. Max stays
disabled during loading and after failure. Late successes and failures cannot
replace that state, including after reopening the same selection. Max copies the
exact decimal string; final sale validation remains authoritative on the server.

### Append-only financial history (schema 39)

`FinancialAudit` records committed create/update/delete revisions for Portfolio,
Transaction, PortfolioEvent (including Initial), Dividend, PortfolioTransfer and
tracked Symbol records. `services/financial_audit.py` captures server-side
persisted before values before the first ORM flush inside `mutation_transaction()`.
After all financial writes, the owner reads final persisted values and appends
audit rows against the same successful `MutationReceipt.id`, before committing.
Financial writes, receipt and audit either all commit or all roll back. The
audit writer never commits. Retry replay never invokes the financial services
again and therefore never adds an audit row.

Each revision contains owner ID, entity table/type, stable entity ID, action,
UTC creation timestamp and nullable before/after JSON text. Entity IDs are not
foreign keys: deleting a portfolio or symbol retains a separate before snapshot
for each deleted child. One receipt groups all rows of a compound operation.
Multiple changes to one entity within that transaction describe its original
and final committed states, not uncommitted intermediate revisions.

Snapshots use explicit persisted-domain field allowlists in
`repositories/financial_audit_repository.py`: no ORM internals, credentials,
submission/CSRF tokens or calculated financial metrics. JSON keys are sorted;
Decimal values use canonical exact ordinary decimal strings, never floats or UI
formatting. Stored DateTimes serialize with ISO microseconds; null stays null.
Automatic `updated_at` differences alone do not create a revision; meaningful
updates retain the full timestamps. Normalized no-op edits still follow Phase 13
receipt/revision behavior but add no misleading audit event.

`Services(user_id).audit_repo` exposes only tenant-filtered history and ID reads,
returning immutable revision objects ordered by timestamp then ID, with bounded
pagination. It has no ordinary update/delete interface. ORM guards and SQLite
triggers reject audit updates and individual deletes. Confirmed whole-account
deletion is the retention exception: its user cascade removes that account's
audit rows and receipts atomically. It does not retain an account-deletion event.
An individual portfolio deletion never deletes audit history.

Audit is historical evidence, not accounting authority or stale-write control:
calculators never read it; the latest Phase 13 receipt still controls stale
edits. No pre-upgrade history is invented. Administrative SQL/imports outside the
supported mutation boundary are not audited; future financial workflows must
use the boundary and ORM writes (or explicitly extend capture for bulk SQL).
This is account-lifetime application history, not tamper-proof external archival.

Overview reads records through scoped services/repositories, then calls calculator helpers to build totals, portfolio summaries, and allocation chart data.

## Templates, Static Files, and Tokens

Templates live in `portfolio_app/templates/`. Static files live in `portfolio_app/static/`.

`portfolio_app/static/css/tokens.css` is the primary design-token source. `base.css`, `components.css`, `app.css`, `landing.css`, and page templates consume those tokens. Client behavior is split across [JavaScript modules](../portfolio_app/static/js/).
The [interaction ownership table](DESIGN_SYSTEM.md#interaction-ownership) identifies
the code responsible for navigation, charts, dialogs, lists, validation and feedback.

Third-party frontend assets use exact versions. Stable CDN scripts and
stylesheets loaded directly by production HTML carry SHA-384 Subresource
Integrity metadata and anonymous CORS mode. Bootstrap CSS remains an explicit
exception because `tokens.css` imports it into the `vendor` cascade layer;
Google Fonts responses are also not assigned fixed integrity values. The
enforced CSP uses one cryptographically random nonce per request for executable
inline scripts, with the same nonce present in the response header and rendered
script elements; script `unsafe-inline` is disabled and inline event-handler
attributes remain prohibited. Inline styles remain permitted for current UI
behavior. jsDelivr remains an explicit external-script trust boundary, with
intended directly loaded stable assets protected by the integrity metadata above.

See [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) for UI constraints.

## Important Files

- `portfolio_app/__init__.py`: application factory and app-level wiring.
- `portfolio_app/migrations.py`: SQLite schema migration runner and migration steps.
- `config.py`: environment-driven configuration.
- `portfolio_app/services/factory.py`: per-request services container.
- `portfolio_app/services/transaction_service.py`: asset entries, Dividend Income, symbols, chronology, and cash/quantity rules.
- `portfolio_app/services/portfolio_service.py`: portfolios and funding entries.
- `portfolio_app/calculators/portfolio_calculator.py`: database-backed financial aggregation.
- `portfolio_app/calculators/allocation_charts.py`: Overview allocation chart data for By Book Value and By Net Contributions.
- `portfolio_app/calculators/financial_math.py`: pure financial math.
- `portfolio_app/routes/`: HTTP endpoints.
- `tests/`: regression and behavior tests.

## Architectural Risks

- `portfolio_app/__init__.py` is large because it still contains app wiring, extension setup, error handlers, security headers, and blueprint registration.
- `PortfolioCalculator` is large because it owns portfolio, asset, cash, and return calculations.
- `TransactionService` coordinates asset entries, Dividend Income, symbols and prospective cash/quantity validation; it does not persist recalculated projections.

Safe future work should define boundaries first, add tests around existing behavior, then move one responsibility at a time. Avoid broad rewrites that mix behavior changes with file movement.

## Final financial vocabulary and presentation

All active financial read-model/JSON keys use the canonical names in
[the glossary](DOMAIN_AND_CALCULATIONS.md). Temporary capital/cash/return aliases
were removed in Phase 9; the complete API rename map is in
[Financial reads](FINANCIAL_READ_MODEL.md#phase-9-api-and-identifier-changes).
Dividend and PortfolioEvent remain valid persistence models. No schema change.
The Overview selector resolves `portfolio_id` against the signed-in user's
existing snapshot. The Assets route filters holdings by portfolio name and
resolves `asset` only within that list. Entry History identifies a portfolio
and symbol together. The search text stays in the URL fragment. The original
server-side ownership checks remain authoritative for mutations.

Both history tables submit one signed `POST /portfolios/history/remove`.
`HistoryRemovalForm` accepts distinct typed IDs from one portfolio and, for
asset entries, one symbol. `HistoryService` resolves the entire selection
through owner-scoped repositories. It replays the remaining trade quantities
and validates the proposed daily cash balances in each affected portfolio,
including the opposite end of every transfer, before deleting any record.
The receipt and per-record audit rows commit with the removal. The original
single-entry endpoints remain available.

See [user-facing placement](DOMAIN_AND_CALCULATIONS.md#user-facing-placement)
for the relationship between display labels and financial identifiers.
The cumulative-capital policy changes summary semantics explicitly;
sale-row trading calculations and arithmetic precision remain unchanged.
