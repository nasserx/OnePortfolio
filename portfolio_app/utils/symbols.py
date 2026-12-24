"""Shared asset identity for new inputs, historical replay and SQLite lookups."""

import re

from portfolio_app.utils.messages import MESSAGES

SYMBOL_MAX_LENGTH = 20
_SYMBOL_PATTERN = re.compile(r'[A-Z0-9][A-Z0-9._-]*')


def normalize_symbol(symbol) -> str:
    return '' if symbol is None else str(symbol).strip().upper()


def validate_symbol(symbol, *, current_symbol=None, exists=None) -> str:
    """Validate new identities after uppercasing, never truncate a legacy key."""
    normalized = normalize_symbol(symbol)
    if not normalized:
        raise ValueError(MESSAGES['SYMBOL_REQUIRED'])
    if len(normalized) <= SYMBOL_MAX_LENGTH and _SYMBOL_PATTERN.fullmatch(normalized):
        return normalized
    # Only consult the scoped history for nonstandard symbols. Editing a
    # trade can retain its own original key, never borrow another legacy key.
    if normalized == normalize_symbol(current_symbol) or (exists and exists(normalized)):
        return normalized
    error = 'SYMBOL_TOO_LONG' if len(normalized) > SYMBOL_MAX_LENGTH else 'INVALID_SYMBOL'
    raise ValueError(MESSAGES[error])
