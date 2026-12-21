"""Who is making a request. Accounts are optional: with them switched off every request belongs to the
single local workspace (owner None)."""
from __future__ import annotations


def current_owner() -> int | None:
    return None
