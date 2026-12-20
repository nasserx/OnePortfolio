# OnePortfolio

OnePortfolio is a Flask app for keeping a manual investment record. Record
funding, trades and dividends across portfolios, then trace each total back
to the entries that produced it.

**Book Value is cash plus the cost basis of open positions.** OnePortfolio
does not fetch live quotes, connect to brokers or calculate market value or
unrealized gains.

[Quick start](#quick-start) · [Configuration](#configuration) · [Documentation](#documentation) · [Testing](#testing)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview.png" alt="Overview of five sample portfolios with a combined book value of 94,948.00 and a cumulative return of +18.69%">
</picture>

## Using OnePortfolio

- **Overview** shows all portfolios or one selected portfolio. Switch the ring
  between Book Value and Net Contributions. Each view ranks positive balances
  independently and combines any portfolios after the top three into Others.
- **Portfolios** shows one selected card's funding history and actions at a time.
  Record deposits, withdrawals and transfers between your own portfolios.
- **Assets** groups holdings by portfolio and symbol. Filter by portfolio,
  search for a symbol and open its row to see Entry History. Use the adjacent
  menu to buy, sell, record dividends or remove a tracked asset.
- **Entry History** shows cash flows, fees and sale results for individual
  records. Returning through Assets restores the portfolio filter and search.
- **Selecting entries** works the same in Funding History and Entry History.
  Edit and Remove stay visible above the table. Select one row to enable
  both, or several to enable only Remove. The header checkbox selects or
  clears the whole table. The count shows selected rows only. Press Escape
  to clear the selection. A removal either succeeds in full or leaves every entry in place.
  Removing a transfer affects both portfolios. Removing all entries for a
  symbol keeps the asset tracked.
- **Settings** shows profile and verification details, email sign-in and
  account controls. Sign-in and registration use an emailed one-time code.

The interface supports light and dark themes. Use the search button or
**Ctrl+K** to open the command palette. Desktop navigation can collapse to
icons. Smaller screens use a drawer and stack financial records with their
column labels. On short screens, scroll inside a financial form to reach the
remaining fields while its actions stay visible.

Monetary values display without currency symbols. All screenshots use the same
synthetic account at a browser viewport of 1440 × 960. Follow the Stocks
portfolio from its funding history to its holdings and the AAPL entry history.

| Portfolio funding | Holdings | Entry History |
| --- | --- | --- |
| [![Stocks portfolio and its five deposits in dark mode](docs/images/portfolios.png)](docs/images/portfolios.png) | [![Stocks holdings for AAPL, GOOGL, MSFT and NVDA](docs/images/assets.png)](docs/images/assets.png) | [![AAPL purchases, dividends and a partial sale in dark mode](docs/images/entry-history.png)](docs/images/entry-history.png) |

## Accounting model

Each account has its own portfolios and records. Transfers move cash between
portfolios in the same accounting unit. They do not change consolidated
capital, earnings or Net Contributions. Open positions and sales use average
cost. Asset entries record quantity, price, fees, date and notes.

OnePortfolio models a cash account, not margin or borrowing. Recorded funding must
cover purchases and withdrawals at each effective day's close; same-day inflows
and outflows are netted because execution times and settlement are not modeled.
Legacy cash deficits remain visible and repairable. See the
[cash-account policy](docs/FINANCIAL_READ_MODEL.md#cash-account-policy).

## Financial terminology

See the [canonical financial glossary](docs/DOMAIN_AND_CALCULATIONS.md) for all
names and formulas. Book Value remains Cash + Cost Basis. Cumulative P&L includes
realized trading results and cash dividends. Asset Return divides this P&L by
historical Purchase Cost including buy fees; portfolio Return uses all external
deposits plus incoming transfers; consolidated Return uses external deposits only.
Withdrawals never reduce historical capital. Redeposits and incoming transfer
round trips count again, intentionally diluting local return. Retained/reinvested
earnings are not portfolio contributions. Zero capital displays a dash, while
positive capital with zero earnings displays 0%. Sale rows remain trading-only.
These are cumulative, non-annualized accounting returns, not market performance.
Annualized returns, TWR, MWR, XIRR and external valuations are not implemented.

## Tech Stack

- Python 3
- Flask
- Flask-SQLAlchemy
- SQLite by default
- Flask-Login
- Flask-WTF CSRF support plus custom validation
- Flask-Mail for email delivery
- Flask-Limiter for auth rate limits
- Flask templates, Bootstrap 5, vanilla JavaScript, Chart.js and Flatpickr
- DM Serif Display, Geist and Tabler icons
- pytest

## Quick Start

Prerequisite: Python 3.8 or newer.

### Windows PowerShell

```powershell
git clone https://github.com/nasserx/OnePortfolio.git
cd OnePortfolio
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
# Paste the printed value into SECRET_KEY in .env, then:
python app.py
```

### Linux/macOS

```bash
git clone https://github.com/nasserx/OnePortfolio.git
cd OnePortfolio
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
# Paste the printed value into SECRET_KEY in .env, then:
python app.py
```

`SECRET_KEY` is required. A copied `.env.example` leaves it blank, and `python app.py` then stops at startup with `SECRET_KEY environment variable must be set`.

There is no separate database-initialization step. The application factory creates and migrates the SQLite database on startup, so the first `python app.py` prepares `portfolio.db` by itself.

To send sign-in and account-verification codes, configure the sender's
`EMAIL_USER` and `EMAIL_APP_PASSWORD`. Local development also sends real email.

The development server runs at `http://127.0.0.1:5000` by default. `python app.py` is the local entry point only: it selects the debug development configuration, while production runs the base configuration through `wsgi.py` (see [Deployment Notes](#deployment-notes)). Registered users manage only their own accounts and tenant-scoped portfolio data; the public application exposes no privileged cross-user role. Exceptional deployment or database maintenance remains outside the application authorization model.

## Configuration

For local development, copy `.env.example` to `.env` and fill in the values you need.
Do not commit `.env`. When deploying with `wsgi.py`, set the variables in the
host environment before starting the application.

Supported environment variables are defined in [config.py](config.py):

| Variable | Description |
| --- | --- |
| `SECRET_KEY` | Flask session and CSRF signing key. Read when `config.py` is imported, so `python app.py` does not exempt it: set it unless `FLASK_DEBUG` or pytest enables the dev-only insecure fallback. |
| `DATABASE_URL` | SQLAlchemy database URI. Defaults to local SQLite `portfolio.db`. |
| `EMAIL_USER` | Gmail sender address for authentication and account-verification codes. |
| `EMAIL_APP_PASSWORD` | Gmail app password for the sender account. Required for email delivery. |
| `SESSION_COOKIE_SECURE` | Controls Secure session cookies and HSTS. Unset/blank uses automatic mode: secure outside debug/test contexts. Explicit values are `1`/`true` or `0`/`false`; other values fail startup. |
| `RATELIMIT_STORAGE_URI` | Flask-Limiter storage URI. Unset/blank uses process-local `memory://`, suitable when one application process is authoritative for counters. Multi-process deployments require a shared Flask-Limiter backend and its deployment-specific client/service; none is bundled by this repository. |
| `DEV_AUTO_LOGIN` | Development-only first-user auto-login. Never enable in production. |
| `FLASK_DEBUG` | Development only. Affects Flask CLI debug mode, the dev-only secret fallback and automatic cookie security. Running `python app.py` selects the debug development configuration independently. |

### Gmail sender setup

Enable 2-Step Verification on the sending account, then
[create a Google app password](https://support.google.com/accounts/answer/185833)
and set it as `EMAIL_APP_PASSWORD`. Never put your Google Account password in
this field. Users receiving codes only need access to their inbox.

Existing deployments can keep using `EMAIL_PASSWORD`. A nonblank
`EMAIL_APP_PASSWORD` takes precedence. If it is missing or blank, OnePortfolio
reads `EMAIL_PASSWORD`. Remove the old variable after migrating the sender
credential and restarting the app.

### User sign-in

Authentication uses email plus a six-digit one-time code. Codes expire after 10
minutes, allow at most five failed verification attempts, and are rotated on
resend. A successful login has a rolling seven-day inactivity lifetime and a
30-day absolute lifetime. Sensitive account changes require authentication in
the preceding 15 minutes. Password and Google OAuth runtime paths are not
available, remember-me is not used, and the application publishes no shared
demo credentials.

## Project Structure

```text
OnePortfolio/
├── app.py                    # Local development entry point
├── wsgi.py                   # WSGI entry point
├── config.py                 # Environment-driven configuration
├── requirements.txt          # Python dependencies
├── requirements-dev.txt      # Test dependencies
├── design/                   # Approved screen references
├── scripts/                  # Brand icon generation
├── pytest.ini                # pytest configuration
├── tests/                    # Test suite
├── docs/                     # Project documentation
└── portfolio_app/
    ├── __init__.py           # Application factory, startup migrations, app wiring
    ├── models/               # SQLAlchemy models
    ├── repositories/         # Scoped data access
    ├── services/             # Business workflows
    ├── calculators/          # Financial calculations
    ├── forms/                # Form validation
    ├── routes/               # Flask blueprints
    ├── templates/            # Jinja templates
    ├── static/               # CSS, JavaScript, artwork and icons
    └── utils/                # Formatting, decimal, messages, email, OTP/session helpers
```

## Documentation

- [Domain and calculations](docs/DOMAIN_AND_CALCULATIONS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Financial read models](docs/FINANCIAL_READ_MODEL.md)
- [Development](docs/DEVELOPMENT.md)
- [Design system and interaction patterns](docs/DESIGN_SYSTEM.md)
- [Numeric inputs and transaction previews](docs/NUMERIC_INPUTS.md)
- [Migrations](docs/MIGRATIONS.md)

## Testing

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -v
python -m compileall portfolio_app
```

Tests live in `tests/` and use isolated databases. See
[Development](docs/DEVELOPMENT.md#validation-commands) for all JavaScript assertion
and syntax checks. Node.js is needed for those checks, not for application runtime.

[Schema 42](docs/MIGRATIONS.md#schema-42-portfolio-identity) prevents deleted
portfolio IDs from being reused. Refresh open forms after the upgrade.
The dividend-preservation gate stops upgrades
with unresolved dividend attribution or portfolio ownership before changing records.
It also checks historical numeric compatibility before upgrading; supported
fixed-point history retains its exact value. Previously deleted history requires
a backup or external evidence. See
[schema 41](docs/MIGRATIONS.md#schema-41-preserve-unattributed-dividend-history).
New financial inputs accept up to 256 characters, 64 integer digits and 64 decimal
places, without rounding; see [precision limits](docs/FINANCIAL_READ_MODEL.md#action-precision).
Schema 40's account-lifetime session identities intentionally invalidate older
login cookies; affected users sign in again.
See [Migrations](docs/MIGRATIONS.md#schema-40-account-lifetime-session-identity)
for deployment compatibility and upgrade guarantees.

## Deployment Notes

Use `wsgi.py` or your host's WSGI configuration to create the Flask app. Set required environment variables in the host environment rather than source control. Use HTTPS and set `SESSION_COOKIE_SECURE=1` for production deployments.

## License

MIT. See [LICENSE](LICENSE).

## Disclaimer

OnePortfolio is for personal record keeping and educational use. It does not provide financial advice and does not connect to any broker or market-data service.
