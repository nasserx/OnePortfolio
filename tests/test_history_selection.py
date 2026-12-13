"""Remove only the proposed, owned records in one audited mutation."""

from decimal import Decimal as D

import pytest

from portfolio_app import db
from portfolio_app.models import User, Transaction, Dividend, PortfolioTransfer, PortfolioEvent
from portfolio_app.models.financial_audit import FinancialAudit
from portfolio_app.services.factory import Services
from portfolio_app.services.mutation import current_revision
from portfolio_app.utils.messages import MESSAGES
from portfolio_app.utils.mutation_requests import issue_mutation_token
from tests._auth import authenticate_client
from tests._financial import assert_accounting_invariants
from tests.test_financial_baseline import ledger
from tests.test_portfolio_transfers import pair, day, transfer, buy, balances, snapshot


def remove(app, p, entries, symbol='', **extra):
    client = app.test_client()
    authenticate_client(client, p.uid)
    return client.post('/portfolios/history/remove', data={
        'portfolio_id': str(p.a), 'symbol': symbol, 'entries': entries, **extra,
    }, headers={'X-Requested-With': 'XMLHttpRequest'})


def state(p):
    return (balances(p), current_revision(p.uid), FinancialAudit.query.count(),
            tuple(model.query.count() for model in (Transaction, Dividend, PortfolioTransfer, PortfolioEvent)))


def test_bulk_sale_buy_and_dividend_share_one_receipt_and_retry(app, pair):
    p = pair
    svc = p.svc.transaction_service
    svc.add_symbol(p.a, 'ABC')
    first = svc.add_transaction(p.a, 'Buy', 'ABC', D('10'), D('2.5'), D('.25'), date=day(2))
    sale = svc.add_transaction(p.a, 'Sell', 'ABC', D('15'), D('2.5'), D('.5'), date=day(3))
    div = svc.add_dividend(p.a, 'ABC', D('.001'), day(4))
    entries = f'transaction:{first.id},transaction:{sale.id},dividend:{div.id}'
    assert balances(p)[0] == D('1011.751')
    with app.test_request_context():
        token = issue_mutation_token(p.uid)
    response = remove(app, p, entries, 'ABC', mutation_token=token)
    assert response.status_code == 200 and response.json['success']
    assert balances(p) == (D('1000'), D('0'), D('0'))
    assert p.svc.symbol_repo.get_by_portfolio_and_ticker(p.a, 'ABC')
    assert Transaction.query.count() == Dividend.query.count() == 0
    audit = FinancialAudit.query.filter_by(action='delete').all()
    assert len(audit) == 3
    assert {row.mutation_receipt_id for row in audit} == {current_revision(p.uid)}
    before = state(p)
    assert remove(app, p, entries, 'ABC', mutation_token=token).json == response.json
    assert remove(app, p, 'transaction:1', 'ABC', mutation_token=token).status_code == 409
    assert state(p) == before


def test_partial_removal_replays_cost_basis_fees_and_realized_profit(app, pair):
    p = pair
    svc = p.svc.transaction_service
    svc.add_transaction(p.a, 'Buy', 'BTC', D('10'), D('2.5'), D('.25'), date=day(2))
    extra = buy(p, p.a, '20', 3)
    svc.add_transaction(p.a, 'Sell', 'BTC', D('15'), D('1.5'), D('.12'), date=day(4))
    svc.add_dividend(p.a, 'BTC', D('1.25'), day(5))
    duplicate = svc.add_dividend(p.a, 'BTC', D('.001'), day(5))
    response = remove(app, p, f'transaction:{extra.id},dividend:{duplicate.id}', 'BTC')
    assert response.status_code == 200
    snap = snapshot(p, p.a)
    assert snap.transactions['total_quantity_held'] == D('1')
    assert snap.transactions['position_cost_basis'] == D('10.10')
    assert snap.transactions['released_cost_basis'] == D('15.15')
    assert snap.transactions['realized_trading_pnl'] == D('7.23')
    assert snap.cash_balance == D('998.38')
    assert snap.dividend_income == D('1.25')
    assert snap.metrics['book_value'] == D('1008.48')
    assert_accounting_invariants(snap.transactions, cash=snap.cash_balance,
                                 net_funding=snap.net_contributions, dividend_income=snap.dividend_income,
                                 book_value=snap.metrics['book_value'])


def test_single_entry_uses_the_same_scoped_history_request(app, pair):
    row = transfer(pair, '100.009')
    assert remove(app, pair, f'transfer:{row.id}', portfolio_id=str(pair.b)).json['success']
    assert balances(pair) == (D('1000'), D('0'), D('0'))
    assert PortfolioEvent.query.count() == 1


def test_combined_purchase_removal_cannot_orphan_a_sale_even_if_later_buy_covers_it(app, pair):
    p = pair
    first, second = buy(p, p.a, '5', 2), buy(p, p.a, '5', 2)
    p.svc.transaction_service.add_transaction(p.a, 'Sell', 'BTC', D('5'), D('1'), D('0'), date=day(3))
    buy(p, p.a, '5', 4)
    before = state(p)
    response = remove(app, p, f'transaction:{first.id},transaction:{second.id}', 'BTC')
    assert response.status_code == 400
    assert response.json['errors']['__all__'] == MESSAGES['LATER_SELL_NEEDS_BUY']
    assert state(p) == before


def test_combined_dividend_removal_checks_daily_cash_before_later_deposit(app, pair):
    p = pair
    buy(p, p.a, '1000', 2)
    ids = [p.svc.transaction_service.add_dividend(p.a, 'BTC', D('5'), day(3)).id for _ in range(2)]
    p.svc.portfolio_service.withdraw_funds(p.a, D('5'), date=day(4))
    p.svc.portfolio_service.deposit_funds(p.a, D('15'), date=day(5))
    before = state(p)
    response = remove(app, p, ','.join(f'dividend:{i}' for i in ids), 'BTC')
    assert response.json['errors']['__all__'] == MESSAGES['CASH_ALREADY_SPENT']
    assert state(p) == before


def test_funding_and_transfer_deleted_together_from_source(app, pair):
    p = pair
    event = p.svc.portfolio_event_repo.get_by_portfolio_id(p.a)[0]
    row = transfer(p, '1000')
    assert remove(app, p, f'event:{event.id},transfer:{row.id}').status_code == 200
    assert balances(p) == (D('0'), D('0'), D('0'))
    assert PortfolioEvent.query.count() == PortfolioTransfer.query.count() == 0
    assert FinancialAudit.query.filter_by(mutation_receipt_id=current_revision(p.uid)).count() == 2


def test_multiple_transfers_check_destination_as_one_group(app, pair):
    p = pair
    first, second = transfer(p), transfer(p)
    buy(p, p.b, '100', 3)
    before = state(p)
    response = remove(app, p, f'transfer:{first.id},transfer:{second.id}')
    assert response.json['errors']['__all__'] == MESSAGES['TRANSFER_EXCEEDS_CASH']
    assert state(p) == before


def test_remove_incoming_transfer_and_dependent_withdrawal(app, pair):
    p = pair
    t = transfer(p)
    p.svc.portfolio_service.withdraw_funds(p.b, D('100'), date=day(3))
    event = p.svc.portfolio_event_repo.get_by_portfolio_id(p.b)[0]
    assert remove(app, p, f'transfer:{t.id},event:{event.id}', portfolio_id=str(p.b)).status_code == 200
    assert balances(p) == (D('1000'), D('0'), D('0'))


def test_wrong_owner_portfolio_symbol_or_transfer_cannot_join_batch(app, pair):
    p = pair
    other = User(username='foreign', email='other@example.com', is_verified=True)
    db.session.add(other)
    db.session.commit()
    service = Services(other.id)
    foreign = service.portfolio_service.create_portfolio('Foreign', user_id=other.id)
    service.portfolio_service.deposit_funds(foreign.id, D('9'), date=day(1))
    destination = service.portfolio_service.create_portfolio('Private', user_id=other.id)
    foreign_transfer = service.transfer_service.create(foreign.id, destination.id, D('2'), date=day(2))
    foreign_dividend = service.transaction_service.add_dividend(foreign.id, 'BTC', D('1'), day(2))
    foreign_event = service.portfolio_event_repo.get_by_portfolio_id(foreign.id)[0].id
    own = p.svc.portfolio_event_repo.get_by_portfolio_id(p.a)[0].id
    p.svc.portfolio_service.deposit_funds(p.b, D('100'), date=day(1))
    unrelated = transfer(p, '15', source=p.b, destination=p.c)
    t = buy(p, p.a, '10')
    wrong = buy(p, p.b, '10')
    different = p.svc.transaction_service.add_transaction(p.a, 'Buy', 'ABC', D('4'), D('1'), D('0'), date=day(3))
    before = state(p)
    for items, symbol, pid in [
        (f'event:{own},event:{foreign_event}', '', p.a),
        (f'event:{foreign_event}', '', foreign.id),
        (f'event:{own},transfer:{foreign_transfer.id}', '', p.a),
        (f'transaction:{t.id},dividend:{foreign_dividend.id}', 'BTC', p.a),
        (f'event:{own},transfer:{unrelated.id}', '', p.a),
        (f'transaction:{t.id},transaction:{different.id}', 'BTC', p.a),
        (f'transaction:{t.id},transaction:{wrong.id}', 'BTC', p.a),
    ]:
        response = remove(app, p, items, symbol, portfolio_id=str(pid))
        assert response.status_code == 400 and response.json['errors']['__all__'] == MESSAGES['INVALID_REQUEST']
        assert state(p) == before


@pytest.mark.parametrize('items', ['', 'event:1,event:1', 'event:1,transaction:1', 'unknown:2',
                                   'event:0', 'event:-2', 'event:1,', 'event:9999999999999999999'])
def test_malformed_history_selection_fails_closed(app, pair, items):
    before = state(pair)
    assert remove(app, pair, items).status_code == 400
    assert state(pair) == before


def test_missing_or_stale_intent_rejected(app, pair):
    p = pair
    with app.test_request_context():
        token = issue_mutation_token(p.uid)
    transfer(p)
    before = state(p)
    for intent in ['', token]:
        assert remove(app, p, 'event:1', mutation_token=intent).status_code == 409
    assert state(p) == before


def test_failure_after_first_deletion_rolls_back_everything(app, pair, monkeypatch):
    p = pair
    first, second = transfer(p), transfer(p)
    entries = f'transfer:{first.id},transfer:{second.id}'
    before = state(p)
    original = p.svc.transfer_repo.__class__.delete

    def interrupted(repo, row):
        original(repo, row)
        db.session.flush()
        raise RuntimeError('Simulated write failure')

    monkeypatch.setattr(type(p.svc.transfer_repo), 'delete', interrupted)
    response = remove(app, p, entries)
    assert not response.json['success']
    assert 'Simulated' not in response.get_data(as_text=True)
    assert state(p) == before
