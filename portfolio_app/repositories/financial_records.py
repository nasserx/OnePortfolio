"""Owner-scoped report inputs, held only for the duration of a read."""

from dataclasses import dataclass, field

from portfolio_app import db
from portfolio_app.models import Dividend, PortfolioEvent, PortfolioTransfer, Symbol, Transaction
from portfolio_app.repositories import (
    DividendRepository, PortfolioEventRepository, SymbolRepository, TransactionRepository,
)
from portfolio_app.repositories.portfolio_transfer_repository import PortfolioTransferRepository
from portfolio_app.utils.symbols import normalize_symbol


# Transfers bind the IDs twice, plus two owner parameters. Stay under the
# 999-variable limit of older supported SQLite versions.
PORTFOLIO_BATCH_SIZE = 400


@dataclass
class PortfolioRecords:
    events: list = field(default_factory=list)
    transfers: list = field(default_factory=list)
    trades: list = field(default_factory=list)
    trades_by_symbol: dict = field(default_factory=dict)
    dividends: list = field(default_factory=list)
    trackers: dict = field(default_factory=dict)


def load_portfolio_records(portfolio_ids, *, user_id, include_trackers=False):
    """Load each record type separately to avoid multiplying joined histories."""
    records = {pid: PortfolioRecords() for pid in portfolio_ids}
    ids = list(records)
    trades = TransactionRepository(Transaction, db, user_id)
    events = PortfolioEventRepository(PortfolioEvent, db, user_id)
    dividends = DividendRepository(Dividend, db, user_id)
    transfers = PortfolioTransferRepository(PortfolioTransfer, db, user_id)
    symbols = SymbolRepository(Symbol, db, user_id)

    for start in range(0, len(ids), PORTFOLIO_BATCH_SIZE):
        batch = ids[start:start + PORTFOLIO_BATCH_SIZE]
        for row in trades.get_by_portfolio_ids(batch):
            group = records[row.portfolio_id]
            group.trades.append(row)
            symbol = normalize_symbol(row.symbol)
            if symbol:
                group.trades_by_symbol.setdefault(symbol, []).append(row)
        for row in events.get_by_portfolio_ids(batch):
            records[row.portfolio_id].events.append(row)
        for row in dividends.get_by_portfolio_ids(batch):
            records[row.portfolio_id].dividends.append(row)
        # A transfer crossing batches is fetched in each. Attach it only to
        # endpoints in the current batch, including for filtered reports.
        endpoints = set(batch)
        for row in transfers.get_by_portfolio_ids(batch):
            for pid in (row.source_portfolio_id, row.destination_portfolio_id):
                if pid in endpoints:
                    records[pid].transfers.append(row)
        if include_trackers:
            for row in symbols.get_by_portfolio_ids(batch):
                symbol = normalize_symbol(row.symbol)
                if symbol:
                    records[row.portfolio_id].trackers[symbol] = row.id
    return records
