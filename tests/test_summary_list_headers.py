"""Rendered list semantics and shared geometry; browser acceptance is separate."""
from datetime import datetime
from decimal import Decimal
from html import escape
from pathlib import Path
import re
import subprocess

import pytest

from portfolio_app import db
from portfolio_app.models.user import User
from portfolio_app.models.portfolio import Portfolio
from portfolio_app.models.symbol import Symbol
from portfolio_app.services.factory import Services
from tests._auth import authenticate_client
from tests._html import Document
from tests.test_book_value_layout import chromium_browser


@pytest.fixture
def summary_client(app):
    with app.app_context():
        user = User(username='summary-reader', email='summary@example.com', is_verified=True)
        db.session.add(user)
        db.session.commit()
        uid = user.id
        services = Services(user_id=uid)
        for name in ('Growth', 'Income'):
            portfolio = services.portfolio_service.create_portfolio(name, user_id=uid)
            services.portfolio_service.deposit_funds(portfolio.id, Decimal('1000'), date=datetime(2024, 1, 1))
            services.transaction_service.add_transaction(
                portfolio_id=portfolio.id, transaction_type='Buy', symbol='ABC',
                price=Decimal('10'), quantity=Decimal('1.25'), fees=Decimal('0'),
                date=datetime(2024, 1, 2),
            )
    client = app.test_client()
    authenticate_client(client, uid)
    return client


def test_asset_history_respects_filter_ownership_and_cash_flow(summary_client, app):
    with app.app_context():
        uid = User.query.filter_by(username='summary-reader').one().id
        services = Services(user_id=uid)
        pid = next(p.id for p in services.portfolio_repo.get_all() if p.name == 'Growth')
        services.transaction_service.add_transaction(
            portfolio_id=pid, transaction_type='Sell', symbol='ABC', price=Decimal('20'),
            quantity=Decimal('0.25'), fees=Decimal('0.50'), date=datetime(2024, 1, 3),
        )
        services.transaction_service.add_dividend(pid, 'ABC', Decimal('3'), datetime(2024, 1, 4))
        other = User(username='other-reader', email='other-reader@example.com', is_verified=True)
        db.session.add(other)
        db.session.commit()
        other_id = other.id

    page = Document(summary_client.get('/transactions/?portfolio=Growth').text).root
    banner, = page.by_class('asset-banner')
    assert [n.text for n in banner.by_class('metric__value')] == ['10.00', '+2.00', '+3.00']
    link, = page.by_class('asset-link')
    href = link.attrs['href']
    assert 'portfolio=Growth' in href
    detail = Document(summary_client.get(href).text).root
    banner, = detail.by_class('asset-banner')
    assert [n.text for n in banner.by_class('metric__value')] == ['1', '10.00', '12.50', '+5.00', '+40.00%']
    history, = detail.by_class('asset-history')
    assert 'Cash Flow' in history.text and '$' not in history.text + banner.text
    body, = history.find(lambda n: n.tag == 'tbody')
    rows = body.find(lambda n: n.tag == 'tr')
    assert [row.find(lambda n: n.attrs.get('data-label') == 'Cash Flow')[0].text.strip() for row in rows] == ['+3.00', '+4.50', '-12.50']
    assert [row.find(lambda n: n.attrs.get('data-label') == 'Total Amount')[0].text.strip() for row in rows] == ['3.00', '4.50', '12.50']
    assert not history.by_class('entry-count')
    assert len(history.find(lambda n: 'data-history-item' in n.attrs)) == 3
    assert not page.by_class('records-table')
    assert not page.find(lambda n: 'data-tx' in n.attrs or 'data-div' in n.attrs)
    assert summary_client.get(href.replace('Growth', 'Income')).status_code == 302
    other_client = app.test_client()
    authenticate_client(other_client, other_id)
    assert other_client.get(href).status_code == 302


def test_position_filters_use_exact_balances_in_each_portfolio(summary_client, app):
    with app.app_context():
        user = User.query.filter_by(username='summary-reader').one()
        svc = Services(user_id=user.id)
        pid = next(p.id for p in svc.portfolio_repo.get_all() if p.name == 'Growth')
        svc.transaction_service.add_symbol(pid, 'EMPTY')
        svc.transaction_service.add_dividend(pid, 'DIV', Decimal('3'), datetime(2024, 1, 4))

    def trade(kind, quantity, day):
        with app.app_context():
            svc.transaction_service.add_transaction(
                portfolio_id=pid, transaction_type=kind, symbol='ABC', price=Decimal('20'),
                quantity=Decimal(quantity), fees=Decimal('0'), date=datetime(2024, 1, day),
            )

    def positions(scope, expected_counts):
        page = Document(summary_client.get('/transactions/' + scope).text).root
        assert [' '.join(label.text.split()) for label in page.by_class('segmented__option')] == expected_counts
        return {
            (row.by_class('badge--secondary')[0].text, row.attrs['data-symbol']):
            (row.attrs['data-position'], row.by_class('position-badge')[0].text)
            for row in page.by_class('symbol-card')
        }

    trade('Sell', '1.2499999999', 5)
    growth = '?portfolio=Growth'
    assert positions(growth, ['All 3', 'Open 1', 'Closed 0']) == {
        ('Growth', 'ABC'): ('open', 'Open'),
        ('Growth', 'EMPTY'): ('none', 'No Position'),
        ('Growth', 'DIV'): ('none', 'No Position'),
    }
    trade('Sell', '0.0000000001', 6)
    combined = positions('', ['All 4', 'Open 1', 'Closed 1'])
    assert combined['Growth', 'ABC'] == ('closed', 'Closed')
    assert combined['Income', 'ABC'] == ('open', 'Open')
    trade('Buy', '0.5', 7)
    assert positions(growth, ['All 3', 'Open 1', 'Closed 0'])['Growth', 'ABC'] == ('open', 'Open')


def test_dotted_and_underscored_assets_open_their_own_records(summary_client, app):
    with app.app_context():
        user = User.query.filter_by(username='summary-reader').one()
        svc = Services(user_id=user.id)
        portfolio = svc.portfolio_repo.get_all()[0]
        for symbol in ('BRK.B', 'BRK_B'):
            svc.transaction_service.add_transaction(
                portfolio_id=portfolio.id, transaction_type='Buy', symbol=symbol,
                price=Decimal('1'), quantity=Decimal('1'), fees=Decimal('0'),
                date=datetime(2024, 1, 3),
            )
    response = summary_client.get('/transactions/')
    assert response.status_code == 200
    doc = Document(response.get_data(as_text=True)).root
    cards = doc.by_class('symbol-card')
    assert {'BRK.B', 'BRK_B'} <= {card.attrs['data-symbol'] for card in cards}
    for item in cards:
        link, = item.by_class('asset-link')
        detail = Document(summary_client.get(link.attrs['href']).text).root
        assert detail.by_class('page__title')[0].text.strip() == item.attrs['data-symbol']
        assert detail.by_class('asset-path')[0].text.strip().endswith(link.by_class('badge--secondary')[0].text)


def test_portfolio_cards_link_to_their_own_metrics_and_funding_history(summary_client):
    response = summary_client.get('/portfolios/')
    assert response.status_code == 200
    doc = Document(response.get_data(as_text=True)).root
    main, = doc.by_class('shell__main')
    assert 'sticky-page-toolbar' not in main.attrs['class'].split()
    deck, = main.by_class('portfolio-deck')
    assert deck.attrs['role'] == 'list'
    cards = deck.by_class('portfolio-card')
    assert len(cards) == 2
    for card in cards:
        assert card.attrs['role'] == 'listitem'
        toggle, = card.by_class('portfolio-card__toggle')
        assert toggle.tag == 'button' and toggle.attrs['aria-expanded'] == 'false'
        name, = toggle.by_class('portfolio-card__name')
        assert name.attrs['title'] == name.text
        assert toggle.by_class('portfolio-card__value')[0].text == '1,000.00'
        assert card.by_class('action-menu__trigger') and not toggle.by_class('action-menu__trigger')
        panel, = main.find(lambda n: n.attrs.get('id') == toggle.attrs['aria-controls'])
        assert 'hidden' in panel.attrs
        assert panel.find(lambda n: n.tag == 'h2')[0].text == name.text
        assert [n.text for n in panel.by_class('metric__label')] == ['Net Contributions', 'Cash', 'Cost Basis']
        assert [n.text.strip() for n in panel.by_class('metric__value')] == ['1,000.00', '987.50', '12.50']
        assert not panel.by_class('entry-count')
        assert len(panel.find(lambda n: 'data-history-item' in n.attrs)) == 1
        tools, = panel.by_class('portfolio-tools')
        for action in ('deposit', 'withdraw'):
            button, = tools.by_class(f'js-{action}-funds-btn')
            assert button.attrs['data-portfolio-id'] == toggle.attrs['data-disclosure']
        assert panel.find(lambda n: n.tag == 'table')
        assert all(n.attrs['scope'] == 'col' for n in panel.find(lambda n: n.tag == 'th'))


@pytest.mark.parametrize('url,kind,identity,labels,values', [
    ('/transactions/', 'assets', 'Asset', ['Quantity', 'Avg. Cost', 'Cost Basis', 'Dividends', 'Cumulative P&L', 'Return'],
     ['1.25', '10.00', '12.50', '0.00', '0.00', '0.00%']),
])
def test_one_header_with_labelled_values_and_unchanged_controls(summary_client, url, kind, identity, labels, values):
    response = summary_client.get(url)
    assert response.status_code == 200
    doc = Document(response.get_data(as_text=True)).root
    section, = doc.find(lambda n: n.attrs.get('data-summary-list') == kind)
    main, = doc.by_class('shell__main')
    assert 'sticky-page-toolbar' not in main.attrs['class'].split()
    toolbar, = main.by_class('page__header')
    assert toolbar.by_class('page__title') and toolbar.by_class('page__actions')
    header, = section.by_class('summary-list__columns')
    assert [n.text for n in header.by_class('summary-list__label')] == labels
    assert header.by_class('disclosure__identity')[0].text == identity
    assert header.by_class('disclosure__actions')[0].text == 'Actions'
    assert header.attrs['aria-hidden'] == 'true'
    assert 'surface-card' not in header.attrs['class'].split()
    assert 'surface-table' not in header.attrs['class'].split()
    assert 'Category' not in header.text
    body, = section.find(lambda n: 'data-summary-body' in n.attrs)
    assert not body.by_class('summary-list__sticky')
    list_node, = body.find(lambda n: n.attrs.get('role') == 'list')
    rows = list_node.find(lambda n: n.attrs.get('role') == 'listitem')
    assert len(rows) == 2
    for row in rows:
        classes = row.attrs['class'].split()
        assert 'surface-card' in classes
        assert 'surface-row' not in classes
        link, = row.by_class('asset-link')
        name, = link.by_class('badge--secondary')
        assert link.tag == 'a' and 'asset=' in link.attrs['href']
        assert name.attrs['title'] == name.text
        assert not row.by_class('disclosure__panel')
        assert not row.find(lambda n: 'data-disclosure' in n.attrs)
        assert [n.text.strip() for n in link.by_class('metric__label')] == labels
        assert all('visually-hidden' not in n.attrs['class'] for n in link.by_class('metric__label'))
        assert [' '.join(n.text.split()) for n in link.by_class('metric__value')] == values
        assert not link.by_class('action-menu__trigger')
        assert row.by_class('action-menu__trigger')
        detail = Document(summary_client.get(link.attrs['href']).text).root
        assert len(detail.find(lambda n: 'data-history-item' in n.attrs)) == 1
        assert detail.by_class('asset-banner')[0].by_class('metric__value')[2].text == '12.50'
        table, = detail.by_class('records-table')
        assert all(n.attrs.get('scope') == 'col' for n in table.find(lambda n: n.tag == 'th'))
    help_node, = doc.find(lambda n: n.attrs.get('id') == kind + '-scroll-help')
    assert 'Left and Right' in help_node.text
    for region in section.find(lambda n: 'data-summary-header' in n.attrs or 'data-summary-body' in n.attrs):
        assert region.attrs['role'] == 'region'
        assert region.attrs['aria-describedby'] == help_node.attrs['id']
        assert region.attrs['tabindex'] == '0'


def test_shared_geometry_sticky_ownership_and_fixed_menu_escape():
    css = Path('portfolio_app/static/css/app.css').read_text(encoding='utf-8')
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    def rule(selector):
        return re.search(r'(?:^|[{}])\s*' + re.escape(selector) + r'\s*\{([^}]+)', css)[1]
    shared = rule(':where(.ledger__row--head, .summary-list__sticky, .history-heading, .records-table thead)')
    assert 'position: sticky' in shared
    assert 'top: var(--shell-nav-height)' in shared
    assert 'z-index: var(--z-sticky)' in shared
    assert 'background-color: var(--background)' in shared
    sticky = rule('.summary-list__sticky')
    assert 'background-color: var(--card)' in sticky
    assert 'border-radius: var(--radius-xl)' in sticky
    assert 'border-radius: inherit' in rule('.summary-list__header-scroll')
    assert 'text-transform: uppercase' in rule('.summary-list__columns')
    assert 'font-weight: var(--weight-emphasis)' in rule('.summary-list__columns')
    assert 'color: var(--muted-foreground)' in rule('.summary-list__columns')
    shared_type = rule('.ledger__row--head,\n  .summary-list__columns')
    assert 'font-size: var(--text-xs)' in shared_type
    assert 'font-size:' not in rule('.summary-list__columns')
    assert 'gap: var(--space-3)' in rule('.summary-list__items')
    assert 'padding-inline: 1px' in rule('.summary-list__track')
    assert 'border' not in rule('.summary-list__columns')
    assert 'min-height: var(--row-h)' in rule('.summary-list__columns')
    assert 'padding: var(--control-pad-x) var(--space-3)' in rule('.disclosure__head')
    assert 'background-color: var(--muted-half)' in rule('.disclosure__head')
    assert 'text-align: left' in rule('.metric')
    for selector in ('.summary-list__sticky', '.summary-list__columns', '.disclosure__head'):
        declarations = rule(selector)
        assert not re.search(r'(?:^|[;\n])\s*(?:border|box-shadow|outline)\s*:', declarations)
    assert 'background-color: transparent' in rule('.summary-list__columns')
    assert css.index(rule('.summary-list__columns')) > css.index(rule('.disclosure__head'))
    assert '.disclosure__head:hover' in css
    assert 'grid-template-columns: var(--summary-columns)' in rule('.disclosure__metrics')
    assert '--summary-actions-width: 4rem' in rule('.disclosure')
    assert 'width: var(--summary-actions-width)' in rule('.disclosure__actions')
    assert '.disclosure__panel .record-actions' not in css
    assert 'min-width: var(--summary-min-width)' in rule('.summary-list__track')
    assert 'padding:' not in rule('.summary-list__track')
    assert '.summary-list__chevron-space' not in css
    assert 'scrollbar-width: none' in rule('.summary-list__body-scroll')
    assert 'scrollbar-width: none' not in rule('.summary-list__header-scroll,\n  .summary-list__body-scroll')
    for selector in ('.summary-list__track', '.summary-list__items', '.summary-list__header-scroll,\n  .summary-list__body-scroll', '.disclosure__item'):
        declarations = rule(selector)
        # These would trap fixed Popper menus or add a nested vertical viewport.
        assert not re.search(r'(?:^|[;\n])\s*(?:transform|filter|backdrop-filter|contain|will-change|height|max-height|z-index)\s*:', declarations)
    assert 'animation-name: op-fade-in' in rule('.disclosure.enter')
    assert 'position:' not in rule('.page__header')
    assert 'padding: var(--page-pad-y)' in rule('.page')
    assert 'var(--shell-nav-height) + var(--summary-header-height, 4rem)' in rule(
        '.summary-list__items :is(button, a, [tabindex])'
    )
    main = Path('portfolio_app/static/js/main.js').read_text(encoding='utf-8')
    assert "strategy: 'fixed'" in main and "boundary: 'viewport'" in main
    assert '--metric-columns: 2' not in css and '--metric-columns: 3' not in css


def test_page_actions_scroll_away_and_list_headings_stay_below_navigation(summary_client, chromium_browser, tmp_path):
    static = Path('portfolio_app/static')
    css = '\n'.join((static / 'css' / name).read_text(encoding='utf-8')
                    for name in ('tokens.css', 'base.css', 'components.css', 'app.css'))
    lists = (static / 'js/summary_lists.js').read_text(encoding='utf-8')
    checks = """
        const card = document.querySelector('.portfolio-card__toggle');
        if (card) card.click();
        const ledger = document.querySelector('.ledger');
        const panel = ledger || document.querySelector(card ? '.portfolio-detail:not([hidden])' : '[data-summary-list="assets"]');
        if (ledger) {
            for (let i = 0; i < 32; i++) ledger.append(ledger.lastElementChild.cloneNode(true));
        } else {
            panel.style.minHeight = '2500px';
        }
        window.scrollTo({top: panel.getBoundingClientRect().top + 400, behavior: 'instant'});
        const nav = document.querySelector(innerWidth <= 992 ? '.mobile-header' : '.sidenav');
        const bar = nav.getBoundingClientRect();
        const glass = CSS.supports('backdrop-filter', 'blur(1px)') &&
            CSS.supports('background', 'color-mix(in oklch, white, transparent)') &&
            !matchMedia('(prefers-reduced-transparency: reduce), (prefers-contrast: more), (forced-colors: active)').matches;
        const blurred = element => getComputedStyle(element).getPropertyValue('backdrop-filter').includes('blur(');
        const surfaceOK = blurred(nav) === glass &&
            (innerWidth > 992 || !blurred(document.querySelector('.sidenav')));
        const title = document.querySelector('.page__header').getBoundingClientRect();
        const actions = document.querySelector('.page__actions').getBoundingClientRect();
        const heading = panel.querySelector('.ledger__row--head, .history-heading, .summary-list__sticky').getBoundingClientRect();
        const stacked = ledger ? matchMedia('(max-width: 68rem)').matches : !card && matchMedia('(width < 64rem)').matches;
        const headingOK = stacked ? heading.height === 0 :
            heading.height > 0 && Math.abs(heading.top - bar.bottom) <= 1 && heading.bottom < innerHeight;
        const start = scrollY;
        nav.querySelector('a, button').focus();
        const ok = surfaceOK && scrollY === start && start > 300 && bar.top === 0 && bar.height > 0 &&
            title.bottom <= 0 && actions.bottom <= 0 && headingOK;
        const result = ok ? 'passed' : [panel.className, innerWidth, bar.bottom, heading.top,
            heading.height, title.bottom, actions.bottom, start, scrollY, surfaceOK].join(' ');
        parent.document.body.insertAdjacentHTML('beforeend', '<b>' + result + '</b>');
    """
    frames = []
    for path, widths in (
        ('/', (390, 1088, 1089, 1440)),
        ('/portfolios/', (390, 992, 993, 1024, 1440)),
        ('/transactions/', (390, 992, 993, 1024, 1440)),
    ):
        html = summary_client.get(path).get_data(as_text=True)
        shell = html.split('<body>', 1)[1].split('</main>', 1)[0]
        doc = (f'<!doctype html><style>{css}</style><body>{shell}</main></div></div>'
               f'<script>{lists}\n{checks}</script></body>')
        for width in widths:
            frames.append(f'<iframe width="{width}" height="600" srcdoc="{escape(doc, quote=True)}"></iframe>')
    _check_scroll_frames(frames, chromium_browser, tmp_path)


def test_history_columns_follow_toolbar_and_keep_native_alignment(summary_client, chromium_browser, tmp_path):
    static = Path('portfolio_app/static')
    css = '\n'.join((static / 'css' / name).read_text(encoding='utf-8')
                    for name in ('tokens.css', 'base.css', 'components.css', 'app.css'))
    lists = (static / 'js/summary_lists.js').read_text(encoding='utf-8')
    holdings = Document(summary_client.get('/transactions/?portfolio=Growth').text).root
    detail = holdings.by_class('asset-link')[0].attrs['href']
    checks = """
        const frame = table.parentElement;
        const head = table.tHead;
        const toolbar = document.querySelector('.history-heading');
        const stacked = matchMedia(document.querySelector('.asset-history') ?
            '(width < 64rem)' : '(max-width: 42rem)').matches;
        const wide = document.body.hasAttribute('data-wide');
        const checks = [];
        function move(y) {
            window.scrollTo({top: y, behavior: 'instant'});
            window.dispatchEvent(new Event('scroll'));
        }
        move(frame.getBoundingClientRect().top + 300);
        const bar = toolbar.getBoundingClientRect();
        checks.push(Math.abs(bar.top - (innerWidth <= 992 ? 53 : 60)) <= 1);
        const all = [...document.querySelectorAll('[data-history-all]')].filter(el => el.offsetWidth);
        checks.push(all.length === 1 && (stacked ? toolbar : head).contains(all[0]));
        if (stacked) {
            checks.push(head.offsetHeight <= 1);
        } else {
            if (wide) {
                frame.scrollLeft = 145;
                checks.push(frame.scrollLeft === 145);
            }
            const header = head.getBoundingClientRect();
            checks.push(Math.abs(header.top - bar.bottom) <= 1);
            const cells = table.tBodies[0].rows[8].cells;
            checks.push([...head.rows[0].cells].every((th, i) =>
                Math.abs(th.getBoundingClientRect().left - cells[i].getBoundingClientRect().left) <= 1));
            checks.push(head.contains(document.elementFromPoint(innerWidth / 2, header.top + header.height / 2)));
            move(scrollY + frame.getBoundingClientRect().bottom + 80);
            checks.push(head.getBoundingClientRect().bottom <= 0 && toolbar.getBoundingClientRect().bottom <= 0);
        }
        checks.push(document.documentElement.scrollWidth <= innerWidth && frame.scrollHeight === frame.clientHeight);
        const result = checks.every(Boolean) ? 'passed' : [document.body.className, innerWidth, wide, checks].join(' ');
        parent.document.body.insertAdjacentHTML('beforeend', '<b>' + result + '</b>');
    """
    frames = []
    for path, layout, section, cutoff in (
        ('/portfolios/', 'portfolios-page', 'portfolio-detail', 673),
        (detail, 'transactions-page', 'asset-history', 1024),
    ):
        html = summary_client.get(path).get_data(as_text=True)
        panel = re.search(r'<div class="history-heading".*?</table>\s*</div>', html, re.S).group()
        for width, wide in ((390, False), (cutoff - 1, False), (cutoff, True), (1440, False)):
            doc = f"""<!doctype html><html data-theme="{'dark' if wide else 'light'}">
                <style>{css}
                body[data-wide] table {{ min-width: 1900px; }}
                </style><body class="{layout}" {'data-wide' if wide else ''}>
                <div class="shell"><section class="{section}" data-history>{panel}</section></div>
                <div style="height: 900px"></div>
                <script>
                    const table = document.querySelector('table');
                    const rows = table.tBodies[0];
                    for (let i = 0; i < 30; i++) rows.append(rows.rows[0].cloneNode(true));
                    {lists}
                    {checks}
                </script></body></html>"""
            frames.append(f'<iframe width="{width}" height="600" srcdoc="{escape(doc, quote=True)}"></iframe>')
    _check_scroll_frames(frames, chromium_browser, tmp_path)


def _check_scroll_frames(frames, chromium_browser, tmp_path):
    page = tmp_path / 'navigation.html'
    page.write_text('<!doctype html><body>' + ''.join(frames), encoding='utf-8')
    result = subprocess.run([
        chromium_browser, '--headless', '--disable-gpu', '--no-first-run',
        '--no-default-browser-check', '--disable-background-networking',
        f'--user-data-dir={tmp_path / "profile"}', '--dump-dom', page.as_uri(),
    ], capture_output=True, text=True, encoding='utf-8', timeout=45)
    assert result.returncode == 0, result.stderr
    results = re.findall(r'<b>(.*?)</b>', result.stdout)
    assert len(results) == len(frames)
    assert [result for result in results if result != 'passed'] == []


def test_dark_summary_headers_blend_with_page_in_both_theme_modes():
    css = Path('portfolio_app/static/css/app.css').read_text(encoding='utf-8')
    explicit = re.search(
        r':root\[data-theme="dark"\] \.summary-list__sticky\s*\{([^}]+)', css,
    )
    automatic = re.search(
        r'@media \(prefers-color-scheme: dark\)\s*\{\s*'
        r':root:not\(\[data-theme="light"\]\) \.summary-list__sticky\s*\{([^}]+)', css,
    )
    assert explicit and automatic
    for match in (explicit, automatic):
        assert match[1].strip() == 'background-color: var(--background);'


def test_all_groups_and_records_are_rendered_without_pagination(summary_client, app):
    with app.app_context():
        user = User.query.filter_by(username='summary-reader').one()
        svc = Services(user_id=user.id)
        portfolio = svc.portfolio_repo.get_all()[0]
        for day in range(3, 15):
            svc.portfolio_service.deposit_funds(
                portfolio.id, Decimal('1.23'), date=datetime(2024, 1, day),
            )
            svc.transaction_service.add_transaction(
                portfolio_id=portfolio.id, transaction_type='Buy', symbol='ABC',
                price=Decimal('0.12345678'), quantity=Decimal('0.00123456'),
                fees=Decimal('0'), date=datetime(2024, 1, day),
            )
        # Two existing groups plus 101 additional groups exceed the old cap.
        extra = [Portfolio(name='Long portfolio name %03d' % i, user_id=user.id)
                 for i in range(101)]
        db.session.add_all(extra)
        db.session.flush()
        db.session.add_all([Symbol(portfolio_id=item.id, symbol='ASSET%03d' % i)
                            for i, item in enumerate(extra)])
        db.session.commit()

    for url, group_class in (('/portfolios/', 'portfolio-card'),
                             ('/transactions/', 'symbol-card')):
        response = summary_client.get(url)
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        doc = Document(html).root
        groups = doc.by_class(group_class)
        assert len(groups) == 103
        assert all('hidden' not in group.attrs for group in groups)
        assert 'pagination-bar' not in html and 'PAGE_SIZE' not in html
        if group_class == 'symbol-card':
            assert len(doc.by_class('asset-link')) == 103
            assert not doc.by_class('records-table')
            active = [group for group in groups if group.attrs['data-symbol'] == 'ABC']
            groups = [Document(summary_client.get(group.by_class('asset-link')[0].attrs['href']).text).root
                      for group in active]
        counts = []
        for group in groups:
            if group_class == 'portfolio-card':
                button, = group.find(lambda n: 'data-disclosure' in n.attrs)
                panel, = doc.find(lambda n: n.attrs.get('id') == button.attrs['aria-controls'])
                assert 'hidden' in panel.attrs
            else:
                panel, = group.by_class('asset-history')
            for body in panel.find(lambda n: n.tag == 'tbody'):
                rows = body.find(lambda n: n.tag == 'tr')
                assert all('hidden' not in row.attrs for row in rows)
                counts.append(len(rows))
        assert max(counts) == 13


@pytest.mark.parametrize('url', ['/transactions/', '/portfolios/'])
def test_empty_history_retains_inline_feedback(app, url):
    with app.app_context():
        user = User(username='empty-summary', email='empty-summary@example.com', is_verified=True)
        db.session.add(user)
        db.session.commit()
        uid = user.id
        services = Services(user_id=uid)
        portfolio = services.portfolio_service.create_portfolio('Unfunded', user_id=uid)
        services.transaction_service.add_symbol(portfolio.id, 'EMPTY')
    client = app.test_client()
    authenticate_client(client, uid)
    response = client.get(url)
    assert response.status_code == 200
    doc = Document(response.get_data(as_text=True)).root
    row, = doc.by_class('disclosure__item')
    assert 'surface-card' in row.attrs['class']
    if url == '/transactions/':
        link, = row.by_class('asset-link')
        panel, = Document(client.get(link.attrs['href']).text).root.by_class('asset-history')
    else:
        button, = row.find(lambda n: 'data-disclosure' in n.attrs)
        panel, = doc.find(lambda n: n.attrs.get('id') == button.attrs['aria-controls'])
        assert 'hidden' in panel.attrs
    assert not panel.by_class('entry-count')
    assert not panel.find(lambda n: 'data-history-all' in n.attrs)
    toolbar, = panel.by_class('history-actions')
    edit, remove = toolbar.find(lambda n: n.tag == 'button')
    assert all('disabled' in btn.attrs for btn in (edit, remove))
    empty, = panel.by_class('inline-empty')
    assert not panel.find(lambda n: n.tag == 'table')
    if url == '/transactions/':
        button, = empty.find(lambda n: n.tag == 'button')
        assert 'js-add-transaction-btn' in button.attrs['class']
        assert 'Add Entry' in button.text
    else:
        assert 'No entries yet' in empty.text
