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
