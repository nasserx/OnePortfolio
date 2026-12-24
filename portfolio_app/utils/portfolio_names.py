"""Shared name rules for portfolio forms and financial mutations."""

from portfolio_app.utils.messages import MESSAGES


def portfolio_name_key(name: str) -> str:
    return name.strip().casefold()


def validate_portfolio_name(name, existing_names) -> str:
    """Compare within one owner without changing user-visible casing."""
    name = name.strip() if isinstance(name, str) else ''
    if not name:
        raise ValueError(MESSAGES['FIELD_REQUIRED'])
    if len(name) > 20:
        raise ValueError(MESSAGES['NAME_TOO_LONG'])
    key = portfolio_name_key(name)
    if any(portfolio_name_key(existing) == key for existing in existing_names):
        raise ValueError(MESSAGES['PORTFOLIO_NAME_TAKEN'])
    return name
