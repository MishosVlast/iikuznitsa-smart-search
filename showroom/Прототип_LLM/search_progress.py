"""Request-local offers which already passed every active catalogue constraint."""
from contextvars import ContextVar

active=ContextVar("verified_search_cards",default=None)


def remember(card):
    saved=active.get()
    if saved is not None and len(saved)<4:
        saved.setdefault(card['id'],card)
