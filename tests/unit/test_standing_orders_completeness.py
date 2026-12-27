"""A table with a timer-like column must feed a registered standing-orders provider or be
allow-listed with a reason (same spirit as test_replayable_registry)."""

from homeserver.standing_orders import (
    TIMER_COLUMNS,
    TIMER_TABLE_ALLOWLIST,
    TIMER_TABLE_PROVIDERS,
    registered_kinds,
)
from homeserver.store.models import Base


def timer_tables() -> set[str]:
    return {
        t.name
        for t in Base.metadata.sorted_tables
        if any(c.name in TIMER_COLUMNS for c in t.columns)
    }


def test_every_timer_table_has_a_provider_or_a_reason() -> None:
    covered = set(TIMER_TABLE_PROVIDERS) | set(TIMER_TABLE_ALLOWLIST)
    missing = timer_tables() - covered
    assert not missing, (
        f"tables with a timer column ({', '.join(TIMER_COLUMNS)}) need a standing-orders "
        f"provider (TIMER_TABLE_PROVIDERS) or an allow-list reason (TIMER_TABLE_ALLOWLIST): "
        f"{sorted(missing)}"
    )


def test_registered_providers_exist_and_reasons_are_given() -> None:
    assert set(TIMER_TABLE_PROVIDERS.values()) <= set(registered_kinds())
    assert all(reason.strip() for reason in TIMER_TABLE_ALLOWLIST.values())
    assert not set(TIMER_TABLE_PROVIDERS) & set(TIMER_TABLE_ALLOWLIST)
    assert (set(TIMER_TABLE_PROVIDERS) | set(TIMER_TABLE_ALLOWLIST)) <= timer_tables()
