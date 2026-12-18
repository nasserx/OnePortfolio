"""Query and replay budgets for complete authenticated financial responses."""

from decimal import Decimal as D
from unittest.mock import patch

from sqlalchemy import event

from portfolio_app import db
from portfolio_app.calculators import financial_snapshots as snapshots
from portfolio_app.calculators.portfolio_calculator import PortfolioCalculator as PC
from portfolio_app.models import Portfolio, Transaction, User
from portfolio_app.repositories import financial_records
from portfolio_app.services.factory import Services
from tests._auth import authenticate_client
from tests.test_financial_baseline import ledger
from tests.test_portfolio_transfers import day, pair, transfer


def measure(client, path):
    statements = []

    def record(conn, cursor, statement, *args):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)

    event.listen(db.engine, 'before_cursor_execute', record)
    try:
        with patch.object(snapshots, 'replay_symbol_transactions',
                          wraps=snapshots.replay_symbol_transactions) as replay:
            response = client.get(path)
            assert response.status_code == 200
            return len(statements), replay.call_count
    finally:
        event.remove(db.engine, 'before_cursor_execute', record)


def seed_trade(pid, symbol):
    db.session.add(Transaction(portfolio_id=pid, symbol=symbol, transaction_type='Buy',
                               quantity=D('1.25'), price=D('1.234'), fees=D('0.001'), date=day(1)))


def test_page_queries_do_not_grow_with_portfolios_or_assets(ledger, app):
    client = app.test_client()
    authenticate_client(client, ledger.uid)
    seed_trade(ledger.pid, 'ABC')
    db.session.commit()
    paths = ['/', '/portfolios/', '/transactions/', '/api/portfolio-summary']
    baseline = {path: measure(client, path) for path in paths}
    for index in range(12):
        portfolio = Portfolio(user_id=ledger.uid, name=f'Portfolio {index}')
        db.session.add(portfolio)
        db.session.flush()
        seed_trade(portfolio.id, 'ABC')
        seed_trade(ledger.pid, f'OTHER{index}')
    db.session.commit()
    for path in paths:
        count, replays = measure(client, path)
        assert count <= baseline[path][0], path
        assert replays == 25, path
    assert measure(client, '/transactions/?portfolio=Baseline')[1] == 13


def test_detail_fetches_and_replays_only_requested_asset(ledger, app):
    client = app.test_client()
    authenticate_client(client, ledger.uid)
    seed_trade(ledger.pid, ' brk.b ')
    db.session.commit()
    path = f'/transactions/?asset={ledger.pid}:BRK.B'
    initial = measure(client, path)
    for index in range(100):
        seed_trade(ledger.pid, f'OTHER{index}')
    db.session.commit()
    # Force a true ORM load even if the first request still references the row.
    for row in list(db.session.identity_map.values()):
        if isinstance(row, Transaction):
            db.session.expunge(row)
    loaded = []

    def capture(row, context):
        loaded.append(row.symbol)

    event.listen(Transaction, 'load', capture)
    try:
        assert measure(client, path) == (initial[0], 1)
    finally:
        event.remove(Transaction, 'load', capture)
    assert loaded == [' brk.b ']
    assert client.get(path + '&portfolio=Another').status_code == 302
    assert client.get(path.replace('BRK.B', 'BRK_B')).status_code == 302
    assert client.get(path.replace('BRK.B', 'brk.b')).status_code == 302


def test_cross_batch_transfer_is_counted_once_and_filtered_side_survives(pair, monkeypatch):
    transfer(pair, amount='123.456')
    expected = PC.get_financial_snapshot(pair.uid)
    monkeypatch.setattr(financial_records, 'PORTFOLIO_BATCH_SIZE', 1)
    report = PC.get_financial_snapshot(pair.uid)
    assert report == expected
    assert report.totals['transfer_in'] == report.totals['transfer_out'] == D('123.456')
    assert report.totals['cash_balance'] == D('1000')
    assert report.totals['net_internal_transfers'] == D('0')
    for row in report.portfolios:
        assert row == PC.get_portfolio_snapshot(row.portfolio_id, user_id=pair.uid)
        assert row == PC.get_portfolio_snapshot(str(row.portfolio_id), user_id=pair.uid)


def test_report_rows_and_detail_stay_owner_scoped(pair, app):
    owner = User(username='other', email='other-report@example.com', is_verified=True)
    db.session.add(owner)
    db.session.commit()
    svc = Services(user_id=owner.id)
    foreign = svc.portfolio_service.create_portfolio('Private', user_id=owner.id).id
    svc.portfolio_service.deposit_funds(foreign, D('10'), date=day(1))
    svc.transaction_service.add_symbol(foreign, 'ABC')
    svc.transaction_service.add_dividend(foreign, 'ABC', D('2'), day(2))
    seed_trade(foreign, 'ABC')
    seed_trade(pair.a, 'ABC')
    db.session.commit()
    rows = financial_records.load_portfolio_records([pair.a, foreign], user_id=pair.uid, include_trackers=True)
    assert rows[foreign] == financial_records.PortfolioRecords()
    assert len(rows[pair.a].trades) == 1
    client = app.test_client()
    authenticate_client(client, pair.uid)
    response = client.get(f'/transactions/?asset={foreign}:ABC')
    assert response.status_code == 302
    assert 'Private' not in client.get('/transactions/').text
