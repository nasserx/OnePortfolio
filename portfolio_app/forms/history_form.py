"""Strict, typed selection from a single rendered history table."""

import re

from portfolio_app.forms.base_form import BaseForm
from portfolio_app.utils.messages import MESSAGES


class HistoryRemovalForm(BaseForm):
    def validate(self):
        for field in ('portfolio_id', 'symbol', 'entries'):
            if len(self.data.getlist(field)) != 1:
                return self._invalid()
        portfolio_id = self.data['portfolio_id']
        symbol = self.data['symbol']
        if not self._valid_id(portfolio_id) or (symbol and not symbol.strip()):
            return self._invalid()
        allowed = ('transaction', 'dividend') if symbol else ('event', 'transfer')
        selected = set()
        for token in self.data['entries'].split(','):
            kind, _, identifier = token.partition(':')
            if kind not in allowed or not self._valid_id(identifier):
                return self._invalid()
            key = (kind, int(identifier))
            if key in selected:
                return self._invalid()
            selected.add(key)
        self.cleaned_data.update(portfolio_id=int(portfolio_id), symbol=symbol, selected=selected)
        return True

    @staticmethod
    def _valid_id(value):
        return bool(re.fullmatch(r'[1-9][0-9]{0,18}', value)) and int(value) <= 2**63 - 1

    def _invalid(self):
        self.errors['__all__'] = MESSAGES['INVALID_REQUEST']
        return False
