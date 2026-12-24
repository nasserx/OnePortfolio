"""Portfolio repository for database operations on Portfolio model."""

from typing import Optional, List
from sqlalchemy import func, or_
from portfolio_app.repositories.base import BaseRepository
from portfolio_app.models import Dividend, Symbol, Transaction
from portfolio_app.models.portfolio import Portfolio


class PortfolioRepository(BaseRepository[Portfolio]):
    """Repository for Portfolio model — all queries are scoped to a single user."""

    def __init__(self, model, db, user_id: Optional[int] = None):
        super().__init__(model, db)
        self._user_id = user_id

    @property
    def user_id(self) -> Optional[int]:
        """The user this repository is scoped to. Exposed so callers
        (services, calculators) can pass it through the calculator
        layer for defence-in-depth filtering."""
        return self._user_id

    def _base_query(self):
        q = self.model.query
        if self._user_id is not None:
            q = q.filter_by(user_id=self._user_id)
        return q

    def get_all(self) -> List[Portfolio]:
        return self._base_query().all()

    def get_by_id(self, id: int) -> Optional[Portfolio]:
        return self._base_query().filter_by(id=id).first()

    def get_by_name(self, name: str) -> Optional[Portfolio]:
        return self._base_query().filter_by(name=name).first()

    def has_asset(self, portfolio_id: int, normalized_symbol: str) -> bool:
        """Match any source of a holding without loading the financial history."""
        if self.user_id is None:
            return False
        matches = [
            model.query.filter(
                model.portfolio_id == Portfolio.id,
                func.op_symbol(model.symbol) == normalized_symbol,
            ).exists()
            for model in (Symbol, Transaction, Dividend)
        ]
        return self._base_query().filter(Portfolio.id == portfolio_id, or_(*matches)).first() is not None

    def get_existing_names(self, *, owner_id: Optional[int] = None, exclude_id: Optional[int] = None) -> List[str]:
        query = self._base_query()
        if owner_id is not None and owner_id != self.user_id:
            query = query.filter_by(user_id=owner_id)
        if exclude_id is not None:
            query = query.filter(self.model.id != exclude_id)
        return [row.name for row in query.with_entities(self.model.name)]
