# OnePortfolio

OnePortfolio is a Flask app for tracking investments manually across multiple
portfolios. Record deposits, withdrawals, transfers, trades and dividends, then
trace a portfolio total back to the entries behind it.

**Book Value = cash + the cost basis of open positions.** OnePortfolio does
not connect to brokers, fetch live prices or calculate market value or
unrealized gains.

[Quick start](#quick-start) · [Using OnePortfolio](#using-oneportfolio) · [Accounting model](#accounting-model) · [Configuration](#configuration) · [Testing](#testing) · [Deployment](#deployment-notes) · [Documentation](#documentation)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview.png" alt="Overview of five sample portfolios with a combined book value of 94,948.00 and a cumulative return of +18.69%">
</picture>

## Quick start

Use Python 3.8 or newer. [CI](.github/workflows/ci.yml) tests 3.8, 3.10 and
3.12. The public landing page includes sample data. Registration and sign-in
require a [Gmail sender](#gmail-sender-setup).

### 1. Get the source

```bash
git clone https://github.com/nasserx/OnePortfolio.git
cd OnePortfolio
```

If you downloaded a ZIP, extract it and open a terminal in the directory
containing `app.py`.

### 2. Create and activate a virtual environment

#### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

#### Linux/macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies and configure the app

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy [.env.example](.env.example) to `.env` if you don't already have one.
Use `Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` on
Linux and macOS.

- Paste the generated value into `SECRET_KEY`. Startup fails if you leave the
  template unchanged.
- For sign-in, set `EMAIL_USER` and `EMAIL_APP_PASSWORD`. Local development
  sends real email.
- Keep `.env` private and out of version control.

### 4. Start the development server

If you already have a database, read the [upgrade notes](#upgrading-an-existing-database)
before starting the app.

```bash
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Startup creates
`portfolio.db` beside `config.py` by default and applies any pending SQLite
migrations. No separate database command is needed.

## Using OnePortfolio

1. **Portfolios** — Create a portfolio and fund it. Select a card to view
   Funding History, deposit, withdraw or transfer cash to another portfolio.
2. **Assets** — Choose **Add Asset** to track a symbol in a portfolio.
   Choose **Open** to see what you still hold or **Closed** to see positions
   sold in full. **All** also includes symbols with no purchases, marked
   **No Position**. You can filter by portfolio and search by symbol. Only the
   portfolio filter changes the summary. Use the asset menu to buy, sell or
   record dividends. Trade previews include fees in **Purchase Cost** and
   deduct them from **Net Proceeds**.
3. **Entry History** — Open an asset to inspect individual cash flows, fees
   and sale results. Very small prices and average costs show extra decimal
   places so a positive value stays visible. Returning through the Assets
   link restores the selected portfolio, position filter and symbol search.
4. **Overview** — Review all portfolios or select one. Portfolio Split ranks
   positive balances independently for Book Value and Net Contributions.
   Each view shows up to three portfolios and groups any other positive
   balances as **Others**. If a visible portfolio has that name, the chart
   uses a different label for the group. When a portfolio has negative net
   contributions, the chart labels its subtotal **Positive Net Contributions**.
   The account summary still includes the negative amount.

Follow **Stocks** from funding to holdings to a partial sale of **AAPL**.
The screenshots use one synthetic account and a 1440 × 960 viewport at 2×
resolution. Amounts appear without currency symbols.

| Portfolio funding | Holdings | Entry History |
| --- | --- | --- |
| [![Stocks portfolio and its five deposits in dark mode](docs/images/portfolios.png)](docs/images/portfolios.png) | [![Stocks holdings with four open positions, TSLA closed and V marked No Position](docs/images/assets.png)](docs/images/assets.png) | [![AAPL purchases, dividends and a partial sale in dark mode](docs/images/entry-history.png)](docs/images/entry-history.png) |

Use **Ctrl+K** or **⌘K** for the command palette. Switch themes in the
navigation bar and manage your account in **Settings**. Column headings
stay visible as tables scroll. Narrow screens stack records with labels.

### Editing and removing records

In **Funding History** and **Entry History**, select one row to edit or
remove it, or several to remove them together. Use the select-all checkbox
or press **Escape** to clear the selection. A batch removal succeeds or
fails as a unit.

- Removing every entry for a symbol keeps the asset tracked. **Remove Asset**
  deletes the tracker, trades and dividends for that symbol in that portfolio.
- Removing a transfer updates both portfolios. A portfolio with linked
  transfers cannot be deleted until you resolve those transfers.

## Accounting model

OnePortfolio uses average cost for positions and sales. Each account has
its own portfolios. Transfers move cash between portfolios in the same unit
without changing the account's total cash, earnings or net contributions.
There is no currency conversion.

### Financial terminology

**Net Contributions** are external deposits (including initial funding) minus
withdrawals. **Cumulative P&L** combines realized trading gains or losses
with cash dividends. To calculate a return, divide earnings by the base for
that view and multiply by 100.

| View | Earnings | Base |
| --- | --- | --- |
| Overview, all portfolios | Cumulative P&L | Gross external deposits |
| One portfolio | Cumulative P&L | Gross external deposits plus incoming transfers |
| One asset | Cumulative P&L | Historical purchase cost, including buy fees |
| One sale | Net sale proceeds minus released cost basis | Cost basis released by that sale |

The sample account has 80,000.00 in deposits and no withdrawals. Its
14,948.00 in earnings bring Book Value to 94,948.00. Dividing 14,948.00
by 80,000.00 gives a cumulative return of **+18.69%** after rounding.

Withdrawals and outgoing transfers do not reduce historical paid-in capital.
Redeposits count again. Incoming transfers count only at the portfolio level.
Reinvested earnings add to asset purchase cost without creating a deposit.
With a zero base, the return displays a dash. With a positive base and no
earnings, it displays 0.00%. Returns are cumulative and non-annualized.
See the [financial glossary](docs/DOMAIN_AND_CALCULATIONS.md) for formulas.

### Cash and precision

- Fund purchases, withdrawals and outgoing transfers on or before their
  effective date. The app nets same-day cash flows and checks closing cash
  on every affected day. A later deposit cannot cover an earlier shortfall.
- **Max** on a withdrawal uses the lowest closing cash balance from the
  selected date onward, rounded down to cents and capped at the entry limit.
  If that balance is negative, the suggested amount is zero.
  On a sale, **Max** accounts for later trades to prevent overselling.
  The server checks both operations again on submission.
- Calculations use Decimal arithmetic. Input limits and display rounding are
  separate. New amounts, quantities, prices and fees allow up to 256 input
  characters, 64 integer digits and 64 decimal places. The app rejects
  oversized inputs without rounding them to fit.

See [precision limits](docs/FINANCIAL_READ_MODEL.md#action-precision) and
[the cash-account policy](docs/FINANCIAL_READ_MODEL.md#cash-account-policy),
including how to repair a historical deficit.

## Configuration

`python app.py` loads `.env` before [config.py](config.py) reads the settings.
Restart the app after changing them. For deployment, set the values in the
host environment before importing `wsgi.py`.

| Variable | Purpose and default |
| --- | --- |
| `SECRET_KEY` | Signs sessions and CSRF tokens. Set a unique value before startup. |
| `DATABASE_URL` | SQLite URI. Empty uses `portfolio.db` beside `config.py`. Startup migrations require SQLite. |
| `EMAIL_USER` | Gmail address used to send verification codes. |
| `EMAIL_APP_PASSWORD` | App password for the Gmail sender. Required for delivery. |
| `SESSION_COOKIE_SECURE` | Controls the Secure cookie flag and HSTS. Accepts `1`/`true` or `0`/`false`. Blank selects automatic mode. |
| `RATELIMIT_STORAGE_URI` | Defaults to `memory://` per process. Multiple workers need a shared backend. |
| `DEV_AUTO_LOGIN` | Off by default. In local development, `1` signs in the first existing user without a code. It does not create an account. |
| `FLASK_DEBUG` | Leave at `0` in production. Affects the Flask CLI and the configuration defaults described below. |

**Local HTTP.** Automatic cookie security is evaluated when `config.py` is
imported. With `FLASK_DEBUG=0` and a blank `SESSION_COOKIE_SECURE`, secure
cookies and HSTS remain enabled even though `python app.py` starts the debug
server. If your browser drops the session over local HTTP, set
`SESSION_COOKIE_SECURE=0` in your local `.env` only.

With `FLASK_DEBUG=1` or under pytest, automatic mode omits the Secure flag
and HSTS. A missing key then falls back to a development secret. Always set
your own key. The app rejects `DEV_AUTO_LOGIN=1` outside debug or test mode.

### Gmail sender setup

OnePortfolio sends codes through Gmail SMTP. Enable 2-Step Verification on
the **sending account**, then [create a Google app password](https://support.google.com/accounts/answer/185833)
and put it in `EMAIL_APP_PASSWORD`. Some accounts restrict app passwords.
Never use the regular Google Account password. Recipients only need access
to their inbox.

For existing installations, a nonblank `EMAIL_APP_PASSWORD` takes precedence.
If it is missing or blank, the app reads the legacy `EMAIL_PASSWORD` instead.

### User sign-in

New and returning users enter their email and a six-digit code. Each code
expires after 10 minutes or five failed attempts. Resending replaces the code.
Sessions expire after seven days of inactivity or 30 days from sign-in,
whichever comes first. Changing the sign-in email requires authentication
within the last 15 minutes. Account deletion requires a separate email code.

## Testing

Use the activated virtual environment and make `node` available on `PATH`.
The Python suite runs a JavaScript transaction preview test. CI uses Node.js
22 for that test and for the standalone JavaScript checks. Running the app
itself requires no Node.js installation.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

Tests use isolated databases. Layout tests look for Chrome, Edge or Chromium.
Set `ONEPORTFOLIO_TEST_BROWSER` to select an executable. Without a browser,
these tests skip locally and fail in CI. See
[validation commands](docs/DEVELOPMENT.md#validation-commands) for the
JavaScript syntax checks and assertion scripts.

## Deployment notes

Serve `wsgi:application` from [wsgi.py](wsgi.py) with a WSGI server.
Use HTTPS, set `SESSION_COOKIE_SECURE=1` and keep `FLASK_DEBUG` and
`DEV_AUTO_LOGIN` off. Reserve `python app.py` for local development.

Keep the SQLite database on persistent, writable storage. Multiple application
processes need a shared rate-limit backend configured via `RATELIMIT_STORAGE_URI`.
Install the backend client and provide the service separately.

### Upgrading an existing database

Stop older workers and back up the database before starting the new version.
Startup runs migrations automatically. Review the [migration guide](docs/MIGRATIONS.md)
before upgrading, especially when crossing these versions.

- [Schema 42](docs/MIGRATIONS.md#schema-42-portfolio-identity) prevents reuse
  of deleted portfolio IDs. Refresh forms opened before the upgrade.
- [Schema 41](docs/MIGRATIONS.md#schema-41-preserve-unattributed-dividend-history)
  checks dividend attribution, ownership and historical numeric compatibility.
  Resolve reported problems on a copy before retrying. Previously deleted
  history requires a backup or other evidence.
- [Schema 40](docs/MIGRATIONS.md#schema-40-account-lifetime-session-identity)
  invalidates older login cookies. Affected users sign in again.

## Tech stack

- **Backend** — Python, Flask, SQLite, Flask-SQLAlchemy, Flask-Login,
  Flask-WTF, Flask-Mail and Flask-Limiter.
- **Frontend** — Jinja, Bootstrap 5, vanilla JavaScript, Chart.js and Flatpickr.
  The interface uses DM Serif Display, Geist and Tabler icons.

## Project structure

| Path | Responsibility |
| --- | --- |
| [app.py](app.py) · [wsgi.py](wsgi.py) · [config.py](config.py) | Entry points and configuration |
| [Application factory](portfolio_app/__init__.py) · [Migrations](portfolio_app/migrations.py) | App setup and SQLite upgrades |
| [Routes](portfolio_app/routes/) · [Forms](portfolio_app/forms/) | HTTP requests and input validation |
| [Services](portfolio_app/services/) · [Calculators](portfolio_app/calculators/) | Workflows and financial calculations |
| [Repositories](portfolio_app/repositories/) · [Models](portfolio_app/models/) | User-scoped data access and storage |
| [Templates](portfolio_app/templates/) · [Static assets](portfolio_app/static/) · [Design](design/) | Interface and approved screen references |
| [Utilities](portfolio_app/utils/) · [Tests](tests/) | Shared helpers and test suite |

## Documentation

- [Domain and calculations](docs/DOMAIN_AND_CALCULATIONS.md) · [Financial read models](docs/FINANCIAL_READ_MODEL.md)
- [Architecture](docs/ARCHITECTURE.md) · [Development](docs/DEVELOPMENT.md) · [Migrations](docs/MIGRATIONS.md)
- [Design system](docs/DESIGN_SYSTEM.md) · [Numeric inputs and transaction previews](docs/NUMERIC_INPUTS.md)

## License

[MIT](LICENSE).

## Disclaimer

OnePortfolio is for personal record keeping and educational use. It does not
provide financial advice.
