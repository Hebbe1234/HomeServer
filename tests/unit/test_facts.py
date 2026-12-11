from homeserver.core.config import Settings
from homeserver.facts import FACTS, FACTS_BY_KEY, Where, covered_settings


def personal_fields() -> set[str]:
    return {
        name
        for name, info in Settings.model_fields.items()
        if isinstance(info.json_schema_extra, dict) and info.json_schema_extra.get("personal")
    }


def test_every_personal_setting_has_a_fact() -> None:
    missing = personal_fields() - covered_settings()
    assert not missing, (
        f"Personal settings without an entry in homeserver/facts.py: {sorted(missing)}. "
        "Add them to a Fact (or drop personal=True)."
    )


def test_fact_settings_exist_and_are_marked_personal() -> None:
    unknown = covered_settings() - set(Settings.model_fields)
    assert not unknown, f"facts.py lists unknown settings: {sorted(unknown)}"
    unmarked = covered_settings() - personal_fields()
    assert not unmarked, (
        f"Settings in facts.py not marked personal in config.py: {sorted(unmarked)}"
    )


def test_registry_shape() -> None:
    assert len(FACTS_BY_KEY) == len(FACTS), "duplicate fact keys"
    for fact in FACTS:
        assert fact.label and fact.dependents
        assert 0 < fact.review_interval_days <= 730, fact.key
        assert (fact.where == Where.ENV) == bool(fact.settings), fact.key
        if fact.where != Where.ENV:
            assert fact.where_detail, fact.key


def test_required_facts_present() -> None:
    required = {
        "home_location", "timezone", "work_days_hours", "commute_route", "bin_schedule",
        "sleep_window", "todoist_hidden_label", "price_thresholds", "birthday_people",
        "day_off_holidays",
    }  # fmt: skip
    assert required <= set(FACTS_BY_KEY)


def test_facts_status_never_confirmed_is_due_and_first() -> None:
    from datetime import UTC, datetime, timedelta

    from homeserver.facts import facts_status

    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    interval = FACTS_BY_KEY["timezone"].review_interval_days
    out = facts_status(
        {
            "timezone": now - timedelta(days=interval - 1),  # fresh
            "home_location": now - timedelta(days=interval + 10),  # overdue by 10 days
        },
        now,
    )
    assert len(out) == len(FACTS)
    by_key = {f["key"]: f for f in out}
    assert by_key["bin_schedule"]["due"] is True
    assert by_key["bin_schedule"]["last_confirmed_at"] is None
    assert by_key["bin_schedule"]["due_at"] is None
    assert by_key["timezone"]["due"] is False
    assert by_key["timezone"]["due_at"] == (now + timedelta(days=1)).isoformat()
    assert by_key["home_location"]["due"] is True
    assert by_key["home_location"]["dependents"] == list(FACTS_BY_KEY["home_location"].dependents)
    flags = [f["due"] for f in out]
    assert flags == sorted(flags, reverse=True)  # due first
    never = [f["key"] for f in out if f["last_confirmed_at"] is None]
    assert [f["key"] for f in out][: len(never)] == never  # never-confirmed lead
    assert out[-1]["key"] == "timezone"


def test_facts_status_due_exactly_at_interval() -> None:
    from datetime import UTC, datetime, timedelta

    from homeserver.facts import facts_status

    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    interval = FACTS_BY_KEY["timezone"].review_interval_days
    out = {f["key"]: f for f in facts_status({"timezone": now - timedelta(days=interval)}, now)}
    assert out["timezone"]["due"] is True
