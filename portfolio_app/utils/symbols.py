"""Shared asset identity for new inputs, historical replay and SQLite lookups."""


def normalize_symbol(symbol) -> str:
    return '' if symbol is None else str(symbol).strip().upper()
