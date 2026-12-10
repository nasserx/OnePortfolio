"""Rendered list semantics and shared geometry; browser acceptance is separate."""
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import re

import pytest

from portfolio_app import db
from portfolio_app.models.user import User
from portfolio_app.models.portfolio import Portfolio
from portfolio_app.models.symbol import Symbol
from portfolio_app.services.factory import Services
from tests._auth import authenticate_client
from tests._html import Document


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
        toggle, = item.by_class('disclosure__toggle')
        target, = doc.find(lambda n: n.attrs.get('id') == toggle.attrs['aria-controls'])
        panel, = item.by_class('disclosure__panel')
        assert target is panel


@pytest.mark.parametrize('url,kind,identity,labels,values', [
    ('/transactions/', 'assets', 'Asset', ['Entries', 'Purchase Cost', 'Quantity', 'Avg. Cost', 'Cumulative P&L', 'Return', 'Dividends'],
     ['1', '12.50', '1.25', '10.00', '0.00', '0.00%', '0.00']),
    ('/portfolios/', 'portfolios', 'Portfolio', ['Entries', 'Net Contributions', 'Cash', 'Cost Basis'],
     ['1', '1,000.00', '987.50', '12.50']),
])
def test_one_header_with_labelled_values_and_unchanged_controls(summary_client, url, kind, identity, labels, values):
    response = summary_client.get(url)
    assert response.status_code == 200
    doc = Document(response.get_data(as_text=True)).root
    section, = doc.find(lambda n: n.attrs.get('data-summary-list') == kind)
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
        assert 'surface-card' not in classes
        assert 'surface-row' not in classes
        toggle, = row.by_class('disclosure__toggle')
        name, = toggle.by_class('badge--secondary')
        assert name.attrs['title'] == name.text
        assert toggle.tag == 'button' and toggle.attrs['aria-expanded'] == 'false'
        panel, = row.by_class('disclosure__panel')
        assert toggle.attrs['aria-controls'] == panel.attrs['id'] and 'hidden' in panel.attrs
        assert [n.text.strip() for n in toggle.by_class('metric__label')] == labels
        assert all('visually-hidden' in n.attrs['class'] for n in toggle.by_class('metric__label'))
        assert [' '.join(n.text.split()) for n in toggle.by_class('metric__value')] == values
        assert not toggle.by_class('action-menu__trigger')
        assert row.by_class('action-menu__trigger')
        assert panel.find(lambda n: n.tag == 'table')
        assert all(n.attrs.get('scope') == 'col' for n in panel.find(lambda n: n.tag == 'th'))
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
    sticky = rule('.summary-list__sticky')
    assert 'position: sticky' in sticky and 'top: var(--page-header-height, 0px)' in sticky
    assert 'z-index: var(--z-sticky)' in sticky
    assert 'background-color: var(--list-background)' in sticky
    assert 'border-radius' not in sticky
    assert 'border-bottom: 1px solid var(--list-border)' in sticky
    assert 'text-transform:' not in rule('.summary-list__columns')
    assert 'font-weight: var(--list-weight-value)' in rule('.summary-list__columns')
    assert 'color: var(--list-muted)' in rule('.summary-list__columns')
    assert 'font-size: var(--text-xs)' in rule('.ledger__row--head')
    assert 'font-size: var(--list-text-label)' in rule('.summary-list__columns')
    assert 'gap:' not in rule('.summary-list__items')
    assert 'padding' not in rule('.summary-list__items')
    assert 'padding-inline:' not in rule('.summary-list__track')
    assert 'border' not in rule('.summary-list__columns')
    assert 'min-height: var(--row-h)' in rule('.summary-list__columns')
    assert 'padding: var(--space-3) var(--space-4)' in rule('.disclosure__head')
    assert 'background-color: transparent' in rule('.disclosure__head')
    assert 'text-align: right' in rule('.metric')
    assert 'text-align: right' in rule('.summary-list__label')
    assert 'text-align: right' in rule('.disclosure__panel .records-table :is(th, td).records-cell--number')
    for selector in ('.summary-list__sticky', '.summary-list__columns', '.disclosure__head'):
        declarations = rule(selector)
        assert not re.search(r'(?:^|[;\n])\s*(?:border|box-shadow|outline)\s*:', declarations)
    assert 'background-color:' not in rule('.summary-list__columns')  # Inherits head treatment.
    assert css.index(rule('.summary-list__columns')) > css.index(rule('.disclosure__head'))
    assert '.disclosure__head:hover' in css
    assert 'grid-template-columns: var(--summary-columns)' in rule('.disclosure__metrics')
    # Keep the readable type scale without forcing overflow at 1100px of
    # available content width (76rem previously required 1216px at 16px root).
    assert '--summary-min-width: 48rem' in rule('.disclosure')
    assert '--summary-min-width: 68rem' in rule('.disclosure[data-summary-list="assets"]')
    assert 'min-width: var(--summary-min-width)' in rule('.summary-list__track')
    assert 'padding:' not in rule('.summary-list__track')
    assert 'width: 1rem' in rule('.summary-list__chevron-space')
    assert 'scrollbar-width: none' in rule('.summary-list__body-scroll')
    assert 'scrollbar-width: none' not in rule('.summary-list__header-scroll,\n  .summary-list__body-scroll')
    for selector in ('.summary-list__track', '.summary-list__items', '.summary-list__header-scroll,\n  .summary-list__body-scroll', '.disclosure__item'):
        declarations = rule(selector)
        # These would trap fixed Popper menus or add a nested vertical viewport.
        assert not re.search(r'(?:^|[;\n])\s*(?:transform|filter|backdrop-filter|contain|will-change|height|max-height|z-index)\s*:', declarations)
    assert 'animation-name: op-fade-in' in rule('.disclosure.enter')
    toolbar = rule('.financial-page .page__header')
    assert 'position: sticky' in toolbar and 'top: 0' in toolbar
    assert 'z-index: calc(var(--z-sticky) + 1)' in toolbar
    assert 'background-color: var(--list-background)' in toolbar
    assert 'height:' not in toolbar and 'overflow:' not in toolbar
    assert 'font-size:' not in toolbar and 'font-weight:' not in toolbar
    focus_margin = rule('.summary-list__items :is(button, a, [tabindex])')
    assert 'var(--page-header-height, 0px) + var(--summary-header-height, 4rem)' in focus_margin
    main = Path('portfolio_app/static/js/main.js').read_text(encoding='utf-8')
    assert "strategy: 'fixed'" in main and "boundary: 'viewport'" in main
    assert '--metric-columns: 2' not in css and '--metric-columns: 3' not in css


@pytest.mark.parametrize('url', ['/transactions/', '/portfolios/'])
def test_charcoal_page_scope_and_list_typography(summary_client, url):
    doc = Document(summary_client.get(url).get_data(as_text=True)).root
    main, = doc.by_class('shell__main')
    assert 'financial-page' in main.attrs['class'].split()
    toolbar, = main.by_class('page__header')
    assert toolbar.by_class('page__title') and toolbar.by_class('page__actions')
    assert not toolbar.by_class('summary-list__sticky')
    css = Path('portfolio_app/static/css/app.css').read_text(encoding='utf-8')
    assert '.financial-page { background-color: var(--list-background); }' in css
    item = re.search(r'\.disclosure__item\s*\{([^}]+)', css)[1]
    assert 'font-size: var(--list-text)' in item
    assert 'font-weight: var(--list-weight-body)' in item
    scale = re.search(r'\.disclosure\s*\{([^}]+)', css)[1]
    for name, value in {
        'text': '0.875rem', 'text-detail': '0.8125rem', 'text-label': '0.75rem',
        'weight-body': '400', 'weight-value': '500', 'weight-identity': '550',
    }.items():
        declaration = f'--list-{name}: {value};'
        assert declaration in scale
        assert css.count(declaration) == 1  # Same readable scale on narrow screens.
    numeric = re.search(r'\.metric__value\s*\{([^}]+)', css)[1]
    assert 'font-size:' not in numeric  # Inherits the summary row size.
    assert 'font-weight: var(--list-weight-value)' in numeric
    for name in ('index.html', 'auth/settings.html'):
        assert 'financial-page' not in Path('portfolio_app/templates', name).read_text(encoding='utf-8')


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
        counts = []
        for group in groups:
            panel, = group.by_class('disclosure__panel')
            assert 'hidden' in panel.attrs  # Unlimited rows do not force expansion.
            for body in panel.find(lambda n: n.tag == 'tbody'):
                rows = body.find(lambda n: n.tag == 'tr')
                assert all('hidden' not in row.attrs for row in rows)
                counts.append(len(rows))
        assert max(counts) == 13


@pytest.mark.parametrize('url', ['/transactions/', '/portfolios/'])
def test_empty_expanded_content_retains_inline_feedback_and_disclosure(app, url):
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
    assert 'surface-card' not in row.attrs['class']
    panel, = row.by_class('disclosure__panel')
    assert 'hidden' in panel.attrs
    empty, = panel.by_class('inline-empty')
    assert not panel.find(lambda n: n.tag == 'table')
    if url == '/transactions/':
        button, = empty.find(lambda n: n.tag == 'button')
        assert 'js-add-transaction-btn' in button.attrs['class']
        assert 'Add Entry' in button.text
    else:
        assert 'No entries yet' in empty.text
