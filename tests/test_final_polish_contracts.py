"""Durable contracts for the final UI-foundation presentation polish."""

import re
from pathlib import Path
from portfolio_app.services.overview_service import OverviewService


ROOT = Path('portfolio_app')
COMPONENTS = (ROOT / 'static/css/components.css').read_text(encoding='utf-8')
ASSETS = (ROOT / 'templates/assets.html').read_text(encoding='utf-8')
BASE = (ROOT / 'templates/base.html').read_text(encoding='utf-8')
LANDING_TEMPLATE = (ROOT / 'templates/landing.html').read_text(encoding='utf-8')
MAIN = (ROOT / 'static/js/main.js').read_text(encoding='utf-8')
PREVIEWS = (ROOT / 'static/js/transaction_previews.js').read_text(encoding='utf-8')
LANDING = (ROOT / 'static/js/landing.js').read_text(encoding='utf-8')
OVERVIEW = (ROOT / 'static/js/overview_charts.js').read_text(encoding='utf-8')
FORMATTERS = (ROOT / 'static/js/display_formatters.js').read_text(encoding='utf-8')


def _rule(source, selector):
    match = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', source)
    assert match, f'missing rule for {selector}'
    return match.group(1)


def test_calculated_transaction_summary_has_one_neutral_shared_contract():
    assert ASSETS.count('class="tx-preview" aria-live="polite"') == 2
    assert "'Net Proceeds:' : 'Purchase Cost:'" in PREVIEWS
    assert "className = 'tx-preview__label'" in PREVIEWS
    assert "className = 'tx-preview__value'" in PREVIEWS

    summary = _rule(COMPONENTS, '.tx-preview')
    label = _rule(COMPONENTS, '.tx-preview__label')
    value = _rule(COMPONENTS, '.tx-preview__value')
    assert 'margin-top: var(--space-2)' in summary
    assert 'font-size: var(--text-sm)' in summary
    assert 'color: var(--muted-foreground)' in label
    assert 'color: var(--foreground)' in value
    assert 'font-variant-numeric: tabular-nums' in value

    contract = summary + label + value
    assert not re.search(r'--financial-|--portfolio-chart-|#[0-9a-f]{3,8}\b', contract, re.I)
    for edge in ('border:', 'background:', 'box-shadow:'):
        assert edge not in contract


def test_transaction_preview_keeps_exact_arithmetic_at_presentation_boundary():
    # Production BigInt results are compared with Python in preview tests.
    assert 'result.formatted_amount' in PREVIEWS
    assert 'parseFloat' not in PREVIEWS
    assert 'Number(' not in PREVIEWS
    assert 'price * quantity' not in MAIN + PREVIEWS


def test_only_landing_demo_formats_chart_numbers_in_the_browser():
    assert "new Intl.NumberFormat('en-US'" in FORMATTERS
    assert 'minimumFractionDigits: 2' in FORMATTERS
    assert 'maximumFractionDigits: 2' in FORMATTERS
    assert "number.toFixed(precision) + '%'" in FORMATTERS

    assert "filename='js/display_formatters.js'" in LANDING_TEMPLATE
    assert "filename='js/display_formatters.js'" not in BASE
    assert 'window.OnePortfolioDisplay' in LANDING
    assert 'window.OnePortfolioDisplay' not in OVERVIEW
    assert 'new Intl.NumberFormat' not in LANDING + OVERVIEW
    assert '.toFixed(' not in OVERVIEW

    assert 'landing_preview.metrics.capital_return|fmt_display_percent(signed=True)' in LANDING_TEMPLATE
    assert "display.percentage(shares[index], 1, false)" in LANDING


def test_landing_and_overview_share_structured_allocation_legend_contract():
    assert "row.className = 'allocation-legend__row';" in LANDING
    assert (
        "toggle.className = 'allocation-legend__row allocation-legend__toggle';"
        in OVERVIEW
    )
    for script in (LANDING, OVERVIEW):
        assert "className = 'name'" in script
        assert "className = 'value'" in script
        assert 'append(swatch, ' in script
    assert "className = 'pct'" in LANDING
    assert "className = 'pct'" not in OVERVIEW

    row = _rule(COMPONENTS, '.allocation-legend__row')
    value = _rule(COMPONENTS, '.allocation-legend .value')
    pct = _rule(COMPONENTS, '.allocation-legend .pct')
    assert 'display: grid' in row
    assert 'grid-template-columns:' in row
    assert 'gap:' in row
    assert 'text-align: right' in value
    assert 'text-align: right' in pct
    assert 'font-variant-numeric: tabular-nums' in value + pct


def test_landing_sample_book_value_and_percentages_are_consistent():
    # Chart presentation alone uses binary numbers; the source metrics are Decimal.
    values = [float(row['bookValue']) for row in OverviewService.get_landing_preview()['portfolios']]
    assert values == [18400.0, 14200.0, 9580.0]
    assert sum(values) == 42180.0
    shares = [value / sum(values) * 100 for value in values]
    assert round(sum(shares), 10) == 100.0
    displayed_shares = [round(value, 1) for value in shares]
    assert displayed_shares == [43.6, 33.7, 22.7]
    assert round(sum(displayed_shares), 1) == 100.0

    assert 'landing_preview.metrics.book_value|fmt_display_money' in LANDING_TEMPLATE
    assert 'var grandTotal = total(\'bookValue\');' in LANDING
    assert '(item.bookValue / grandTotal) * 100' in LANDING
    assert 'data: shares' in LANDING
    assert 'value.textContent = display.money(item.bookValue, false);' in LANDING


def test_landing_preview_reuses_overview_metric_and_visualization_roles():
    assert LANDING_TEMPLATE.count('fact supporting-item') == 4
    assert LANDING_TEMPLATE.count('supporting-item__label') == 4
    assert LANDING_TEMPLATE.count('supporting-item__value') == 4
    assert 'num--income' in LANDING_TEMPLATE
    assert 'num--pos' in LANDING_TEMPLATE

    for script in (LANDING, OVERVIEW):
        assert "cssVar('--card')" in script
        assert '--chart-' in script
        assert '--portfolio-chart-' not in script
        assert '--chart-6' not in script
        assert '--chart-7' not in script
        assert '--chart-other' not in script


def test_landing_preview_remains_synthetic_and_public_only():
    combined = LANDING_TEMPLATE + LANDING
    for private_hook in (
        'fetch(', 'XMLHttpRequest', '/api/', 'current_user.portfolio',
        'portfolio_summary', 'allocationData',
    ):
        assert private_hook not in combined
