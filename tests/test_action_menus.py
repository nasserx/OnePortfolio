"""Rendered contracts for entity and row action menus."""

import json
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from portfolio_app import db
from portfolio_app.models.user import User
from tests._auth import authenticate_client
from tests._html import Document
from portfolio_app.services.factory import Services


VOID_TAGS = {
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
    'link', 'meta', 'param', 'source', 'track', 'wbr',
}
COMPONENTS_CSS = (
    Path(__file__).resolve().parents[1]
    / 'portfolio_app' / 'static' / 'css' / 'components.css'
)
MAIN_JS = (
    Path(__file__).resolve().parents[1]
    / 'portfolio_app' / 'static' / 'js' / 'main.js'
)
APP_CSS = (
    Path(__file__).resolve().parents[1]
    / 'portfolio_app' / 'static' / 'css' / 'app.css'
)
TEMPLATES = Path(__file__).resolve().parents[1] / 'portfolio_app' / 'templates'


class _ActionItem:
    def __init__(self, attrs):
        self.attrs = attrs
        self.text_parts = []
        self.icons = []

    @property
    def text(self):
        return ' '.join(self.text_parts)


class _ActionMenu:
    def __init__(self):
        self.trigger = {}
        self.trigger_icons = []
        self.menu = {}
        self.items = []

    def item(self, text):
        return next(item for item in self.items if item.text == text)


class _ActionMenuParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.menus = []
        self._depth = 0
        self._current = None
        self._menu_depth = None
        self._trigger_depth = None
        self._item = None
        self._item_depth = None

    @staticmethod
    def _classes(attrs):
        return set((attrs.get('class') or '').split())

    def _open(self, tag, raw_attrs):
        attrs = dict(raw_attrs)
        classes = self._classes(attrs)

        if self._current is None and tag == 'div' and 'action-menu' in classes:
            self._current = _ActionMenu()
            self._menu_depth = self._depth
            self.menus.append(self._current)

        if self._current is None:
            return

        if tag == 'button' and 'action-menu__trigger' in classes:
            self._current.trigger = attrs
            self._trigger_depth = self._depth
        elif tag == 'ul' and 'action-menu__menu' in classes:
            self._current.menu = attrs
        elif tag == 'button' and 'dropdown-item' in classes:
            self._item = _ActionItem(attrs)
            self._item_depth = self._depth
            self._current.items.append(self._item)
        elif tag == 'use':
            icon_ref = attrs.get('href')
            if self._item is not None:
                self._item.icons.append(icon_ref)
            elif self._trigger_depth is not None:
                self._current.trigger_icons.append(icon_ref)

    def handle_starttag(self, tag, attrs):
        self._open(tag, attrs)
        if tag not in VOID_TAGS:
            self._depth += 1

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs)

    def handle_data(self, data):
        if self._item is not None and data.strip():
            self._item.text_parts.append(data.strip())

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        self._depth -= 1
        if self._item is not None and self._depth == self._item_depth:
            self._item = None
            self._item_depth = None
        if self._trigger_depth is not None and self._depth == self._trigger_depth:
            self._trigger_depth = None
        if self._current is not None and self._depth == self._menu_depth:
            self._current = None
            self._menu_depth = None


def _seed_user():
    user = User(
        username='action_menu_user',
        email='action_menu_user@example.com',
        is_verified=True,
    )
    user.password_hash = 'legacy-test-hash'
    db.session.add(user)
    db.session.commit()
    return user.id


def _seed_activity(user_id):
    svc = Services(user_id=user_id)
    portfolio = svc.portfolio_service.create_portfolio('Growth', user_id=user_id)
    event = svc.portfolio_service.deposit_funds(
        portfolio.id, Decimal('5000'), date=datetime(2024, 1, 1),
    ).events.one()
    svc.transaction_service.add_symbol(portfolio.id, 'AAPL')
    transaction = svc.transaction_service.add_transaction(
        portfolio_id=portfolio.id,
        transaction_type='Buy',
        symbol='AAPL',
        price=Decimal('100'),
        quantity=Decimal('10'),
        fees=Decimal('0'),
        notes='A "quote", an apostrophe \' & <tag>',
        date=datetime(2024, 1, 2),
    )
    income = svc.transaction_service.add_dividend(
        portfolio_id=portfolio.id,
        symbol='AAPL',
        amount=Decimal('75'),
        date=datetime(2024, 1, 4),
    )
    return {
        'portfolio_id': portfolio.id,
        'event_id': event.id,
        'transaction_id': transaction.id,
        'income_id': income.id,
    }


def _render_pages(app):
    with app.app_context():
        user_id = _seed_user()
        ids = _seed_activity(user_id)

    client = app.test_client()
    authenticate_client(client, user_id)

    rendered = {}
    for path in ('/portfolios/', '/transactions/', f"/transactions/?asset={ids['portfolio_id']}:AAPL"):
        response = client.get(path)
        assert response.status_code == 200, path
        html = response.get_data(as_text=True)
        parser = _ActionMenuParser()
        parser.feed(html)
        rendered[path] = (html, parser.menus)
    return rendered, ids


def _by_label(menus):
    return {menu.trigger['aria-label']: menu for menu in menus}


def test_action_menus_render_the_expected_entity_actions(app):
    rendered, _ids = _render_pages(app)
    portfolio_menus = _by_label(rendered['/portfolios/'][1])
    asset_menus = _by_label(rendered['/transactions/'][1])

    assert [item.text for item in portfolio_menus['Actions for portfolio Growth'].items] == [
        'Rename', 'Deposit', 'Withdraw', 'Transfer', 'Remove',
    ]
    assert [item.text for item in asset_menus['Actions for AAPL in Growth'].items] == [
        'Buy / Sell', 'Add Dividends', 'Remove',
    ]

    assert 'data-bs-target="#newPortfolioModal"' in rendered['/portfolios/'][0]
    assert 'class="btn btn-primary js-add-symbol-btn"' in rendered['/transactions/'][0]


def test_shared_menus_identify_the_entity_and_current_portfolio(app):
    from tests._html import Document

    with app.app_context():
        user_id = _seed_user()
        ids = _seed_activity(user_id)
    client = app.test_client()
    authenticate_client(client, user_id)
    for path, selection in (
        ('/', 'All Portfolios'),
        (f"/?portfolio_id={ids['portfolio_id']}", 'Growth'),
        ('/transactions/', 'All Portfolios'),
        ('/transactions/?portfolio=Growth', 'Growth'),
    ):
        doc = Document(client.get(path).text).root
        options, = doc.by_class('portfolio-options')
        current, = options.find(lambda node: node.attrs.get('aria-current') == 'page')
        assert current.text.strip() == selection
        assert 'active' in current.attrs['class'].split()
        account, = doc.by_class('sidenav__user')
        assert account.by_class('dropdown-header')[0].text.strip() == 'action_menu_user'
        assert account.by_class('dropdown-item--danger')[0].text.strip() == 'Sign Out'
        if path.startswith('/transactions/'):
            trigger, = doc.by_class('action-menu__trigger')
            assert trigger.attrs['aria-label'] == 'Actions for AAPL in Growth'
            actions, = doc.by_class('action-menu__menu')
            assert not actions.by_class('dropdown-header')
            assert actions.text.strip().startswith('Buy / Sell')

    portfolios = Document(client.get('/portfolios/').text).root
    menu, = portfolios.by_class('action-menu__menu')
    header, = menu.by_class('dropdown-header')
    assert header.text.strip() == 'Growth'


def test_portfolio_filter_distinguishes_system_labels_without_changing_links(app):
    with app.app_context():
        uid = _seed_user()
        svc = Services(user_id=uid)
        pid = svc.portfolio_service.create_portfolio('All Portfolios').id
        svc.portfolio_service.create_portfolio('choose portfolio')
        svc.portfolio_service.create_portfolio('Other & Co')
        svc.portfolio_service.deposit_funds(pid, Decimal('75'), date=datetime(2024, 1, 1))
    client = app.test_client()
    authenticate_client(client, uid)
    for base, selected in (
        ('/', f'/?portfolio_id={pid}'),
        ('/transactions/', '/transactions/?portfolio=All+Portfolios'),
    ):
        for path, active in ((base, 'All Portfolios'), (selected, 'Only “All Portfolios”')):
            doc = Document(client.get(path).text).root
            options, = doc.by_class('portfolio-options')
            links = {link.text.strip(): link.attrs['href'] for link in options.by_class('dropdown-item')}
            assert links['All Portfolios'] == base
            assert links['Only “All Portfolios”'] == selected
            assert 'Other & Co' in links
            assert ('Only “choose portfolio”' if base == '/transactions/' else 'choose portfolio') in links
            current, = options.find(lambda node: node.attrs.get('aria-current') == 'page')
            assert current.text.strip() == active
            assert doc.by_class('filter-dropdown-btn__label')[0].text.strip() == active
    stale = Document(client.get('/transactions/?portfolio=Missing').text).root
    assert stale.by_class('filter-dropdown-btn__label')[0].text.strip() == 'Choose Portfolio'


def test_stale_asset_filter_is_distinct_from_an_empty_portfolio(app):
    from tests._html import Document

    with app.app_context():
        uid = _seed_user()
        _seed_activity(uid)
        Services(user_id=uid).portfolio_service.create_portfolio('Empty', user_id=uid)
    client = app.test_client()
    authenticate_client(client, uid)
    stale = Document(client.get('/transactions/?portfolio=OldName').text).root
    assert 'Portfolio Unavailable' in stale.text
    assert 'No Assets Yet' not in stale.text
    assert not stale.by_class('symbol-card')
    recovery, = stale.by_class('empty-state')[0].find(lambda n: n.tag == 'a')
    assert recovery.attrs['href'] == '/transactions/'
    assert 'AAPL' in client.get(recovery.attrs['href']).text
    empty = client.get('/transactions/?portfolio=Empty').text
    assert 'No Assets Yet' in empty
    assert 'Portfolio Unavailable' not in empty


def test_action_menu_triggers_keep_bootstrap_and_accessibility_contracts(app):
    rendered, _ids = _render_pages(app)
    menus = rendered['/portfolios/'][1] + rendered['/transactions/'][1]

    assert len(menus) == 2
    for menu in menus:
        classes = set(menu.trigger['class'].split())
        assert {'btn', 'btn-icon', 'dropdown-toggle', 'action-menu__trigger'} <= classes
        assert menu.trigger['type'] == 'button'
        assert menu.trigger['data-bs-toggle'] == 'dropdown'
        assert menu.trigger['data-bs-boundary'] == 'viewport'
        assert menu.trigger['aria-expanded'] == 'false'
        assert menu.trigger['aria-haspopup'] == 'true'
        assert menu.trigger['aria-label'].startswith('Actions for ')
        assert menu.trigger['aria-label'] != 'Actions'
        assert {'dropdown-menu', 'dropdown-menu-end', 'action-menu__menu'} <= set(
            menu.menu['class'].split()
        )
        assert menu.trigger_icons == ['#op-icon-dots-vertical']


def test_action_menus_share_viewport_safe_popper_positioning():
    source = MAIN_JS.read_text(encoding='utf-8')

    assert "querySelectorAll('[data-bs-toggle=\"dropdown\"]')" in source
    assert "boundary: 'viewport'" in source
    assert "strategy: 'fixed'" in source

    css = COMPONENTS_CSS.read_text(encoding='utf-8')
    dropdown_show_rule = css.split('.dropdown-menu.show', 1)[1].split('}', 1)[0]
    assert 'op-fade-in' in dropdown_show_rule
    assert 'op-scale-in' not in dropdown_show_rule
    assert 'transform' not in dropdown_show_rule

    app_css = APP_CSS.read_text(encoding='utf-8')
    assert '.disclosure.enter { animation-name: op-fade-in; }' in app_css
    assert 'animation: op-fade-in var(--dur-3) var(--ease-out);' in app_css
    assert 'op-reveal' not in app_css


def test_action_items_preserve_dispatch_classes_and_payloads(app):
    rendered, ids = _render_pages(app)
    portfolio_menus = _by_label(rendered['/portfolios/'][1])
    asset_menus = _by_label(rendered['/transactions/'][1])

    portfolio = portfolio_menus['Actions for portfolio Growth']
    assert portfolio.item('Rename').attrs['class'].endswith('js-rename-portfolio-btn')
    assert portfolio.item('Rename').attrs['data-portfolio-id'] == str(ids['portfolio_id'])
    assert portfolio.item('Rename').attrs['data-name'] == 'Growth'
    assert portfolio.item('Deposit').attrs['class'].endswith('js-deposit-funds-btn')
    assert portfolio.item('Deposit').attrs['data-portfolio-id'] == str(ids['portfolio_id'])
    assert portfolio.item('Deposit').attrs['data-name'] == 'Growth'
    assert portfolio.item('Withdraw').attrs['class'].endswith('js-withdraw-funds-btn')
    assert 'data-withdrawable-cash-input' not in portfolio.item('Withdraw').attrs
    assert portfolio.item('Remove').attrs['class'].endswith('js-delete-portfolio-btn')

    asset = asset_menus['Actions for AAPL in Growth']
    assert asset.item('Buy / Sell').attrs['class'].endswith('js-add-transaction-btn')
    assert asset.item('Buy / Sell').attrs['data-symbol'] == 'AAPL'
    assert asset.item('Add Dividends').attrs['class'].endswith('js-add-dividend-btn')
    assert asset.item('Remove').attrs['class'].endswith('js-delete-symbol-btn')
    assert asset.item('Remove').attrs['data-tx-count'] == '1'
    assert asset.item('Remove').attrs['data-dividend-count'] == '1'


def test_history_rows_share_actions_with_exact_edit_payloads(app):
    rendered, ids = _render_pages(app)
    expected = {
        'Deposit entry on 2024-01-01': ('event', 'event', 'event_id'),
        'Buy entry for AAPL on 2024-01-02': ('transaction', 'tx', 'transaction_id'),
        'dividend income entry for AAPL on 2024-01-04': ('dividend', 'div', 'income_id'),
    }
    found = []
    for html, _ in rendered.values():
        for table in Document(html).root.by_class('records-table'):
            assert not table.by_class('action-menu')
            assert not table.find(lambda n: n.tag == 'button')
            header = table.find(lambda n: n.tag == 'th')[0]
            assert header.find(lambda n: 'data-history-all' in n.attrs)[0].attrs['aria-label'] == 'Select all entries'
            for row in table.find(lambda n: n.tag == 'tbody')[0].find(lambda n: n.tag == 'tr'):
                choice, = row.find(lambda n: 'data-history-item' in n.attrs)
                assert choice.tag == 'input' and choice.attrs['type'] == 'checkbox'
                label = choice.attrs['aria-label'].split('Select ')[1]
                hook, attr, id_key = expected[label]
                found.append(label)
                assert choice.attrs['value'] == f'{hook}:{ids[id_key]}'
                payload = json.loads(choice.attrs['data-' + attr])
                assert payload['id'] == ids[id_key]
                if attr == 'tx':
                    assert payload['notes'] == 'A "quote", an apostrophe \' & <tag>'
        for group in Document(html).root.by_class('history-actions'):
            assert group.attrs['role'] == 'group' and 'hidden' not in group.attrs
            edit, remove = group.find(lambda n: n.tag == 'button')
            for button, verb, glyph in ((edit, 'Edit', 'edit'), (remove, 'Remove', 'trash')):
                assert button.text.strip() == verb and button.attrs['type'] == 'button'
                assert [n.attrs['href'] for n in button.find(lambda n: n.tag == 'use')] == ['#op-icon-' + glyph]
            assert 'btn-danger' in remove.attrs['class'].split()
            assert all('disabled' in btn.attrs for btn in (edit, remove))
    assert sorted(found) == sorted(expected)


def test_portfolio_dialog_clicks_reach_bootstrap_menu_dismissal():
    source = (TEMPLATES / 'portfolios.html').read_text(encoding='utf-8')
    dispatch = source.split('function wireActionButtons()', 1)[1].split('})();', 1)[0]
    # Bootstrap's delegated document listener closes the menu on bubble.
    assert 'ev.stopPropagation()' not in dispatch
    assert 'ev.stopImmediatePropagation()' not in dispatch


def test_existing_delegated_dispatch_still_owns_every_menu_action():
    sources = {
        'portfolios.html': {
            'js-rename-portfolio-btn', 'js-deposit-funds-btn', 'js-withdraw-funds-btn',
            'js-delete-portfolio-btn',
        },
        'assets.html': {
            'js-add-transaction-btn', 'js-add-dividend-btn',
            'js-delete-symbol-btn',
        },
    }

    for template_name, hooks in sources.items():
        source = (TEMPLATES / template_name).read_text(encoding='utf-8')
        for hook in hooks:
            assert ".closest('.{0}')".format(hook) in source


def test_remove_items_keep_destructive_presentation(app):
    rendered, _ids = _render_pages(app)
    menus = rendered['/portfolios/'][1] + rendered['/transactions/'][1]

    for menu in menus:
        for item in menu.items:
            classes = set(item.attrs['class'].split())
            if item.text == 'Remove':
                assert 'dropdown-item--danger' in classes
                assert '#op-icon-trash' in item.icons
            else:
                assert 'dropdown-item--danger' not in classes

    css = COMPONENTS_CSS.read_text(encoding='utf-8')
    dropdown_item_rule = css.split('.dropdown-item {', 1)[1].split('}', 1)[0]
    assert 'font-size: var(--menu-text);' in dropdown_item_rule
    assert 'line-height: var(--leading-snug);' in dropdown_item_rule
    assert 'gap: var(--space-3);' in dropdown_item_rule
    assert 'padding: var(--space-2) var(--space-3);' in dropdown_item_rule
    assert 'border-radius: var(--radius-md);' in dropdown_item_rule
    assert '.dropdown-item--danger { color: var(--destructive); }' in css
    assert '.dropdown-item--danger:hover,' in css
    assert 'background-color: var(--destructive-soft);' in css


def test_asset_menu_only_offers_whole_asset_removal_for_a_tracked_symbol(app):
    with app.app_context():
        uid = _seed_user()
        pid = _seed_activity(uid)['portfolio_id']
        service = Services(user_id=uid).transaction_service
        service.add_dividend(pid, 'INCOME', Decimal('10'), datetime(2024, 1, 5))
        service.add_transaction(pid, 'Buy', 'TRADE', Decimal('5'), Decimal('1'), Decimal('0'),
                                date=datetime(2024, 1, 6))
    client = app.test_client()
    authenticate_client(client, uid)
    doc = Document(client.get('/transactions/').text).root
    remove, = doc.by_class('js-delete-symbol-btn')
    assert remove.attrs['data-symbol'] == 'AAPL'
    assert remove.attrs['data-portfolio'] == 'Growth'
    assert len(doc.by_class('js-add-transaction-btn')) == 3
    assert len(doc.by_class('js-add-dividend-btn')) == 3
    assert doc.find(lambda node: node.attrs.get('id') == 'delete_symbol_portfolio_name')
