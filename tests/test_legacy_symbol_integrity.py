"""Canonical asset identity across historical rows and new financial operations."""

import sqlite3
from decimal import Decimal as D

import pytest

from portfolio_app import create_app, db
from portfolio_app.calculators.portfolio_calculator import PortfolioCalculator as PC
from portfolio_app.models import Transaction, Dividend, Symbol
from portfolio_app.services.factory import Services
from portfolio_app.services.transaction_service import ValidationError
from tests.test_migrations import _config_for, _create_version_33_no_action_database
from tests.test_mutation_integrity import client_for
from tests.test_financial_baseline import ledger
from tests.test_portfolio_transfers import pair, day


@pytest.fixture
def legacy(pair):
    db.session.add_all([
        Symbol(portfolio_id=pair.a, symbol=' abc '),
        Transaction(portfolio_id=pair.a, transaction_type='Buy', symbol='abc',
                    price=D('10'), quantity=D('2'), fees=D('0'), date=day(2)),
        Transaction(portfolio_id=pair.a, transaction_type='Buy', symbol='\tAbC ',
                    price=D('20'), quantity=D('1'), fees=D('0'), date=day(3)),
        Dividend(portfolio_id=pair.a, symbol=' abc ', amount=D('3'), date=day(4), notes='legacy-income'),
    ])
    db.session.commit()
    return pair


def test_mixed_symbols_reconcile_without_rewriting_history(legacy):
    p = legacy
    snapshot = PC.get_portfolio_snapshot(p.a, user_id=p.uid)
    assert snapshot.cash_balance == D('963')
    assert snapshot.transactions['position_cost_basis'] == D('40')
    assert snapshot.metrics['book_value'] == D('1003')
    asset = PC.get_asset_snapshot(p.a, 'ABC', user_id=p.uid)
    assert snapshot.asset('ABC') == asset
    assert len(asset.transaction_projections) == 2
    assert PC.get_quantity_held_for_symbol(p.a, ' abc ', user_id=p.uid) == D('3')
    assert {row.symbol for row in Transaction.query.all()} == {'abc', '\tAbC '}


def test_legacy_asset_detail_has_trade_projections_and_income(legacy, app):
    client = client_for(app, legacy.uid)
    response = client.get('/transactions/', query_string={'asset': f'{legacy.a}:ABC'})
    assert response.status_code == 200
    assert 'legacy-income' in response.text


def test_legacy_sell_and_backdated_quantity_guard(legacy):
    p = legacy
    service = p.svc.transaction_service
    service.add_transaction(p.a, 'Sell', 'ABC', D('20'), D('3'), D('0'), date=day(5))
    snapshot = PC.get_portfolio_snapshot(p.a, user_id=p.uid)
    assert snapshot.cash_balance == snapshot.metrics['book_value'] == D('1023')
    assert snapshot.transactions['position_cost_basis'] == D('0')
    with pytest.raises(ValidationError):
        service.delete_transaction(Transaction.query.filter_by(symbol='abc').one().id)
    assert PC.get_portfolio_snapshot(p.a, user_id=p.uid) == snapshot


def test_tracker_duplicate_and_removal_include_legacy_variants(legacy):
    p = legacy
    service = p.svc.transaction_service
    service.add_symbol(p.b, 'ABC')
    with pytest.raises(ValueError):
        service.add_symbol(p.a, 'ABC')
    service.delete_symbol(p.a, 'ABC')
    assert Symbol.query.one().portfolio_id == p.b
    assert Transaction.query.count() == Dividend.query.count() == 0
    assert PC.get_portfolio_snapshot(p.a, user_id=p.uid).cash_balance == D('1000')


def test_historical_edit_preserves_spelling_and_checks_all_later_sales(legacy):
    p = legacy
    service = p.svc.transaction_service
    buy_id = Transaction.query.filter_by(symbol='abc').one().id
    service.add_transaction(p.a, 'Sell', 'ABC', D('20'), D('2'), D('0'), date=day(5))
    service.update_transaction(buy_id, price=D('11'), symbol='ABC')
    assert db.session.get(Transaction, buy_id).symbol == 'abc'
    with pytest.raises(ValidationError):
        service.update_transaction(buy_id, symbol='OTHER')
    with pytest.raises(ValidationError):
        service.add_transaction(p.a, 'Sell', 'ABC', D('10'), D('1'), D('0'), date=day(1))
    with pytest.raises(ValidationError):
        p.svc.history_service.remove(p.a, 'ABC', {('transaction', buy_id)})
    assert PC.get_quantity_held_for_symbol(p.a, 'ABC', user_id=p.uid) == D('1')


def test_lookup_never_crosses_owners_or_accepts_empty_symbols(legacy):
    p = legacy
    other = Services(user_id=p.uid + 1)
    assert not other.transaction_repo.get_by_symbol(p.a, 'ABC')
    assert not other.dividend_repo.get_by_symbol(p.a, 'ABC')
    assert other.symbol_repo.get_by_portfolio_and_ticker(p.a, 'ABC') is None
    assert PC.get_quantity_held_for_symbol(p.a, 'ABC', user_id=p.uid + 1) == D('0')
    service = p.svc.transaction_service
    with pytest.raises(ValueError):
        service.add_symbol(p.a, '  ')
    with pytest.raises(ValueError):
        service.add_transaction(p.a, 'Buy', ' ', D('1'), D('1'), D('0'), date=day(1))
    with pytest.raises(ValueError):
        service.update_transaction(Transaction.query.first().id, symbol=' ')
    assert Transaction.query.count() == 2


@pytest.mark.parametrize('ambiguous', [False, True])
def test_upgrade_stops_before_writing_unresolved_assets(tmp_path, ambiguous):
    path = tmp_path / 'legacy.sqlite'
    _create_version_33_no_action_database(path)
    with sqlite3.connect(path) as conn:
        if ambiguous:
            conn.execute("INSERT INTO symbol (id, portfolio_id, symbol) VALUES (70, 51, ' aapl ')")
        else:
            conn.execute("""UPDATE "transaction" SET symbol='  ' WHERE id=61""")
        before = tuple(conn.iterdump())
    with pytest.raises(RuntimeError, match='ambiguous tracked symbol' if ambiguous else 'unresolved symbol'):
        create_app(_config_for(path))
    with sqlite3.connect(path) as conn:
        assert tuple(conn.iterdump()) == before
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 33
