"""Date-aware sale capacity through the same owner-scoped ledger as a sale."""

from datetime import datetime
from decimal import Decimal as D

import pytest

from portfolio_app.calculators.portfolio_calculator import PortfolioCalculator as PC
from portfolio_app.services.transaction_service import ValidationError
from portfolio_app.models import User
from portfolio_app import db
from tests._auth import authenticate_client
from tests.test_financial_baseline import ledger, _historical_trade


@pytest.fixture
def holdings(app, ledger):
    client = app.test_client()
    authenticate_client(client, ledger.uid)

    def read(**params):
        args = dict(portfolio_id=ledger.pid, symbol='btc', user_timezone='UTC')
        return client.get('/api/holdings', query_string={**args, **params})

    return read


def test_backdated_sell_max_preserves_later_sales_and_exact_fraction(ledger, holdings):
    service = ledger.svc.transaction_service
    ledger.svc.portfolio_service.deposit_funds(ledger.pid, D('100'), date=datetime(2024, 1, 1))
    fraction = D('0.000000000000000000000000000001')
    for kind, qty, day in [('Buy', '2.000000000000000000000000000001', 2),
                           ('Sell', '1', 2), ('Sell', '1', 4), ('Buy', '8', 5)]:
        service.add_transaction(ledger.pid, kind, 'BTC', D('1'), D(qty), D('0'), date=datetime(2024, 1, day))
    before = PC.get_financial_snapshot(ledger.uid)
    assert holdings(date='2024-01-01').json['max_sell_quantity'] == '0'
    for day in (2, 3, 4):
        result = holdings(date=f'2024-01-0{day}')
        assert result.cache_control.no_store
        assert result.json['max_sell_quantity'] == format(fraction, 'f')
        assert result.json['held_quantity'] == holdings().json['held_quantity']
    assert holdings(date='2024-01-05').json['max_sell_quantity'] == '8.000000000000000000000000000001'
    assert 'max_sell_quantity' not in holdings().json
    assert PC.get_financial_snapshot(ledger.uid) == before
    with pytest.raises(ValidationError):
        service.add_transaction(ledger.pid, 'Sell', 'BTC', D('1'), D('1'), D('0'), date=datetime(2024, 1, 3))
    service.add_transaction(ledger.pid, 'Sell', 'BTC', D('1'), fraction, D('0'), date=datetime(2024, 1, 3))
    assert holdings(date='2024-01-03').json['max_sell_quantity'] == '0'
    assert holdings().json['held_quantity'] == '8'


def test_later_buys_do_not_increase_earlier_sell_max(ledger, holdings):
    _historical_trade(ledger, 'Buy', '1', '2', 1)
    _historical_trade(ledger, 'Buy', '1', '8', 5)
    result = holdings(date='2024-01-03')
    assert result.json['held_quantity'] == '10'
    assert result.json['max_sell_quantity'] == '2'
    assert holdings(date='2024-01-03', symbol='OTHER').json['max_sell_quantity'] == '0'
    assert holdings(date='2024-01-03', portfolio_id=ledger.pid + 999).status_code == 404


@pytest.mark.parametrize('date', ['', 'invalid', '2099-01-01'])
def test_invalid_sell_max_date_never_falls_back_to_current_balance(holdings, date):
    assert holdings(date=date).status_code == 400


def test_dated_holdings_reject_foreign_portfolios(app, ledger):
    _historical_trade(ledger, 'Buy', '1', '2', 1)
    other = User(username='other', email='other@example.com', is_verified=True)
    db.session.add(other)
    db.session.commit()
    client = app.test_client()
    authenticate_client(client, other.id)
    response = client.get('/api/holdings', query_string={
        'portfolio_id': ledger.pid, 'symbol': 'BTC', 'date': '2024-01-01',
    })
    assert response.status_code == 404
    assert 'held_quantity' not in response.json
    assert 'max_sell_quantity' not in response.json


@pytest.mark.parametrize('quantity,expected', [
    ('0.' + '0' * 64 + '1', '0'),
    ('1.' + '1' * 65, '1.' + '1' * 64),
    ('1' + '0' * 64, '9' * 64 + '.' + '9' * 64),
])
def test_sell_max_respects_input_limits_without_changing_historical_quantity(ledger, holdings, quantity, expected):
    _historical_trade(ledger, 'Buy', '1', quantity, 1)
    result = holdings(date='2024-01-01').json
    assert result['held_quantity'] == quantity
    assert result['max_sell_quantity'] == expected
