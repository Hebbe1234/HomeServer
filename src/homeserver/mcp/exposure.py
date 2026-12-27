"""Exposure ledger: a sensitivity tag per MCP tool and a metadata-only row per tool call.

Only the tool, the token name, counts, sizes, timing and a hash of the arguments are kept:
never an argument value and never any part of the result.
"""

import hashlib
import json
from typing import Any, Final, Literal, NamedTuple

Sensitivity = Literal["public", "personal", "financial", "health"]


class ToolTag(NamedTuple):
    sensitivity: Sensitivity
    sources: tuple[str, ...]


UNTAGGED: Final = "untagged"

# Every registered MCP tool needs an entry (a unit test fails otherwise). The level is the most
# sensitive thing the tool can return; `sources` are the hub sources it reads.
TOOL_TAGS: Final[dict[str, ToolTag]] = {
    "get_weather": ToolTag("public", ("weather",)),
    "get_forecast_skill": ToolTag("public", ("weather",)),
    "get_weather_unusual": ToolTag("public", ("weather", "climate")),
    "source_status": ToolTag("public", ()),
    "get_data_gaps": ToolTag("public", ()),
    "get_pencilled": ToolTag("personal", ("gcal",)),
    "get_moot": ToolTag("personal", ("todoist", "gcal", "library", "letterboxd")),
    "get_stockpile": ToolTag("personal", ("weather_forecast", "gcal", "letterboxd", "arr")),
    "get_sealed": ToolTag("personal", ("gcal", "whats_on")),
    "get_fresh_start": ToolTag("personal", ("gcal", "todoist")),
    "get_gap_reads": ToolTag("personal", ("gcal", "instapaper")),
    "list_tasks": ToolTag("personal", ("todoist",)),
    "get_task_history": ToolTag("personal", ("todoist",)),
    "get_task_graveyard": ToolTag("personal", ("todoist",)),
    "get_overdue_rhythms": ToolTag("personal", ("todoist",)),
    "get_circle": ToolTag("personal", ("gcal",)),
    "get_person": ToolTag("personal", ("gcal",)),
    "get_daily_brief": ToolTag("personal", ("todoist", "gcal", "weather")),
    "get_weekly_review": ToolTag("health", ("gcal", "garmin", "todoist")),
    "get_light": ToolTag("public", ("weather",)),
    "get_pocket": ToolTag("personal", ("library", "weather", "todoist", "gcal")),
    "log_papercut": ToolTag("personal", ()),
    "get_nature": ToolTag("public", ("nature",)),
    "get_folketing": ToolTag("public", ("folketing",)),
    "get_errata": ToolTag("personal", ()),
    "get_almanac": ToolTag("personal", ()),
    "get_dead_series": ToolTag("personal", ("gcal",)),
    "get_novelty": ToolTag("personal", ()),
    "get_edition": ToolTag("public", ("edition",)),
    "get_breaking_news": ToolTag("public", ("news",)),
    "add_wish": ToolTag("financial", ()),
    "answer_wish": ToolTag("financial", ()),
    "list_wishes": ToolTag("financial", ()),
    "get_worth_it": ToolTag("financial", ()),
    "get_facts": ToolTag("personal", ()),
    "get_wish_log": ToolTag("personal", ()),
    "get_pruning_review": ToolTag("personal", ()),
    "search_backlog": ToolTag("personal", ("github",)),
    "get_reentry": ToolTag("personal", ("todoist", "gcal")),
    "get_quest": ToolTag("personal", ()),
    "get_week_margin": ToolTag("personal", ("gcal", "todoist")),
    "get_revealed_priorities": ToolTag("personal", ("gcal", "todoist")),
    "get_event_dossier": ToolTag("personal", ("gcal",)),
    "get_horizon": ToolTag("personal", ("gcal",)),
    "get_night_shift": ToolTag("personal", ()),
    "get_fjord": ToolTag("public", ("fjord",)),
    "get_line_quality": ToolTag("personal", ("line",)),
    "get_meter": ToolTag("personal", ("meter",)),
    "get_ark_link": ToolTag("public", ()),
    "search": ToolTag("personal", ("todoist", "gcal", "letterboxd", "instapaper")),
    "get_sky_tonight": ToolTag("public", ()),
    "get_timeline": ToolTag("personal", ("gcal", "todoist", "weather")),
    "find_days": ToolTag("personal", ("gcal",)),
    "get_library": ToolTag("personal", ("library",)),
    "list_events": ToolTag("personal", ("gcal",)),
    "get_electricity_prices": ToolTag("public", ("electricity",)),
    "list_films": ToolTag("personal", ("letterboxd", "jellyfin")),
    "get_film_night": ToolTag("personal", ("letterboxd", "jellyfin", "streaming")),
    "get_arr_shelf": ToolTag("personal", ("arr",)),
    "get_shelf_trim": ToolTag("personal", ("arr", "jellyfin", "letterboxd")),
    "get_tap_events": ToolTag("personal", ()),
    "get_contrarian_pick": ToolTag("personal", ("letterboxd", "jellyfin", "streaming")),
    "get_network_overview": ToolTag("personal", ("network",)),
    "get_indoor_streak": ToolTag("personal", ("network",)),
    "get_whats_on": ToolTag("public", ("whats_on",)),
    "get_reading_list": ToolTag("personal", ("instapaper", "storygraph")),
    "what_next": ToolTag("personal", ("todoist", "gcal")),
    "get_dev_activity": ToolTag("personal", ("github",)),
    "get_ship_clock": ToolTag("personal", ("github",)),
    "get_unblock": ToolTag("personal", ("github",)),
    "get_dark_launches": ToolTag("public", ("dark_launches",)),
    "get_shipped": ToolTag("personal", ("github",)),
    "get_agent_yield": ToolTag("personal", ("agent_runs", "claude_usage", "github")),
    "get_taste": ToolTag("personal", ("github",)),
    "get_claude_usage": ToolTag("personal", ("claude_usage",)),
    "get_sleep": ToolTag("health", ("garmin",)),
    "get_checkins": ToolTag("health", ("checkin",)),
    "get_budget_summary": ToolTag("financial", ("ynab",)),
    "get_lumps": ToolTag("financial", ("ynab",)),
    "get_personal_inflation": ToolTag("financial", ("ynab", "inflation")),
    "get_subscriptions": ToolTag(
        "financial", ("ynab", "jellyfin", "letterboxd", "instapaper", "library")
    ),
    "get_day_kinds": ToolTag("public", ()),
    "get_bridge_days": ToolTag("public", ()),
    "get_commute": ToolTag("personal", ("commute",)),
    "get_commute_causes": ToolTag("personal", ("commute",)),
    "get_server_health_status": ToolTag("public", ("server",)),
    "get_squeeze": ToolTag("public", ("squeeze",)),
    "get_runway": ToolTag("public", ("runway",)),
    "get_box_pet": ToolTag("public", ("server",)),
    "get_standing_orders": ToolTag("personal", ()),
    "get_company": ToolTag("personal", ("network", "gcal")),
    "get_data_diet": ToolTag("public", ("data_diet",)),
    "get_today": ToolTag("personal", ("todoist", "gcal", "weather")),
    "upcoming_birthdays": ToolTag("personal", ()),
    "add_birthday": ToolTag("personal", ()),
    "add_gift_idea": ToolTag("personal", ()),
    "get_goal_progress": ToolTag("personal", ()),
    "add_goal": ToolTag("personal", ()),
    "add_goal_entry": ToolTag("personal", ()),
    "list_tripwires": ToolTag("personal", ()),
    "add_tripwire": ToolTag("personal", ()),
    "cancel_tripwire": ToolTag("personal", ()),
    "get_meal_plan": ToolTag("personal", ()),
    "add_recipe": ToolTag("personal", ()),
    "plan_meal": ToolTag("personal", ()),
    "push_grocery_list": ToolTag("personal", ("todoist",)),
}


# The hub:// resources (#1565). A resource read is logged like a tool call with the URI as `tool`.
RESOURCE_TAGS: Final[dict[str, ToolTag]] = {
    "hub://today": ToolTag("personal", ("todoist", "gcal", "weather")),
    "hub://week": ToolTag("health", ("gcal", "garmin", "todoist")),
    "hub://rules": ToolTag("personal", ()),
}


def tag_for(tool: str) -> ToolTag:
    found = TOOL_TAGS.get(tool) or RESOURCE_TAGS.get(tool)
    return found if found is not None else ToolTag(UNTAGGED, ())  # type: ignore[arg-type]


def args_hash(arguments: dict[str, Any]) -> str:
    """SHA-256 of the canonical JSON of the arguments: never the values themselves."""
    canon = json.dumps(arguments, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()


def count_rows(structured: Any) -> int:
    """Rows in a result: list length, or the summed list lengths of a dict, else 1."""
    if structured is None:
        return 0
    if isinstance(structured, dict) and "result" in structured and len(structured) == 1:
        structured = structured["result"]  # the SDK wraps non-object results
    if isinstance(structured, list):
        return len(structured)
    if isinstance(structured, dict):
        lists = [len(v) for v in structured.values() if isinstance(v, list)]
        return sum(lists) if lists else 1
    return 1
