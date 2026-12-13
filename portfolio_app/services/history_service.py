"""One prospective history, one mutation receipt and no partial removals."""

from collections import defaultdict

from portfolio_app.services.cash_account import CashAccount
from portfolio_app.services.mutation import financial_mutation
from portfolio_app.services.transaction_service import validate_quantity_walk
from portfolio_app.utils.messages import MESSAGES


class HistoryService:
    def __init__(self, portfolio_repo, event_repo, transfer_repo, transaction_repo, dividend_repo):
        self.portfolio_repo = portfolio_repo
        self.event_repo = event_repo
        self.transfer_repo = transfer_repo
        self.transaction_repo = transaction_repo
        self.dividend_repo = dividend_repo
        self.cash_account = CashAccount(portfolio_repo)

    @financial_mutation
    def remove(self, portfolio_id, symbol, selected):
        """Resolve typed IDs only inside the requested, owner-scoped history."""
        if (self.portfolio_repo.user_id is None or not selected
                or not self.portfolio_repo.get_by_id(portfolio_id)):
            raise ValueError(MESSAGES['INVALID_REQUEST'])

        if symbol:
            trades = self.transaction_repo.get_by_symbol(portfolio_id, symbol)
            sources = (
                ('transaction', self.transaction_repo, trades),
                ('dividend', self.dividend_repo, self.dividend_repo.get_by_symbol(portfolio_id, symbol)),
            )
        else:
            sources = (
                ('event', self.event_repo, self.event_repo.get_by_portfolio_id(portfolio_id)),
                ('transfer', self.transfer_repo, self.transfer_repo.get_by_portfolio_ids([portfolio_id])),
            )

        removals = []
        affected = defaultdict(list)
        for kind, repo, rows in sources:
            for row in rows:
                if (kind, row.id) not in selected:
                    continue
                removals.append((repo, row))
                if kind == 'transfer':
                    affected[row.source_portfolio_id].append(row)
                    affected[row.destination_portfolio_id].append(row)
                else:
                    affected[portfolio_id].append(row)

        if len(removals) != len(selected):
            raise ValueError(MESSAGES['INVALID_REQUEST'])

        if symbol and any(kind == 'transaction' for kind, _ in selected):
            validate_quantity_walk([
                (row.date, row.id, row.transaction_type, row.quantity)
                for row in trades if ('transaction', row.id) not in selected
            ])

        # A transfer is one persisted record, with cash effects on two ledgers.
        # Check every final daily path before marking even one record deleted.
        for pid, rows in affected.items():
            self.cash_account.validate(
                pid, remove=rows,
                message=MESSAGES['TRANSFER_EXCEEDS_CASH'] if pid != portfolio_id else None,
            )
        for repo, row in removals:
            repo.delete(row)
        return len(removals)
