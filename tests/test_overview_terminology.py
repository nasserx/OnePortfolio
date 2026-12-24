from datetime import datetime
from decimal import Decimal, Inexact, Rounded, localcontext
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import quote_plus

from portfolio_app import db
from portfolio_app.calculators import PortfolioCalculator
from portfolio_app.calculators.allocation_charts import ALLOCATION_TOP_N, build_allocation_chart_data
from portfolio_app.models.user import User
from tests._auth import authenticate_client
from portfolio_app.services.factory import Services


COMPONENTS_CSS = Path('portfolio_app/static/css/components.css')
APP_CSS = Path('portfolio_app/static/css/app.css')
OVERVIEW_TEMPLATE = Path('portfolio_app/templates/index.html')
UI_MACROS = Path('portfolio_app/templates/macros/ui.html')


class _VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self._skip_depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style'}:
            self._skip_depth += 1

    def handle_endtag(self, tag):
        if tag in {'script', 'style'} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        if not self._skip_depth:
            text = data.strip()
            if text:
                self.parts.append(text)


def _dec(value):
    return Decimal(str(value))


def _css_rule(css, selector):
    match = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert match, f'missing rule: {selector}'
    return match.group(1)


def _seed_user(username='overview_user'):
    user = User(username=username, email=f'{username}@example.com', is_verified=True)
    user.password_hash = 'legacy-test-hash'
    db.session.add(user)
    db.session.commit()
    return user.id


def _login(client, user_id):
    authenticate_client(client, user_id)


def _visible_text(html):
    parser = _VisibleTextParser()
    parser.feed(html)
    return '\n'.join(parser.parts)


def _portfolio_rows_text(html):
    start = html.index('role="table" aria-label="Portfolio summary"')
    end = html.index('</section>', start)
    return _visible_text(html[start:end])


def _chart_data(html):
    match = re.search(
        r'<script type="application/json" id="allocationData">(.*?)</script>',
        html, re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1))


def _seed_overview_activity(uid):
    svc = Services(user_id=uid)
    portfolio = svc.portfolio_service.create_portfolio('النمو Growth', user_id=uid)
    svc.portfolio_service.deposit_funds(
        portfolio.id, _dec('10000'), date=datetime(2024, 1, 1),
    )
    svc.portfolio_service.withdraw_funds(
        portfolio.id, _dec('1500'), date=datetime(2024, 1, 2),
    )
    svc.transaction_service.add_transaction(
        portfolio_id=portfolio.id,
        transaction_type='Buy',
        symbol='AAPL',
        price=_dec('100'),
        quantity=_dec('20'),
        fees=_dec('0'),
        date=datetime(2024, 1, 3),
    )
    svc.transaction_service.add_transaction(
        portfolio_id=portfolio.id,
        transaction_type='Sell',
        symbol='AAPL',
        price=_dec('120'),
        quantity=_dec('5'),
        fees=_dec('0'),
        date=datetime(2024, 1, 4),
    )
    svc.transaction_service.add_dividend(
        portfolio_id=portfolio.id,
        symbol='AAPL',
        amount=_dec('75'),
        date=datetime(2024, 1, 5),
        notes='دخل',
    )
    return portfolio


def test_overview_uses_current_health_metrics_and_terminology(app):
    with app.app_context():
        uid = _seed_user()
        portfolio = _seed_overview_activity(uid)

        summary, _ = PortfolioCalculator.get_portfolio_summary(user_id=uid)
        item = summary[0]
        totals = PortfolioCalculator.get_portfolio_dashboard_totals(user_id=uid)

        assert item['net_contributions'] == _dec('8500.00')
        assert item['cash_balance'] == _dec('7175.0000000000')
        assert item['position_cost_basis'] == _dec('1500.0000000000')
        assert item['book_value'] == _dec('8675.0000000000')
        assert item['dividend_income'] == _dec('75.0000000000')
        assert item['realized_trading_pnl'] == _dec('100.0000000000')
        assert item['total_realized_earnings'] == _dec('175.0000000000')
        assert item['trading_return_display'] == '+20.00%'

        assert totals['net_contributions'] == _dec('8500.00')
        assert totals['cash_balance'] == _dec('7175.0000000000')
        assert totals['position_cost_basis'] == _dec('1500.0000000000')
        assert totals['book_value'] == _dec('8675.0000000000')
        assert totals['dividend_income'] == _dec('75.0000000000')
        assert totals['realized_trading_pnl'] == _dec('100.0000000000')
        assert totals['total_realized_earnings'] == _dec('175.0000000000')
        assert totals['trading_return_display'] == '+20.00%'
        assert 'total_realized_pnl' not in totals
        assert 'realized_roi_display' not in totals

    client = app.test_client()
    _login(client, uid)
    response = client.get('/')

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    text = _visible_text(html)
    row_text = _portfolio_rows_text(html)
    chart_data = _chart_data(html)

    for label in (
        'Net Contributions',
        'Cash',
        'Book Value',
        'Dividends',
        'Cumulative P&L',
    ):
        assert label in text

    for label in (
        'PORTFOLIO',
        'BOOK VALUE',
        'CUMULATIVE P&L',
        'RETURN',
        'DIVIDENDS',
        'Assets',
    ):
        assert label in row_text

    column_positions = [
        row_text.index(label)
        for label in ('PORTFOLIO', 'NET CONTRIBUTIONS', 'CASH', 'DIVIDENDS',
                      'CUMULATIVE P&L', 'RETURN', 'BOOK VALUE', 'Assets')
    ]
    assert column_positions == sorted(column_positions)
    assert 'class="marker"' in html
    assert '>ا</span>' in html

    # One canvas, with a segmented control swapping the basis in place.
    assert 'By Book Value' in text
    assert 'By Net Contributions' in text
    assert html.count('<canvas') == 1
    assert '<canvas id="allocationChart"' in html
    assert 'data-alloc-view="book_value_chart"' in html
    assert 'data-alloc-view="net_contributions_chart"' in html
    assert 'id="split-book-tab" role="tab"' in html
    assert 'id="split-contributions-tab" role="tab"' in html
    assert html.count('aria-controls="allocation-panel"') == 2
    assert 'id="allocation-panel" role="tabpanel"' in html
    assert 'aria-describedby="allocationLegend allocationChartStatus"' in html
    assert 'id="allocationChartStatus" aria-live="polite"' in html
    assert '<h2 class="hero-figure__label" id="overview-headline">' in html
    assert 'Positive return:' in html
    assert 'href="/charts"' not in html
    assert '>Charts<' not in html
    assert set(chart_data) == {'book_value_chart', 'net_contributions_chart'}
    assert chart_data['book_value_chart']['categories'] == ['النمو Growth']
    assert chart_data['net_contributions_chart']['categories'] == ['النمو Growth']
    assert chart_data['book_value_chart']['values'] == [8675.0]
    assert chart_data['net_contributions_chart']['values'] == [8500.0]
    assert chart_data['book_value_chart']['total'] == 8675.0
    assert chart_data['net_contributions_chart']['total'] == 8500.0

    assert '8,500.00' in row_text
    assert '7,175.00' in row_text
    assert 'Positions' not in row_text
    assert 'View Assets' in text

    for old_label in (
        'TOTAL CONTRIBUTED',
        'Total Contributed',
        'TOTAL DIVIDENDS',
        'Total Dividends',
        'COST BASIS',
        'Cost Basis',
        'View Transactions',
        'ALLOCATION',
        'Allocation',
        'MARKET VALUE',
        'Market Value',
        'UNREALIZED P&L',
        'Unrealized P&L',
    ):
        assert old_label not in text

    assert 'النمو Growth' in text
    assert '8,500.00' in text
    assert '7,175.00' in text
    assert '8,675.00' in row_text
    assert '+75.00' in row_text
    assert '+175.00' in row_text
    assert '+1.75%' in row_text
    assert f'href="/transactions/?portfolio={quote_plus(portfolio.name)}"' in html
    assert f'aria-label="View assets in {portfolio.name}"' in html


def test_overview_chart_controls_keep_native_keyboard_semantics():
    source = Path('portfolio_app/static/js/overview_charts.js').read_text(encoding='utf-8')

    assert "toggle.type = 'button'" in source
    assert "toggle.className = 'allocation-legend__row allocation-legend__toggle'" in source
    assert "event.key === 'ArrowRight'" in source
    assert "event.key === 'ArrowLeft'" in source
    assert "event.key === 'Home'" in source
    assert "event.key === 'End'" in source
    assert "setAttribute('tabindex', selected ? '0' : '-1')" in source
    assert 'if (this.legendWired) return;' in source
    assert 'if (this.canvasWrap) this.canvasWrap.hidden = true;' in source


def test_overview_empty_portfolios_render_empty_chart_context(app):
    with app.app_context():
        uid = _seed_user('overview_empty')

    client = app.test_client()
    _login(client, uid)
    response = client.get('/')

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    text = _visible_text(html)
    chart_data = _chart_data(html)

    assert 'No Portfolios Yet' in text
    # Both bases share one canvas, so there is a single empty message and the
    # server still ships both (empty) datasets for the switcher.
    assert 'No portfolio data available.' in text
    assert html.count('<canvas') == 1
    assert chart_data['book_value_chart']['categories'] == []
    assert chart_data['book_value_chart']['allocations'] == []
    assert chart_data['book_value_chart']['values'] == []
    assert chart_data['book_value_chart']['total'] == 0.0
    assert chart_data['net_contributions_chart']['categories'] == []
    assert chart_data['net_contributions_chart']['allocations'] == []
    assert chart_data['net_contributions_chart']['values'] == []
    assert chart_data['net_contributions_chart']['total'] == 0.0
    assert 'sample' not in text.lower()
    assert 'demo' not in text.lower()


def test_overview_portfolio_allocation_groups_the_tail_as_other_portfolios(app):
    with app.app_context():
        uid = _seed_user('overview_many_portfolios')
        svc = Services(user_id=uid)
        for idx in range(8):
            portfolio = svc.portfolio_service.create_portfolio(
                f'Allocated {idx + 1}', user_id=uid,
            )
            svc.portfolio_service.deposit_funds(
                portfolio.id, _dec(str(1000 + idx)), date=datetime(2024, 1, 1),
            )

    client = app.test_client()
    _login(client, uid)
    response = client.get('/')

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    chart_data = _chart_data(html)

    for dataset in chart_data.values():
        assert dataset['grouped'] is True
        assert dataset['categories'] == ['Allocated 8', 'Allocated 7', 'Allocated 6', 'Others']
        assert dataset['values'] == [1007, 1006, 1005, 5010]
        assert dataset['total'] == 8028
        assert dataset['formatted_values'] == ['1,007.00', '1,006.00', '1,005.00', '5,010.00']
        assert dataset['formatted_total'] == '8,028.00'
        assert round(sum(dataset['allocations']), 4) == 100.0
    assert 'data-portfolio-count="8"' in html
    assert html.count('data-portfolio-name=') == 8


def test_chart_labels_use_decimals_even_when_canvas_numbers_coincide():
    rows = [
        dict(name='A', book_value=Decimal('1005000'), net_contributions=Decimal('1005000000')),
        dict(name='B', book_value=Decimal('1004999.999999999999'), net_contributions=Decimal('1e12')),
    ]
    split = build_allocation_chart_data(rows)
    book = split['book_value_chart']
    assert book['values'] == [1005000, 1005000]
    assert book['formatted_values'] == ['1.01M', '1.00M']
    assert book['formatted_total'] == '2.01M'
    net = split['net_contributions_chart']
    assert net['categories'] == ['B', 'A']
    assert net['formatted_values'] == ['1.00T', '1.01B']
    assert net['formatted_total'] == '1.00T'


def test_chart_rounds_only_final_shares_and_aggregates():
    rows = [
        dict(name=str(i), book_value=Decimal(value), net_contributions=Decimal(net))
        for i, (value, net) in enumerate([
            ('3', '1791'), ('2', '209'), ('1', '0'), ('0.004', '0'), ('0.004', '0'),
        ])
    ]
    with localcontext() as context:
        context.traps[Inexact] = context.traps[Rounded] = True
        split = build_allocation_chart_data(rows)
    book = split['book_value_chart']
    assert book['categories'][-1] == 'Others'
    assert book['formatted_values'][-1] == '0.01'
    assert book['formatted_total'] == '6.01'
    assert split['net_contributions_chart']['formatted_allocations'] == ['89.6%', '10.5%']


def test_allocation_distinguishes_positive_contributions_from_account_net(app):
    with app.app_context():
        uid = _seed_user('split_totals')
        svc = Services(user_id=uid)
        funding = svc.portfolio_service
        day = datetime(2024, 1, 1)
        first = funding.create_portfolio('First').id
        second = funding.create_portfolio('Second').id
        funding.deposit_funds(first, Decimal('100'), date=day)
        svc.transaction_service.add_dividend(second, 'ABC', Decimal('20'), date=day)
        rows, _ = svc.overview_service.get_portfolio_summary()
        assert not build_allocation_chart_data(rows)['net_contributions_chart']['excludes_negative']
        funding.withdraw_funds(second, Decimal('10'), date=day)
        assert svc.overview_service.get_financial_snapshot().totals['net_contributions'] == Decimal('90')

    client = app.test_client()
    _login(client, uid)
    net = _chart_data(client.get('/').text)['net_contributions_chart']
    assert net['excludes_negative'] is True
    assert net['formatted_total'] == '100.00'
    assert net['categories'] == ['First']
    scoped = _chart_data(client.get(f'/?portfolio_id={first}').text)
    assert not scoped['net_contributions_chart']['excludes_negative']


def test_fourth_positive_portfolio_is_others_ranked_per_basis():
    rows = [
        {'name': name, 'book_value': Decimal(book), 'net_contributions': Decimal(net)}
        for name, book, net in [
            ('Stocks', '10100', '10000'), ('Crypto', '4700', '0'),
            ('Tech', '3300', '4700'), ('Growth', '1250.25', '1200.05'),
            ('Bonds', '0', '3300'), ('Zero', '0', '-5'),
        ]
    ]
    split = build_allocation_chart_data(rows)
    book = split['book_value_chart']
    net = split['net_contributions_chart']
    assert book['categories'] == ['Stocks', 'Crypto', 'Tech', 'Others']
    assert book['values'] == [10100, 4700, 3300, 1250.25]
    assert net['categories'] == ['Stocks', 'Tech', 'Bonds', 'Others']
    assert net['values'] == [10000, 4700, 3300, 1200.05]
    assert book['grouped'] and net['grouped']


def test_overview_allocation_leaves_small_portfolio_counts_ungrouped(app):
    """At or below the cap every portfolio keeps its own wedge."""
    with app.app_context():
        uid = _seed_user('overview_few_portfolios')
        svc = Services(user_id=uid)
        for idx in range(ALLOCATION_TOP_N):
            portfolio = svc.portfolio_service.create_portfolio(
                f'Small {idx + 1}', user_id=uid,
            )
            svc.portfolio_service.deposit_funds(
                portfolio.id, _dec(str(1000 + idx)), date=datetime(2024, 1, 1),
            )

    client = app.test_client()
    _login(client, uid)
    chart_data = _chart_data(client.get('/').get_data(as_text=True))

    for key in ('book_value_chart', 'net_contributions_chart'):
        categories = chart_data[key]['categories']
        assert len(categories) == ALLOCATION_TOP_N
        assert categories == ['Small 3', 'Small 2', 'Small 1']
        assert chart_data[key]['grouped'] is False


def test_overview_keeps_related_routes_available(app):
    with app.app_context():
        uid = _seed_user('overview_routes')

    client = app.test_client()
    _login(client, uid)

    assert client.get('/').status_code == 200
    assert client.get('/charts').status_code == 404
    assert client.get('/portfolios/').status_code == 200
    assert client.get('/transactions/').status_code == 200


def test_overview_supporting_metrics_use_one_shared_item_grid_contract():
    template = OVERVIEW_TEMPLATE.read_text(encoding='utf-8')
    macros = UI_MACROS.read_text(encoding='utf-8')
    components = COMPONENTS_CSS.read_text(encoding='utf-8')
    app_css = APP_CSS.read_text(encoding='utf-8')

    labels = re.findall(r"call fact\('([^']+)'", template)
    assert labels == [
        'Net Contributions',
        'Cash',
        'Dividends',
    ]
    assert "money(totals.net_contributions)" in template
    assert "money(totals.cash_balance)" in template
    assert "money(totals.dividend_income, tone='income', signed=true)" in template
    assert "money(totals.total_realized_earnings, tone='sign', signed=true)" in template

    assert 'class="fact"' in macros
    assert 'class="fact supporting-item"' not in macros
    assert 'class="fact__label supporting-item__label"' in macros
    assert 'class="fact__value supporting-item__value"' in macros

    tile = _css_rule(components, '.supporting-item')
    assert 'background-color: transparent' in tile
    assert 'border: 1px solid var(--border)' in tile
    assert tile.count('border:') == 1
    assert 'border-radius: var(--radius-lg)' in tile
    assert 'padding: var(--control-pad-x) var(--space-3)' in tile
    assert 'box-shadow: none' in tile
    assert 'var(--muted)' not in tile
    assert 'var(--muted-half)' not in tile
    assert 'var(--secondary)' not in tile
    assert not re.search(
        r'financial-|(?:portfolio-)?chart-|#[0-9a-f]{3,8}\b|(?:oklch|rgba?)\(',
        tile,
        re.I,
    )
    assert ':hover' not in re.search(
        r'/\* Compact, non-interactive.*?(?=/\*|/\* ={5,})',
        components,
        re.S,
    ).group(0)

    label = _css_rule(components, '.supporting-item__label')
    value = _css_rule(components, '.supporting-item__value')
    assert 'color: var(--muted-foreground)' in label
    assert 'color: var(--foreground)' in value
    assert 'font-variant-numeric: tabular-nums' in value
    assert 'white-space: nowrap' in value
    assert 'financial-' not in label + value

    grid = _css_rule(app_css, '.hero-figure__facts')
    assert 'display: grid' in grid
    assert 'border-top: 1px solid var(--border)' in grid
    assert 'hero-figure__divider' not in template
    fact = _css_rule(app_css, '.hero-figure__facts .fact')
    assert 'justify-content: space-between' in fact
    assert 'align-items: baseline' in fact
