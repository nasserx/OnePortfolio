"""Portfolio names and asset symbols must survive the entire write/read cycle."""

from decimal import Decimal as D

import pytest

from portfolio_app import db
from portfolio_app.models import Dividend, Portfolio, Symbol, Transaction
from portfolio_app.models.user import User
from portfolio_app.services.factory import Services
from portfolio_app.services.mutation import current_revision
from portfolio_app.services.transaction_service import ValidationError
from portfolio_app.utils.messages import MESSAGES
from tests.test_financial_baseline import ledger
from tests.test_mutation_integrity import client_for, post, token
from tests.test_portfolio_transfers import pair, day


@pytest.mark.parametrize('name,error', [
    ('  bAsELine ', 'PORTFOLIO_NAME_TAKEN'),
    ('   ', 'FIELD_REQUIRED'),
    ('x' * 21, 'NAME_TOO_LONG'),
])
@pytest.mark.parametrize('action', ['create', 'rename'])
def test_direct_portfolio_writes_enforce_form_rules(pair, name, error, action):
    ps = pair.svc.portfolio_service
    before = pair.svc.overview_service.get_financial_snapshot()
    revision = current_revision(pair.uid)
    with pytest.raises(ValueError) as rejected:
        if action == 'create':
            ps.create_portfolio(name)
        else:
            ps.rename_portfolio(pair.b, name)
    assert str(rejected.value) == MESSAGES[error]
    assert pair.svc.overview_service.get_financial_snapshot() == before
    assert current_revision(pair.uid) == revision


def test_name_comparison_is_owner_scoped_and_preserves_display_spelling(app, ledger):
    other = User(username='other', email='other@example.com', is_verified=True)
    db.session.add(other)
    db.session.commit()
    ps = ledger.svc.portfolio_service
    first = ps.create_portfolio('  Straße  ')
    assert first.name == 'Straße'
    second = Services(user_id=other.id).portfolio_service.create_portfolio('STRASSE')
    assert second.name == 'STRASSE'
    with pytest.raises(ValueError):
        ps.create_portfolio('STRASSE')
    client = client_for(app, ledger.uid)
    for url in ['/portfolios/add', f'/portfolios/rename/{ledger.pid}']:
        response = post(client, url, {'name': ' STRASSE '}, token(app, ledger.uid))
        assert response.status_code == 400
        assert response.json['errors'] == {'__all__': MESSAGES['PORTFOLIO_NAME_TAKEN']}


def test_existing_padded_name_is_not_rewritten_or_duplicated(ledger):
    row = Portfolio(user_id=ledger.uid, name='  Historic  ')
    db.session.add(row)
    db.session.commit()
    with pytest.raises(ValueError):
        ledger.svc.portfolio_service.create_portfolio('historic')
    assert row.name == '  Historic  '


# Uppercasing this 20-character input produces 21 characters.
EXPANDED = 'a' * 19 + 'ß'


@pytest.mark.parametrize('symbol,error', [
    (EXPANDED, 'SYMBOL_TOO_LONG'), ('A/B', 'INVALID_SYMBOL'), ('-ABC', 'INVALID_SYMBOL'),
])
@pytest.mark.parametrize('action', ['track', 'buy', 'edit', 'dividend'])
def test_reject_invalid_symbol_before_writing_via_service_or_route(app, pair, action, symbol, error):
    p = pair
    svc = p.svc.transaction_service
    trade_id = svc.add_transaction(p.a, 'Buy', 'XYZ', D('10'), D('1'), D('0'), date=day(2)).id
    before = p.svc.overview_service.get_financial_snapshot()
    revision = current_revision(p.uid)
    with pytest.raises((ValueError, ValidationError)) as rejected:
        if action == 'track':
            path, field, fields = 'symbols/add', 'symbol_ticker', {'symbol_portfolio_id': p.a}
            svc.add_symbol(p.a, symbol)
        elif action == 'buy':
            path, field = 'add', 'symbol'
            fields = dict(portfolio_id=p.a, transaction_type='Buy', quantity='1', price='2', date='2024-01-03')
            svc.add_transaction(p.a, 'Buy', symbol, D('2'), D('1'), D('0'), date=day(3))
        elif action == 'edit':
            path, field, fields = f'edit/{trade_id}', 'edit_symbol', {'edit_price': '11'}
            svc.update_transaction(trade_id, symbol=symbol, price=D('11'))
        else:
            path, field = 'dividends/add', 'div_symbol'
            fields = dict(portfolio_id=p.a, amount='1', date='2024-01-03')
            svc.add_dividend(p.a, symbol, D('1'), day(3))
    assert str(rejected.value) == MESSAGES[error]
    client = client_for(app, p.uid)
    response = post(client, '/transactions/' + path, {**fields, field: symbol}, token(app, p.uid))
    assert response.status_code == 400
    assert response.json['errors'] == {field: MESSAGES[error]}
    assert current_revision(p.uid) == revision
    assert Symbol.query.count() == 0
    assert p.svc.overview_service.get_financial_snapshot() == before


def test_exact_limit_preserves_punctuation_and_cash(pair):
    svc = pair.svc.transaction_service
    raw = '  brk.b_-1' + 'a' * 10 + 'ß  '
    symbol = 'BRK.B_-1' + 'A' * 10 + 'SS'
    assert len(symbol) == 20
    assert svc.add_symbol(pair.a, raw).symbol == symbol
    svc.add_transaction(pair.a, 'Buy', raw, D('10'), D('2'), D('1'), date=day(2))
    svc.add_dividend(pair.a, symbol, D('3'), day(3))
    svc.add_transaction(pair.a, 'Sell', symbol, D('14'), D('2'), D('1'), date=day(4))
    totals = pair.svc.overview_service.get_financial_snapshot().totals
    assert totals['cash_balance'] == totals['book_value'] == D('1009')
    assert totals['realized_trading_pnl'] == D('6')
    assert totals['dividend_income'] == D('3')


@pytest.fixture
def historical_buy(pair):
    buy = Transaction(portfolio_id=pair.a, transaction_type='Buy', symbol=EXPANDED,
                      price=D('2'), quantity=D('3'), fees=D('0'), date=day(2))
    db.session.add_all([buy, Symbol(portfolio_id=pair.a, symbol=EXPANDED.upper())])
    db.session.commit()
    return buy


def test_legacy_symbol_exception_does_not_cross_portfolios_or_owners(pair, historical_buy):
    before = pair.svc.overview_service.get_financial_snapshot()
    revision = current_revision(pair.uid)
    for service, pid in [
        (pair.svc.transaction_service, pair.b),
        (Services(user_id=pair.uid + 1).transaction_service, pair.a),
    ]:
        with pytest.raises(ValueError):
            service.add_transaction(pid, 'Sell', EXPANDED, D('3'), D('1'), D('0'), date=day(3))
        with pytest.raises(ValueError):
            service.delete_symbol(pid, EXPANDED)
    assert pair.svc.overview_service.get_financial_snapshot() == before
    assert current_revision(pair.uid) == revision
    assert Symbol.query.one().portfolio_id == pair.a


@pytest.mark.parametrize('source', ['tracker', 'trade', 'income'])
def test_legacy_symbols_resolve_only_in_the_original_portfolio(pair, source):
    key = dict(portfolio_id=pair.a, symbol=' a/b c ')
    if source == 'tracker':
        row = Symbol(**key)
    elif source == 'trade':
        row = Transaction(**key, transaction_type='Buy', price=D('1'), quantity=D('1'), fees=D(0), date=day(2))
    else:
        row = Dividend(**key, amount=D('1'), date=day(2))
    db.session.add(row)
    db.session.commit()
    service = pair.svc.transaction_service
    with pytest.raises(ValidationError):
        service.add_dividend(pair.b, 'A/B C', D('2'), day(3))
    assert service.add_dividend(pair.a, 'A/B C', D('2'), day(3)).symbol == 'A/B C'
    assert row.symbol == ' a/b c '


def test_historical_expansion_can_still_be_edited_sold_and_removed(app, pair, historical_buy):
    buy = historical_buy
    client = client_for(app, pair.uid)

    def submit(path, **data):
        response = post(client, '/transactions/' + path, data, token(app, pair.uid))
        assert response.status_code == 200, response.json

    submit(f'edit/{buy.id}', edit_symbol=EXPANDED.upper(), edit_notes='old trade')
    assert buy.symbol == EXPANDED and buy.notes == 'old trade'
    submit('add', portfolio_id=pair.a, transaction_type='Sell', symbol=EXPANDED.upper(),
           quantity='3', price='3', date='2024-01-03')
    assert pair.svc.overview_service.get_financial_snapshot().totals['cash_balance'] == D('1003')
    submit('symbols/delete', delete_symbol_portfolio_id=pair.a, delete_symbol_ticker=EXPANDED.upper())
    assert pair.svc.overview_service.get_financial_snapshot().totals['cash_balance'] == D('1000')
    assert Transaction.query.count() == Symbol.query.count() == 0
