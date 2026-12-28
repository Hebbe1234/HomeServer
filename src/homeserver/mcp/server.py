import asyncio
import datetime
import logging
import re
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Literal
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import CallToolResult, InputRequiredResult, ToolAnnotations
from starlette.applications import Starlette

from homeserver.almanac import load_almanac
from homeserver.api.agent_yield import AgentYieldResponse
from homeserver.api.almanac import MAX_DAYS as ALMANAC_MAX_DAYS
from homeserver.api.almanac import AlmanacOut, build_almanac
from homeserver.api.ark import ArkLinkOut, build_ark_link
from homeserver.api.arr import ArrShelf
from homeserver.api.bridge_days import build_bridge_days
from homeserver.api.brief import build_brief
from homeserver.api.budget import Budget, Lumps
from homeserver.api.checkin import Checkins
from homeserver.api.circle import circle_body
from homeserver.api.claude_usage import ClaudeUsage
from homeserver.api.commute import CauseOut, Commute, commute_causes
from homeserver.api.company import CompanyOut, build_company
from homeserver.api.contrarian import ContrarianPickOut
from homeserver.api.cooling_off import UnknownWish, WishIn, build_wishes_out
from homeserver.api.cooling_off import add_wish as add_cooling_wish
from homeserver.api.cooling_off import answer_wish as answer_cooling_wish
from homeserver.api.dark_launches import DarkLaunchesOut, build_dark_launches
from homeserver.api.day_kinds import build_day_kinds
from homeserver.api.detour import build_detours
from homeserver.api.dev_activity import DevActivity
from homeserver.api.edition import build_edition_out
from homeserver.api.errata import ErrataOut, build_errata
from homeserver.api.events import EventList, EventOut, build_dossier_body
from homeserver.api.facts import build_facts
from homeserver.api.film_night import FilmNight
from homeserver.api.films import Films
from homeserver.api.fjord import FjordOut, build_fjord
from homeserver.api.folketing import FolketingOut, build_folketing
from homeserver.api.fresh_start import fresh_start_body
from homeserver.api.gap_reads import GapReadOut
from homeserver.api.garmin_sleep import SleepOut
from homeserver.api.goals import GoalProgressOut
from homeserver.api.horizon import build_horizon_body
from homeserver.api.inflation import Inflation
from homeserver.api.library import LibraryStatus
from homeserver.api.light import LightOut, build_light
from homeserver.api.line import LineOut, build_line
from homeserver.api.meals import IngredientModel, PlanOut, RecipeIn, RecipeOut
from homeserver.api.meter import MeterOut, build_meter
from homeserver.api.moot import moot_body
from homeserver.api.nature import NatureOut, build_nature
from homeserver.api.network import NetworkAggregates
from homeserver.api.night_shift import build_night_shift
from homeserver.api.novelty import NoveltyOut, build_novelty_out
from homeserver.api.papercuts import PapercutIn, PapercutOut
from homeserver.api.papercuts import log_papercut as log_papercut_row
from homeserver.api.pencilled import PencilledOut
from homeserver.api.people import card_body
from homeserver.api.pet import PetOut, build_pet_out
from homeserver.api.pocket import PocketOut, build_pocket
from homeserver.api.presence import IndoorStreakOut
from homeserver.api.prices import Prices
from homeserver.api.quest import build_quest
from homeserver.api.reading_list import ReadingList
from homeserver.api.reentry import ReentryOut, build_reentry
from homeserver.api.rhythms import overdue_body
from homeserver.api.sealed import sealed_body
from homeserver.api.search import build_search
from homeserver.api.server_health import DataDietOut, RunwayItemOut, ServerHealth
from homeserver.api.shelf_trim import ShelfTrimOut
from homeserver.api.ship_clock import ShipClockOut
from homeserver.api.shipped import WEEK_PATTERN, ShippedOut
from homeserver.api.sky import build_sky_tonight
from homeserver.api.sources import build_gaps_body, build_source_statuses
from homeserver.api.squeeze import build_squeeze
from homeserver.api.standing_orders import StandingOrdersOut, build_standing_orders_out
from homeserver.api.stockpile import stockpile_body
from homeserver.api.streaming import StreamingNow
from homeserver.api.subscriptions import Subscriptions
from homeserver.api.tasks import DayHistory, TaskList, TaskOut, graveyard_body
from homeserver.api.taste import get_taste
from homeserver.api.timeline import FIND_DAYS_GUIDANCE, build_find_days, build_timeline
from homeserver.api.timeline import GUIDANCE as TIMELINE_GUIDANCE
from homeserver.api.today import Today
from homeserver.api.tripwires import TripwireOut
from homeserver.api.unblock import load_unblock, read_busy, sunday_unblock_line
from homeserver.api.weather import CurrentWeather, ForecastSkillOut, UnusualDayOut
from homeserver.api.week_margin import build_week_margin
from homeserver.api.weekly_review import GUIDANCE, build_weekly_review
from homeserver.api.what_next import build_what_next
from homeserver.api.whats_on import WhatsOn, check_kind
from homeserver.api.wish_log import build_wish_log_out
from homeserver.api.worth_it import build_worth_it
from homeserver.backlog import backlog_search_out
from homeserver.circle import circle_notes as compute_circle_notes
from homeserver.circle import get_circle as compute_circle
from homeserver.contrarian_job import current_pick as _current_pick
from homeserver.cooling_off import AlreadyDecided
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.data_diet import get_data_diet as load_data_diet
from homeserver.dead_series_admin import pending as pending_dead_series
from homeserver.errand_walk import get_errand_walk_text
from homeserver.forecast_skill import get_forecast_skill as compute_forecast_skill
from homeserver.fresh_start_state import current_offer as _current_offer
from homeserver.gapreads import get_gap_reads as _get_gap_reads
from homeserver.mcp.exposure import args_hash, count_rows, tag_for
from homeserver.meals.grocery import (
    GroceryNotConfigured,
    current_week,
    item_text,
    push_grocery,
    week_items,
    week_range,
)
from homeserver.meals.repo import Ingredient, MealsRepo, UnknownRecipeError
from homeserver.moot_state import get_open as _get_moot
from homeserver.normals import MAX_DAYS
from homeserver.normals import get_unusual as compute_unusual
from homeserver.pencilled import get_pencilled as _get_pencilled
from homeserver.person_card import find_person, guests_present, person_card
from homeserver.presence import IndoorStreak
from homeserver.presence import get_indoor_streak as compute_indoor_streak
from homeserver.priorities import Rulebook
from homeserver.priorities_mirror import build_priorities_mirror, parse_month
from homeserver.pruning import build_pruning_review
from homeserver.queries import (
    get_agent_yield,
    get_budget_summary,
    get_checkins,
    get_claude_usage,
    get_commute,
    get_completion_history,
    get_current_weather,
    get_day,
    get_dev_activity,
    get_films,
    get_goal_progress,
    get_library,
    get_lumps,
    get_personal_inflation,
    get_prices,
    get_server_health,
    get_ship_clock,
    get_sleep,
    get_subscriptions,
    get_task_drift,
    get_tasks,
    get_taste_profile,
    list_events,
    list_network_devices,
    network_summary,
    upcoming_birthdays,
)
from homeserver.queries import (
    get_arr_shelf as _get_arr_shelf,
)
from homeserver.queries import get_breaking_news as get_breaking_news_query
from homeserver.queries import (
    get_film_night as _get_film_night,
)
from homeserver.queries import (
    get_reading_list as _get_reading_list,
)
from homeserver.queries import (
    get_shelf_trim as _get_shelf_trim,
)
from homeserver.queries import (
    get_streaming_now as _get_streaming_now,
)
from homeserver.queries import (
    get_whats_on as _get_whats_on,
)
from homeserver.rhythms import get_overdue_rhythms as compute_overdue_rhythms
from homeserver.rhythms import rhythm_notes as compute_rhythm_notes
from homeserver.runway import runway
from homeserver.sealed_state import get_sealed as _get_sealed
from homeserver.shipped_job import load_shipped
from homeserver.slow_drives_job import get_commute_causes
from homeserver.sources.base import Source
from homeserver.sources.todoist.client import TodoistWriteError
from homeserver.store.repo import Person, Repository
from homeserver.tap import TapEvent, TapRepo, TapTag
from homeserver.tripwires import PredicateError, create_tripwire, vocabulary

READ_ONLY = ToolAnnotations(read_only_hint=True)
# Additive writes: they create rows and never delete or overwrite anything.
ADDITIVE_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False)


def _match_person(people: list[Person], query: str) -> Person:
    """The one person whose name equals (else contains) `query`, ignoring case; or ToolError."""
    needle = query.strip().casefold()
    exact = [p for p in people if p.name.casefold() == needle]
    found = exact or [p for p in people if needle and needle in p.name.casefold()]
    if len(found) == 1:
        return found[0]
    names = ", ".join(sorted(p.name for p in (found or people))) or "(nobody stored yet)"
    if found:
        raise ToolError(f"{query!r} matches several people, use the full name: {names}")
    raise ToolError(f"no person named {query!r}; known people: {names}")


@dataclass(frozen=True)
class McpDeps:
    settings: Settings
    clock: Clock
    sources: Callable[[], list[Source]]
    open_repo: Callable[[], AbstractContextManager[Repository]]
    # The priorities rulebook (None = feature off); looked up at call time.
    rulebook: Callable[[], Rulebook | None] = lambda: None


log = logging.getLogger(__name__)


class LedgerMCPServer(MCPServer):
    """MCPServer that writes exactly one exposure-ledger row per registered-tool call."""

    def __init__(self, name: str, deps: McpDeps) -> None:
        super().__init__(name)
        self._ledger_deps = deps

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Any = None
    ) -> CallToolResult | InputRequiredResult:
        if self._tool_manager.get_tool(name) is None:
            return await super().call_tool(name, arguments, context)
        started = time.monotonic()
        ok = False
        result: Any = None
        try:
            result = await super().call_tool(name, arguments, context)
            ok = not getattr(result, "is_error", False)
            return result  # type: ignore[no-any-return]
        finally:
            elapsed = int((time.monotonic() - started) * 1000)
            await self._record(name, arguments, context, result, ok, elapsed)

    async def read_resource(self, uri: Any, context: Any = None) -> Any:
        """Read a resource and write one exposure-ledger row, the URI standing in for the tool."""
        started = time.monotonic()
        ok = False
        contents: Any = None
        try:
            contents = await super().read_resource(uri, context)
            ok = True
            return contents
        finally:
            elapsed = int((time.monotonic() - started) * 1000)
            size = 0
            if isinstance(contents, list):
                size = sum(len(str(getattr(c, "content", "")).encode()) for c in contents)
            await self._record(
                str(uri), {}, context, None, ok, elapsed, rows=1 if ok else 0, size=size
            )

    async def _record(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Any,
        result: Any,
        ok: bool,
        ms: int,
        rows: int | None = None,
        size: int | None = None,
    ) -> None:
        """Never raises: a ledger failure must not break the tool call."""
        try:
            tag = tag_for(name)
            request = getattr(getattr(context, "request_context", None), "request", None)
            principal = getattr(request, "scope", {}).get("homeserver_principal")
            if size is None:
                size = 0
                if result is not None:
                    size = len(result.model_dump_json(by_alias=True, exclude_none=True).encode())
            if rows is None:
                rows = count_rows(getattr(result, "structured_content", None))
            at = self._ledger_deps.clock.now()
            fields = {
                "principal_kind": principal.kind if principal is not None else "unknown",
                "token_name": principal.name if principal is not None else "unknown",
                "tool": name,
                "sensitivity": tag.sensitivity,
                "sources": list(tag.sources),
                "rows": rows,
                "size": size,
                "duration_ms": ms,
                "args_hash": args_hash(arguments),
                "ok": ok,
            }

            def save() -> None:
                with self._ledger_deps.open_repo() as repo:
                    repo.record_mcp_call(at, **fields)  # type: ignore[arg-type]
                    repo.session.commit()

            await asyncio.to_thread(save)
        except Exception:
            log.exception("exposure ledger write failed for tool %s", name)


TODAY_MAX_LINES = 25


def render_today_resource(day: str, brief_text: str) -> str:
    """Markdown for the `hub://today` resource: a heading plus the brief text, at most 25 lines."""
    lines = [f"# Today, {day}", "", *brief_text.splitlines()]
    return "\n".join(lines[:TODAY_MAX_LINES])


def render_week_resource(margin: dict[str, Any] | None, review: dict[str, Any] | None) -> str:
    """Markdown for `hub://week`: week margin and open loops from the existing builders' output.
    Empty sections are omitted."""
    out = ["# This week"]
    margin_lines: list[str] = []
    if margin:
        hours = round(margin["total_minutes"] / 60)
        line = f"- {hours} h free in the next 7 days"
        if margin.get("baseline_minutes"):
            line += f" (usual {round(margin['baseline_minutes'] / 60)} h)"
        if margin.get("squeezed"):
            line += ", squeezed"
        margin_lines.append(line)
        if margin.get("overloaded_day"):
            margin_lines.append(f"- Most overloaded day: {margin['overloaded_day']}")
        margin_lines += [
            f"- Blocker: {b['title']}, {b['day']} ({round(b['minutes'] / 60, 1)} h)"
            for b in margin.get("blockers") or []
        ]
        margin_lines += [
            f"- Cheap to drop: {c['title']} ({c['reason']})" for c in margin.get("candidates") or []
        ]
        if margin.get("plans_line"):
            margin_lines.append(f"- {margin['plans_line']}")
    loops: list[str] = []
    if review:
        grave = review.get("graveyard") or {}
        loops += [
            f"- Task postponed {t['postponements']}x: {t['content']}"
            for t in grave.get("tasks") or []
        ]
        loops += [f"- Overdue rhythm: {r['title']}" for r in review.get("overdue_rhythms") or []]
        if review.get("inbox_total"):
            loops.append(f"- {review['inbox_total']} inbox items")
        for key in ("triage_line", "margin_line", "squeeze_line"):
            if review.get(key):
                loops.append(f"- {review[key]}")
    for title, lines in (("Margin", margin_lines), ("Open loops", loops)):
        if lines:
            out += ["", f"## {title}", *lines]
    return "\n".join(out)


def render_rules_resource(facts: list[dict[str, Any]]) -> str:
    """Markdown for `hub://rules`: the confirmed facts of the Facts ledger, one line each."""
    out = ["# Standing rules"]
    confirmed = [f for f in facts if f.get("last_confirmed_at")]
    if confirmed:
        out.append("")
    out += [
        f"- {f['label']} ({f['where']}), confirmed {str(f['last_confirmed_at'])[:10]}"
        for f in confirmed
    ]
    return "\n".join(out)


def build_mcp(deps: McpDeps) -> MCPServer:
    """Read-only MCP tools over the same query layer the REST API uses."""
    mcp = LedgerMCPServer("homeserver", deps)

    async def guest_hidden() -> bool:
        """Guest mode: the hub:// resources return neutral empty text while visitors are present."""

        def check() -> bool:
            with deps.open_repo() as repo:
                return guests_present(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(check)

    @mcp.resource(
        "hub://today",
        name="today",
        title="Today",
        description="Today's brief (weather, schedule, heads-up) as short markdown.",
        mime_type="text/markdown",
    )
    async def today_resource() -> str:
        if await guest_hidden():
            return ""
        line = await sunday_unblock_line(deps.settings, deps.clock.now())

        def load() -> Any:
            with deps.open_repo() as repo:
                return build_brief(repo, deps.settings, deps.clock, line)

        brief = await asyncio.to_thread(load)
        return render_today_resource(brief.date.isoformat(), brief.text)

    @mcp.resource(
        "hub://week",
        name="week",
        title="This week",
        description="Week margin and open loops as short markdown.",
        mime_type="text/markdown",
    )
    async def week_resource() -> str:
        if await guest_hidden():
            return ""

        def load() -> tuple[dict[str, Any], dict[str, Any] | None]:
            with deps.open_repo() as repo:
                margin = build_week_margin(repo, deps.settings, deps.clock)
                try:
                    review = build_weekly_review(repo, deps.settings, deps.clock, None)
                    return margin, review.model_dump(mode="json")
                except ValueError:
                    return margin, None

        margin, review = await asyncio.to_thread(load)
        return render_week_resource(margin, review)

    @mcp.resource(
        "hub://rules",
        name="rules",
        title="Standing rules",
        description="Confirmed standing facts and preferences from the Facts ledger.",
        mime_type="text/markdown",
    )
    async def rules_resource() -> str:
        if await guest_hidden():
            return ""

        def load() -> list[dict[str, Any]]:
            with deps.open_repo() as repo:
                facts: list[dict[str, Any]] = build_facts(repo, deps.clock.now(), deps.settings)[
                    "facts"
                ]
                return facts

        facts = await asyncio.to_thread(load)
        return render_rules_resource(facts)

    @mcp.tool(annotations=READ_ONLY)
    async def get_weather() -> dict[str, Any]:
        """Current weather at home, with the observation time (as_of) and a stale flag."""

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("weather")
                error = status.last_error if status else None
                return get_current_weather(repo, deps.settings, deps.clock), error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no weather data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        body = CurrentWeather(
            temperature_c=result.temperature_c,
            wind_kmh=result.wind_kmh,
            weather_code=result.weather_code,
            as_of=result.as_of,
            stale=result.stale,
        )
        data = body.model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def get_forecast_skill() -> dict[str, Any]:
        """Forecast report card: how close each weather model (Open-Meteo best match, DMI, ECMWF)
        was to what was measured at home, per variable: mean absolute error for temperature and
        wind (lower is better), hit rate for rain of 2 mm or more per day (higher is better).
        `best` names the best model per variable once 21+ days are verified (more than one name
        and tie=true means a tie); before that enough_data is false."""

        def load() -> ForecastSkillOut:
            with deps.open_repo() as repo:
                return ForecastSkillOut.from_skill(
                    compute_forecast_skill(repo, deps.settings, deps.clock)
                )

        return (await asyncio.to_thread(load)).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_weather_unusual(days: int = MAX_DAYS) -> list[dict[str, Any]]:
        """Forecast days (today and the next `days - 1`, 1-3, default 3) whose mean temperature
        is far outside the climate normal (1991-2020, +/-7 days) for the time of year, each
        with direction (cold or warm), temp_c, median_c and a phrase such as "Coldest 4 December
        since 2010". An empty list means the coming days are ordinary."""

        def load() -> list[dict[str, Any]]:
            with deps.open_repo() as repo:
                found = compute_unusual(
                    repo, deps.settings, deps.clock, max(1, min(days, MAX_DAYS))
                )
            return [UnusualDayOut.from_unusual(u).model_dump(mode="json") for u in found]

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def source_status() -> list[dict[str, Any]]:
        """Per data source: last success and attempt, last error, and whether its data is stale.
        A source whose fields quietly went empty (it runs fine but e.g. resting_hr is null for
        days) also has `field_warnings`; the key is absent when all is well."""

        def load() -> list[dict[str, Any]]:
            with deps.open_repo() as repo:
                results = build_source_statuses(repo, deps.settings, deps.clock, deps.sources())
            return [r.model_dump(mode="json", exclude_unset=True) for r in results]

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_data_gaps(days: int = 90) -> dict[str, Any]:
        """Data coverage per source and local day for the last `days` days (1-400, default 90).
        Each day has a `state`: complete, partial (some runs failed), missing (no successful
        run), unknown (before the first logged run) or permanent (a gap in a source whose past
        cannot be fetched again). Frequently polled sources also have an hourly `hours` grid.
        `counts` summarises the states per source."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_gaps_body(repo, deps.settings, deps.clock, deps.sources(), days)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_pencilled() -> dict[str, Any]:
        """Open tasks pencilled into free weekday gaps over the next two weeks, as read-only
        suggestions (nothing is written to a calendar). Same list as GET /pencilled."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                blocks = _get_pencilled(repo, deps.settings, deps.clock)
            return {"blocks": [PencilledOut.from_block(b).model_dump(mode="json") for b in blocks]}

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_moot() -> dict[str, Any]:
        """The one open task the hub thinks is already done (event over, loan returned, film
        logged, date passed) with the reason, or `moot: null`. Read-only: closing or keeping the
        task is a POST on /moot/{id}/close or /keep, never done by this tool."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return moot_body(_get_moot(repo))

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_stockpile() -> dict[str, Any]:
        """The rainy-day stockpile: the offer to add up to 3 watchlist films to the shelf before a
        wet or cold weekend (`offer` is null when disabled, dry, no free evening, nothing
        suitable or the disk guard is over its threshold), and the films of the latest add that an
        undo would still remove. Read-only: adding and undoing are POSTs on /stockpile/add and
        /stockpile/undo, never done by this tool."""
        with deps.open_repo() as repo:
            return await stockpile_body(repo, deps.settings, deps.clock)

    @mcp.tool(annotations=READ_ONLY)
    async def get_sealed() -> dict[str, Any]:
        """This month's sealed evening, masked like GET /sealed: only the label, date, reveal
        time and status until the reveal (no title, venue, price or url, also not in the
        alternatives), then the full event with travel time. `sealed` is null when none."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return sealed_body(_get_sealed(repo, deps.settings, deps.clock))

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_fresh_start() -> dict[str, Any]:
        """Today's fresh-start offer: a lapsed goal or rhythm that may be restarted at a smaller
        size on a landmark (new week, month, year, birthday, back from a break). Same as
        GET /fresh-start but nothing is stored; `offer` is null when nothing is due."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return fresh_start_body(
                    _current_offer(repo, deps.settings, deps.clock, store=False)
                )

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_gap_reads() -> dict[str, Any]:
        """Saved Instapaper articles that fit the short (10-25 minute) free gaps of the next two
        weeks: at most one per gap and two per day, never in the evening. Same list as
        GET /gap-reads; empty when no gap qualifies or no reading times exist."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                reads = _get_gap_reads(repo, deps.settings, deps.clock)
            return {"reads": [GapReadOut.from_view(v).model_dump(mode="json") for v in reads]}

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def list_tasks() -> dict[str, Any]:
        """Active Todoist tasks (dated first, then urgent first), with as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_tasks(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no task data yet"}
        body = TaskList(
            tasks=[TaskOut(**vars(t)) for t in result.tasks],
            as_of=result.as_of,
            stale=result.stale,
        )
        return body.model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_task_history(days: int = 30) -> dict[str, Any]:
        """Completed Todoist tasks per local day (newest first, today included) for the last
        `days` days (1-365, default 30): counts and per-project counts only, no task content."""
        if not 1 <= days <= 365:
            raise ValueError("days must be between 1 and 365")

        def load() -> list[Any] | None:
            with deps.open_repo() as repo:
                if repo.latest_record("todoist", "task_snapshot") is None:
                    return None
                return get_completion_history(repo, deps.settings, deps.clock, days)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no task data yet"}
        return {"days": [DayHistory(**vars(d)).model_dump(mode="json") for d in result]}

    @mcp.tool(annotations=READ_ONLY)
    async def get_task_graveyard(limit: int = 5) -> dict[str, Any]:
        """Todoist tasks you keep postponing: active, non-recurring tasks whose due date moved
        later 3 or more times (most postponed first, at most `limit`, 1-100, default 5), with
        first-seen date, plus reschedule rate (postponements per task) by project and label."""
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_task_drift(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no task data yet"}
        return graveyard_body(result, limit).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_overdue_rhythms(limit: int = 10) -> dict[str, Any]:
        """Things you do at a steady interval but never set a reminder for (haircut, dentist, car
        service), found from calendar history with Todoist completions as fallback. Each has a
        title, typical interval in days, last seen date and overdue ratio (days since last over
        the interval); listed when the ratio exceeds 1.3, most overdue first, at most `limit`
        (1-100, default 10). A rhythm that quietly stopped shows up with a high ratio."""
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")

        def load() -> Any:
            with deps.open_repo() as repo:
                return (
                    compute_overdue_rhythms(repo, deps.settings, deps.clock),
                    compute_rhythm_notes(repo, deps.settings, deps.clock),
                )

        rhythms, notes = await asyncio.to_thread(load)
        return overdue_body(rhythms, limit, notes).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_circle(include_all: bool = False) -> dict[str, Any]:
        """People you have not seen in a while compared with how often you usually meet them,
        found from calendar titles (birthday people are included automatically, muted people never
        appear). Each has last seen date, typical gap in days, ratio (days since last over the gap)
        and a count of days seen. Listed when the ratio exceeds 1.3, most overdue first; with
        `include_all` everyone with at least 3 meetings is listed."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return (
                    compute_circle(repo, deps.settings, deps.clock, None if include_all else 1.3),
                    compute_circle_notes(repo, deps.settings, deps.clock),
                )

        entries, notes = await asyncio.to_thread(load)
        return circle_body(entries, notes).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_person(name: str) -> dict[str, Any]:
        """Everything the hub holds about one person: birthday, open gift ideas, how long since
        you last met (Circle stats) and the latest calendar events that mention them. `name` is
        a first name, alias or full birthday name, ignoring case (a unique part of a birthday
        name also works); an unknown or ambiguous name is an error listing the candidates.
        Sections without data are left out. Returns an empty object while guests are present or
        for a muted person."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                if guests_present(repo, deps.settings, deps.clock):
                    return {}
                try:
                    found = find_person(
                        repo, birthday_id=_match_person(repo.list_people(), name).id
                    )
                except ToolError as exc:
                    if "several" in str(exc):
                        raise
                    # Not a birthday person: an alias or a Circle-only person, else the error.
                    found = find_person(repo, name=name)
                    if found is None:
                        raise
                if found is None:
                    return {}  # muted
                card = person_card(repo, deps.settings, deps.clock, found)
                return card_body(card).model_dump(mode="json")

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_daily_brief() -> dict[str, Any]:
        """Today's brief: weather, events, tasks due, overdue count and library loans due soon,
        plus a ready-made `text` summary and `sections_missing` (sources without fresh data).
        `sections` has the same in parts: `lead` (one sentence), `weather` (temperature, today's
        high/low, wind, condition, `hint` umbrella/warm), `schedule` (time, title, kind
        event/task) and `heads_up` (commute, birthdays, library, power lines). Use it to write a
        friendly, concise morning summary for the user; mention missing sections only if
        relevant."""

        line = await sunday_unblock_line(deps.settings, deps.clock.now())

        def load() -> Any:
            with deps.open_repo() as repo:
                return build_brief(repo, deps.settings, deps.clock, line)

        result = await asyncio.to_thread(load)
        return result.model_dump(mode="json")  # type: ignore[no-any-return]

    @mcp.tool(annotations=READ_ONLY)
    async def get_weekly_review(week_start: str | None = None) -> dict[str, Any]:
        """Facts of one Monday-Sunday week against the week before (activities, sleep, tasks,
        calendar, spending, weather, library, dev activity, mood), plus `sources_missing` and a
        `guidance` text on how to write the review. `week_start` is an ISO Monday (default the
        last full week). The hub does not call an LLM; write the review yourself."""
        try:
            first = datetime.date.fromisoformat(week_start) if week_start else None
        except ValueError as exc:
            raise ToolError(str(exc)) from None

        def load() -> Any:
            with deps.open_repo() as repo:
                return build_weekly_review(repo, deps.settings, deps.clock, first)

        try:
            result = await asyncio.to_thread(load)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return {**result.model_dump(mode="json"), "guidance": GUIDANCE}

    @mcp.tool(annotations=READ_ONLY)
    async def get_light() -> LightOut:
        """Best daylight slot today on a short winter day. `status` is `slot` (see `text`, e.g.
        "Best light: 11:40-12:20, 35% cloud, 20 free minutes", plus `starts_at`, `ends_at`,
        `cloud_pct` and `free_minutes`), `no_slot` ("No free daylight today"), `long_daylight`
        (more daylight than the threshold, nothing to say) or `unknown` (no sun times stored)."""

        def load() -> LightOut:
            with deps.open_repo() as repo:
                return build_light(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_pocket() -> PocketOut:
        """What to take with you when you leave the house. `items` (kind return, weather, gift,
        errand or always, each with `text` and a one-line `reason`): library books due within 3
        days, umbrella or jacket for the forecast at the guessed return time, gift ideas for
        today's birthdays, Todoist errand tasks and the always-carry list. `leave_by` is the
        typical departure, `show_from` 45 minutes before it, `return_time` the guessed time you
        are back; the `*_source` fields say whether it came from the calendar, presence or a
        fallback."""

        def load() -> PocketOut:
            with deps.open_repo() as repo:
                return build_pocket(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_nature() -> NatureOut:
        """Birds logged near home in the last two weeks (GBIF data lags about ten days, so never
        say "today"). `status` is `ok`, `stale` (no fetch for 14 days) or `unknown`. `notable` is
        at most one line (rare nearby, first of the season or unusually many), `top_species` the
        most logged species, `note` the Day-screen line with a free-evening and clear-sky hint."""

        def load() -> NatureOut:
            with deps.open_repo() as repo:
                return build_nature(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_folketing() -> FolketingOut:
        """Danish Parliament bills that touch the owner's topics (energy tax, car, library,
        Aalborg, rent and their budget categories), newest change first. Each has the stage
        (`status`), the next vote date when known, the matched topics and the `history` of stage
        changes. Empty until the daily poll found a match. Source: Folketinget (oda.ft.dk)."""

        def load() -> FolketingOut:
            with deps.open_repo() as repo:
                return build_folketing(repo)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_errata() -> ErrataOut:
        """The hub grades its own soft claims (typical drive time, sky tonight, cheapest
        electricity hours) the day after. `kinds` has the hit rate per kind over 28 days
        (ungradable claims are left out; `enough_data` needs 10 graded claims), `wrong` the claims
        that missed in the last 7 days (what was claimed against what happened), `line` the
        one-line summary (null when nothing was wrong). Use it to judge how far a claim holds."""

        def load() -> ErrataOut:
            with deps.open_repo() as repo:
                return build_errata(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_almanac(days: int = 60) -> AlmanacOut:
        """Admin almanac: recurring Danish administrative dates (tax and similar deadlines)
        due within `days` (1-400, default 60), soonest first, each with its source URL, days
        until and whether the date is only approximate. Dates the owner dismissed for the year
        or snoozed are left out; dismiss and snooze are done through the REST API."""
        if not 1 <= days <= ALMANAC_MAX_DAYS:
            raise ToolError(f"days must be 1..{ALMANAC_MAX_DAYS}")

        def load() -> AlmanacOut:
            with deps.open_repo() as repo:
                return build_almanac(repo, load_almanac(), deps.clock, days)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_novelty() -> NoveltyOut:
        """The rut detector: how new the last 30 days were against the 90 before, from weekly
        snapshots. `index` is 0..1 (1 is all new) averaged over `domains` (calendar items, films,
        authors, activities); `stalest` names the lowest one and `line` says it in words. `note`
        and `nudge` (one upcoming What's on event) are set only after 3 consecutive weeks below
        0.15; `status` is `ok`, `stale` (no snapshot for 14 days) or `unknown`."""

        def load() -> NoveltyOut:
            with deps.open_repo() as repo:
                return build_novelty_out(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_box_pet() -> PetOut:
        """How is the box? The home server's health as a small creature: `mood` (happy, sleepy,
        hungry, dirty, unwell, or unknown without metrics), `cause` (one line saying why, null
        when happy), the four `meters` (fed = backup fresh, rested = CPU and RAM headroom, clean =
        no failed units and disk under 70 %, well = no stale source), the `streak` of happy days
        in a row, the `longest_streak` and the `accessories` it has earned (scarf 3, hat 7,
        glasses 14, crown 30 days)."""

        def load() -> PetOut:
            with deps.open_repo() as repo:
                return build_pet_out(repo, deps.settings, deps.clock, deps.sources())

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_standing_orders() -> StandingOrdersOut:
        """What are you watching for me? Everything the hub has promised to do, grouped by `kind`
        (tripwire, cooling_off, rhythm, tap_timer, hub_task), each with owner-facing `text`, the
        `next_fire_at` time if it has one, the source it depends on and a nightly `verdict`:
        armed, waiting_on_stale_source, overdue or orphaned (its row or source is gone). `since`
        is when the verdict last changed. `not_armed` counts the ones needing a look. Report
        only; nothing is repaired."""

        def load() -> StandingOrdersOut:
            with deps.open_repo() as repo:
                return build_standing_orders_out(repo)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_company() -> CompanyOut:
        """Company ledger: evenings with company and shared meals this week, from unknown Wi-Fi
        devices staying 90+ minutes while you are home and from calendar meals with other people.
        `current_week` has the counts and visit hours (guests are only counted, never named),
        `median_evenings` is the 8-week median, `empty_evenings` the rest of this week with no
        company yet. `status` is "unknown" without Wi-Fi presence history."""

        def load() -> CompanyOut:
            with deps.open_repo() as repo:
                return build_company(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_edition() -> dict[str, Any]:
        """The Edition: today's short morning paper of at most 7 clustered news stories from
        DR and Nordjyske, built once at 06:30 and frozen for the day. `stories` each have a
        `headline`, `outlets`, `local` and the source `items` (title, link, outlet); `title` is
        "Slow Saturday" on Saturdays (`weekend`), `closing` ends the paper. Before it is built
        (or when disabled) `available` is false with a `message`."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_edition_out(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_breaking_news() -> dict[str, Any]:
        """Breaking news right now: `items` published within the last 3 hours and not dismissed,
        newest first, each with `id`, `title`, `link`, `source`, `published` and `minutes_ago`.
        Empty when nothing is breaking or no feed with a confirmed breaking marker is set up."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return get_breaking_news_query(repo, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_wish_log() -> dict[str, Any]:
        """The wish log: what was asked of the hub that it could not give in the last 7 days.
        `gaps` ranks tools and search terms (`kind`) with at least 2 empty, error or stale
        answers, most first, with `counts` per outcome. `silently_broken` names tools that
        returned only empty or error for 14 days (`calls`, `since`)."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_wish_log_out(repo, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_pruning_review() -> dict[str, Any]:
        """The pruning review: one row per source and per web screen over the last 90 days with
        its usage (`uses` MCP calls for a source, `views` and `actions` for a screen), its cost
        (`runs`, `failed_runs`, `rows_stored`) and a `verdict` (keep, mute or retire) with a
        `reason`. Young or thinly sampled rows are kept ('not enough data'); backups, health,
        auth, runway and the run log are exempt. Retire rows come first."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_pruning_review(repo, deps.clock.now().date())

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def search_backlog(q: str, limit: int = 5) -> dict[str, Any]:
        """Search the backlog map (ideas, epics and tasks, open or closed) before proposing
        something new. Returns `hits`, best first, each with `number`, `title`, `kind`, `fate`
        (open, built or "rejected <date>"), `gist`, `similarity` (0-1) and a `warning` for
        ideas that were rejected before. Empty when nothing is close enough."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return backlog_search_out(repo, q, limit)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_dead_series() -> dict[str, Any]:
        """Recurring calendar series that are dying quietly: at most two candidates from the
        weekly check (3 of the last 5 instances cancelled or moved, or none held for 5 weeks),
        each with `series_id`, `name`, `bad` of `window`, `last_held` and an `evidence` line.
        Series the owner already answered (keep, fortnightly, end) are left out. Answering is
        done through the REST API."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return {"candidates": pending_dead_series(repo, deps.clock.now())}

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_ark_link(title: str, lang: str = "da") -> ArkLinkOut:
        """The local (offline Wikipedia, Ark) article URL for an exact article `title` in `lang`
        (default `da`), or `url: null` when there is no clean match, Kiwix is unreachable or Ark is
        off. Disambiguation-like loose matches never count."""
        if not re.fullmatch(r"[a-z]{2,3}", lang):
            raise ToolError("lang must be a 2-3 letter language code")
        return await asyncio.to_thread(build_ark_link, deps.settings, title[:200], lang)

    @mcp.tool(annotations=READ_ONLY)
    async def get_fjord() -> FjordOut:
        """The fjord pulse: the latest water level (cm) at Alborg Ost from DMI, `unusual` when it is
        at or above the 98th percentile of its own history (once 30 days exist) or above a fixed
        limit (default +100 cm), the `basis` and `threshold_cm` used, the water temperature, and
        this month's high, low and mean temperature. `line` is the Day-screen text, set only when
        unusual; `status` is `ok`, `stale` (no fresh value) or `unknown`."""

        def load() -> FjordOut:
            with deps.open_repo() as repo:
                return build_fjord(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_dark_launches() -> DarkLaunchesOut:
        """Features that are built but not running because settings are missing, from the latest
        start-up snapshot. Each entry has the `missing` setting names (never values), `dark_days`
        (how long it has been dark), `regressed` (it was on once and went dark), the one-time
        `owner_step` and the `issue` number when one is linked. `parked` counts entries switched
        off on purpose; `total` is a one-line summary."""

        def load() -> DarkLaunchesOut:
            with deps.open_repo() as repo:
                return build_dark_launches(repo)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_line_quality() -> LineOut:
        """How good the home internet line is, from probes every minute to the router, a public
        DNS name and an HTTPS endpoint. `verdict` is one line for the week (evening slowdowns,
        outages) and null when the line is fine; `outages` lists 3+ minute failures with their
        `kind` (`isp` when the router stayed reachable, `local` when it failed too);
        `congestion` the hours of day where latency at least doubled on 5+ days; `series` the last
        24 hours as 15-minute latency points per target. `status` is `ok`, `no_data` or
        `disabled`."""

        def load() -> LineOut:
            with deps.open_repo() as repo:
                return build_line(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_meter() -> MeterOut:
        """The electricity bill forecast for this month from the smart meter: `forecast_month_dkk`
        with a `low_dkk`..`high_dkk` range, the month so far, a 7-day kWh outlook, `cold_adds_dkk`
        (extra cost if a cold snap hits), the fit quality (`fit_r2`, `weak_fit`), the last meter
        day (`data_to`) and the `baseline` month it is compared with. `line` is the Day-screen
        text, set only when the forecast differs over 10% from the baseline. `status` is `ok` or
        `insufficient_data` (with a `reason`). The bill is an estimate, not the invoice."""

        def load() -> MeterOut:
            with deps.open_repo() as repo:
                return build_meter(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_reentry() -> ReentryOut:
        """Trip cards. `state` is `before` (a trip starts within a few days: loans, birthdays and
        tasks falling due inside it, plus the home weather), `away`, `back` (what piled up while
        away: at most 5 `lines`, `hidden_overdue` and the full `show_all` list; day one is
        light) or `none`. `window` is the trip that decides the state."""

        def load() -> ReentryOut:
            with deps.open_repo() as repo:
                return build_reentry(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_quest() -> dict[str, Any]:
        """This period's side quest (an event from What's on that fits a free evening or weekend
        afternoon) with one alternative and the reasons, as `quest` and `alternative`. `quest`
        has an `id`, a `status` (proposed, accepted, went, expired) and `can_swap`; it is null
        with a `reason` when nothing fits. The first call after Sunday or Thursday creates the
        proposal. Accepting or swapping is done in the web app, not here."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_quest(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_week_margin() -> dict[str, Any]:
        """Margin of the next 7 days: free hours between 08:00 and 22:00 per day (`days`), the
        week total, the median of the trailing 8 weeks as `baseline_minutes` and whether the
        week is `squeezed` (below 75% of it; null with under 4 weeks of calendar history). Also
        the `blockers` that eat the margin, the most overloaded day and up to 3 `candidates`
        that are cheapest to drop or move (tasks you keep postponing, recurring events you keep
        skipping); candidates are empty when there is no graveyard or rhythm data. `plans_line`
        (null when no upcoming event has a price tag) compares the usual cost of the week's events
        with the money left in the discretionary budget categories."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_week_margin(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_revealed_priorities(month: str | None = None) -> dict[str, Any]:
        """Stated versus revealed priorities for one calendar month (`month` as YYYY-MM,
        default the previous month): hours per life area from your calendar events and
        completed tasks, matched with your own rulebook, `unmapped_hours`, hours that went to
        areas linked to your goals and a plain `text` sentence. Numbers only, no score or
        advice. Returns `enabled: false` with empty text when the rulebook is not configured."""
        rulebook = deps.rulebook()
        if rulebook is None:
            return {"enabled": False, "text": ""}
        target = parse_month(month, deps.clock.now(), ZoneInfo(deps.settings.timezone))

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_priorities_mirror(repo, deps.settings, rulebook, target)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_event_dossier(event_id: str) -> dict[str, Any]:
        """What the hub knows about one calendar event (`id` from list_events): `previous` (how
        often and when it happened before, typical length), `birthday` (a person named in the
        title), `weather` (forecast and sunset for a timed upcoming event) and `related` (up to 3
        search hits: tasks, books, films, library items with `title`, `ref`, `day`) and `price`
        (what this kind of event usually costs in kr: `median`, `low`, `high`, `samples`; only
        with 3+ earlier occurrences and matching YNAB discretionary spend). Sections
        with nothing to show are left out. An unknown id is an error."""

        def load() -> dict[str, Any] | None:
            with deps.open_repo() as repo:
                body = build_dossier_body(repo, deps.settings, deps.clock, event_id)
                return body.model_dump(mode="json", exclude_none=True) if body else None

        result = await asyncio.to_thread(load)
        if result is None:
            raise ToolError(f"unknown event: {event_id}")
        return result

    @mcp.tool(annotations=READ_ONLY)
    async def get_horizon() -> dict[str, Any]:
        """What there is to look forward to: `next` (title, date, days_until, source) and `items`
        (the next 5, soonest first) from calendar events with a nice keyword (concert, dinner,
        trip ...), birthdays and accepted side quests. `empty` is true when nothing falls within
        `empty_days` days; `calendar_stale` warns that the calendar snapshot is old or missing."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_horizon_body(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_night_shift(since: str | None = None) -> dict[str, Any]:
        """What changed since `since` (ISO date or datetime; default the last 24 hours, at most
        14 days back; a future or unparsable value is an error). Groups, each left out when
        empty: `shipped` (merged PRs and closed issues with the issues they close), `new_records`
        (count per source and kind), `recovered` (sources that failed and work again) and
        `failing` (sources failing now). Every line has a `page` (the source page)."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_night_shift(repo, deps.settings, deps.clock, since)

        try:
            return await asyncio.to_thread(load)
        except ValueError as exc:
            raise ToolError(str(exc)) from None

    @mcp.tool(annotations=READ_ONLY)
    async def search(query: str, source: str | None = None) -> dict[str, Any]:
        """Find anything the hub has stored by words: tasks (also completed), calendar events,
        library loans, films, books, articles, What's on events, GitHub PRs, birthdays and gift
        ideas. Danish stemming, accents and small typos are tolerated. `source` limits it to one
        source. Returns `groups` (one per source with `results`: `title`, `snippet` with matches
        in <mark>, `day`, `page`), newest first inside a group; empty for a very short query."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_search(repo, query, source, 20)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_sky_tonight() -> dict[str, Any]:
        """Tonight's sky: `shown` is false when there is nothing worth looking up for. Otherwise
        `sky` has `kind` (`aurora`: Kp reaches the threshold in a dark, clear window; `stars`: a
        clear dark night, only when enabled), the `window_start`/`window_end`, `max_kp`,
        `cloud_pct`, the moon (`moon_phase`, `moon_illumination`, `moon_set`) and `free` (false
        when a calendar event overlaps the window)."""

        def load() -> dict[str, Any] | None:
            with deps.open_repo() as repo:
                return build_sky_tonight(repo, deps.settings, deps.clock)

        sky = await asyncio.to_thread(load)
        return {"shown": False} if sky is None else {"shown": True, "sky": sky}

    @mcp.tool(annotations=READ_ONLY)
    async def get_timeline(
        from_date: str | None = None,
        to_date: str | None = None,
        sources: list[str] | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        """The lifelog: what happened on which days, merged from weather, calendar, todoist
        (completed task titles), garmin (activities, steps), library (loans, returns, due dates)
        and github (merged PRs), oldest first. `from_date` and `to_date` are ISO local days
        (default the last 7 days up to today, at most 92 days); `sources` limits the sources;
        `limit` is clamped to 1-500. Returns events, `truncated` and `sources_missing` plus a
        `guidance` hint: when truncated, ask again with a narrower range."""
        try:
            start = datetime.date.fromisoformat(from_date) if from_date else None
            end = datetime.date.fromisoformat(to_date) if to_date else None
        except ValueError as exc:
            raise ToolError(str(exc)) from None

        def load() -> Any:
            with deps.open_repo() as repo:
                return build_timeline(repo, deps.settings, deps.clock, start, end, sources, limit)

        try:
            result = await asyncio.to_thread(load)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return {**result.model_dump(mode="json", by_alias=True), "guidance": TIMELINE_GUIDANCE}

    @mcp.tool(annotations=READ_ONLY)
    async def get_tap_events(since: str | None = None, limit: int = 100) -> dict[str, Any]:
        """NFC tag taps (door, bin, laundry...), newest first, undone taps left out. `since` is
        an ISO date or datetime (naive means home time; default the last 7 days); `limit` is
        clamped to 1-500. Each event has `tag_id`, `label`, `kind` (log, ack or timer), `at` and,
        for timers, `due_at`. `timers_due` lists timers that have elapsed in the last 24 h."""
        zone = ZoneInfo(deps.settings.timezone)
        now = deps.clock.now()
        try:
            start = datetime.datetime.fromisoformat(since) if since else now - datetime.timedelta(7)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        if start.tzinfo is None:
            start = start.replace(tzinfo=zone)

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                taps = TapRepo(repo.session)

                def out(t: TapTag, e: TapEvent) -> dict[str, Any]:
                    return {
                        "tag_id": t.id,
                        "label": t.label,
                        "kind": t.action_kind,
                        "at": e.at.astimezone(datetime.UTC),
                        "due_at": e.due_at.astimezone(datetime.UTC) if e.due_at else None,
                    }

                found = taps.events(limit=max(1, min(limit, 500)), since=start)
                return {
                    "events": [out(t, e) for t, e in found],
                    "timers_due": [out(t, e) for t, e in taps.timers_due(now)],
                }

        result = await asyncio.to_thread(load)
        return result

    @mcp.tool(annotations=READ_ONLY)
    async def find_days(condition: str, activity_type: str | None = None) -> dict[str, Any]:
        """Days matching a condition, with that day's timeline, newest first (at most 30, from
        the last year). `condition` is snow, rain, frost, clear (weather), activity (Garmin;
        optionally only `activity_type`, e.g. running), poor_sleep (under 6 h) or library_due (a
        loan fell due). Use it for questions like "what did I do the last time it snowed?".
        Returns days with events, `truncated` and a `guidance` hint."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return build_find_days(repo, deps.settings, deps.clock, condition, activity_type)

        try:
            result = await asyncio.to_thread(load)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return {**result.model_dump(mode="json"), "guidance": FIND_DAYS_GUIDANCE}

    @mcp.tool(annotations=READ_ONLY, name="get_library")
    async def library_status() -> dict[str, Any]:
        """Library loans (soonest due first) and reservations, with counts, as_of and stale.

        `errand_walk` (only present when there is one) is a suggested walk in the next 48 h to
        return or collect items, in dry daylight, free of calendar events."""

        def load() -> Any:
            with deps.open_repo() as repo:
                result = get_library(repo, deps.settings, deps.clock)
                if result is None:
                    return None
                walk = get_errand_walk_text(repo, deps.settings, deps.clock)
                return LibraryStatus.from_result(result, walk)

        status = await asyncio.to_thread(load)
        if status is None:
            return {"available": False, "reason": "no library data yet"}
        out: dict[str, Any] = status.model_dump(mode="json", exclude_unset=True)
        return out

    @mcp.tool(annotations=READ_ONLY, name="list_events")
    async def list_calendar_events() -> dict[str, Any]:
        """Upcoming Google Calendar events (chronological), with as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return list_events(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no event data yet"}
        body = EventList(
            events=[EventOut(**vars(e)) for e in result.events],
            as_of=result.as_of,
            stale=result.stale,
        )
        return body.model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_electricity_prices(date: str | None = None, window: int = 3) -> dict[str, Any]:
        """Hourly Danish spot prices (DKK per kWh) for one day (ISO date, default today at home):
        the current hour, cheapest and most expensive hour, and the cheapest `window` consecutive
        hours (1-6, default 3), with as_of and a stale flag."""
        if not 1 <= window <= 6:
            raise ValueError("window must be between 1 and 6")
        day = datetime.date.fromisoformat(date) if date else None

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("electricity")
                error = status.last_error if status else None
                return get_prices(repo, deps.settings, deps.clock, day, window), error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no price data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        data = Prices.from_result(result).model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def list_films(days: int = 90) -> dict[str, Any]:
        """Films logged on Letterboxd in the last `days` days (1-3650, default 90), newest first
        (title, year, rating, rewatch, watched date), the number of films per month of the current
        year, and the average rating (unrated ignored), with as_of and a stale flag."""
        if not 1 <= days <= 3650:
            raise ValueError("days must be between 1 and 3650")

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("letterboxd")
                error = status.last_error if status else None
                return get_films(repo, deps.settings, deps.clock, days), error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no film data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        # The watchlist and its Radarr button belong to the Films page, not to this diary tool.
        data = Films.from_result(result).model_dump(mode="json", exclude={"watchlist", "can_add"})
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def get_film_night() -> dict[str, Any]:
        """Film night ideas for the coming 7 days: `cinema_on_watchlist` (screenings of films on the
        Letterboxd watchlist, with venue and start), `shelf_on_watchlist` (films on the Jellyfin
        shelf that are also on the watchlist) and `shelf_other` (other unwatched shelf films),
        plus `now_streaming` (watchlist films that recently arrived on a service I pay for, with
        the required JustWatch/TMDB attribution) when there are any.
        Unseen films come first; watched shelf films are left out of `shelf_other`. Each item has
        a `source` tag (cinema or shelf). Includes as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return (
                    _get_film_night(repo, deps.settings, deps.clock),
                    _get_streaming_now(repo, deps.settings, deps.clock),
                )

        result, streaming = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no film night data yet"}
        data = FilmNight.from_result(result).model_dump(mode="json")
        if streaming.films:
            data["now_streaming"] = StreamingNow.from_result(streaming).model_dump(mode="json")
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def get_arr_shelf() -> dict[str, Any]:
        """What Sonarr and Radarr put on the shelf lately: `arrived` (episodes and films whose file
        landed in the last 24 h, newest first), `upcoming` (releases in the next 7 days),
        `downloading` (items in the download queues) and `disk`, set only when the media volume is
        at or over the warning threshold (percent, threshold, and the runway's days_left).
        Includes as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return _get_arr_shelf(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no arr data yet"}
        return ArrShelf.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_shelf_trim() -> dict[str, Any]:
        """Which films and series on the Radarr/Sonarr shelf to remove first to free disk, from
        your own taste: `candidates` (at most 10, lowest keep score first; each with key, title,
        service, size_gb, score 0-100 where higher means keep, and a one-line reason) and
        `freed_gb` (what removing all of them frees). Titles with the never-trim tag, recent
        plays, high Letterboxd ratings and watchlist films are left out. Only proposes: nothing is
        removed. Includes as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return _get_shelf_trim(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no arr inventory yet"}
        return ShelfTrimOut.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_contrarian_pick() -> dict[str, Any]:
        """This month's contrarian film pick: one well-rated, short film from a decade, region or
        genre you hardly ever watch, picked only from what you can start tonight (your Jellyfin
        library or your streaming services). Returns title, year, a one-line reason, where it is
        available (`jellyfin` or `streaming`) and your verdict if given (loved, fine, not_for_me).
        `available: false` when there is no pick this month."""

        def load() -> dict[str, Any] | None:
            with deps.open_repo() as repo:
                row = _current_pick(repo, deps.settings, deps.clock)
                return ContrarianPickOut.from_row(row).model_dump(mode="json") if row else None

        result = await asyncio.to_thread(load)
        if result is None:
            return {"available": False, "reason": "no contrarian pick this month"}
        return result

    @mcp.tool(annotations=READ_ONLY)
    async def get_network_overview() -> dict[str, Any]:
        """Home network overview: how many devices are online, how many unknown ones, the friendly
        names of known devices that are online, and who is home (a named phone seen within 15
        minutes). Aggregates and names only: no MAC addresses, IPs or hostnames."""

        def load() -> dict[str, Any] | None:
            with deps.open_repo() as repo:
                devices = list_network_devices(repo)
                if not devices:
                    return None
                summary = network_summary(devices, deps.clock.now())
                return NetworkAggregates.from_summary(summary).model_dump(mode="json")

        data = await asyncio.to_thread(load)
        return data if data is not None else {"available": False, "reason": "no devices yet"}

    @mcp.tool(annotations=READ_ONLY)
    async def get_indoor_streak(days: int = 30) -> dict[str, Any]:
        """How many days the owner has been indoors: days since the last time they left home for
        30+ minutes (from the owner's Wi-Fi devices, a gap under 20 minutes is ignored), plus the
        longest such streak in the last `days` (default 30, 1-366). status is `unknown` when no
        owner device is configured or there is no history. No MACs or device names."""
        if not 1 <= days <= 366:
            raise ToolError("days must be between 1 and 366")

        def load() -> IndoorStreak:
            with deps.open_repo() as repo:
                return compute_indoor_streak(repo, deps.settings, deps.clock, days)

        result = await asyncio.to_thread(load)
        return IndoorStreakOut.from_streak(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_whats_on(
        date: str | None = None,
        kind: str | None = None,
        venue: str | None = None,
        include_past: bool = False,
    ) -> dict[str, Any]:
        """What's on in Aalborg (concerts, and films when a cinema source exists), soonest first
        (kind, title, venue, start, end, url, price, free, language,
        three_d, seen). Filters combine:
        `date` (ISO date at home), `kind` (film, theatre, concert, exhibition, festival, market,
        sport, library, other) and `venue` (part of the name). Past events are left out unless
        `include_past`. `seen` is true only for films matched in the Letterboxd diary."""
        try:
            check_kind(kind)
            day = datetime.date.fromisoformat(date) if date else None
        except ValueError as exc:
            raise ToolError(str(exc)) from None

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("whats_on")
                error = status.last_error if status else None
                result = _get_whats_on(
                    repo, deps.settings, deps.clock, day, kind, venue, include_past
                )
                return result, error

        result, last_error = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no events yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        data = WhatsOn.from_result(result).model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def get_reading_list(
        folder: str | None = None, unread_only: bool = False
    ) -> dict[str, Any]:
        """Instapaper reading list: folders with counts and the saved items (title, url, domain,
        saved_at, progress, liked, archived, offline, tags, folder), newest first, plus the oldest
        unread item date, as_of and a stale flag. `archived` is Instapaper's own archive;
        `offline` means the hub holds a local copy of the page. `copies`
        {saved, total, rescued} counts them, and `rescued` lists bookmarks gone from Instapaper
        whose copy is kept. `folder` is a folder slug (an unknown one gives no items),
        `unread_only` leaves out archived items."""

        def load() -> tuple[Any, str | None]:
            with deps.open_repo() as repo:
                status = repo.get_status("instapaper")
                error = status.last_error if status else None
                return _get_reading_list(
                    repo, deps.settings, deps.clock, folder, unread_only
                ), error

        result, last_error = await asyncio.to_thread(load)
        data = ReadingList.from_result(result).model_dump(mode="json")
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY)
    async def what_next(
        kind: str = "film", minutes: int | None = None, mood: str | None = None
    ) -> dict[str, Any]:
        """Taste profile for "what should I watch or read tonight?". `kind` is "film" (Letterboxd
        diary: everything watched, favourites, disliked, recent, rating distribution) or "book"
        (current library loans and reservations). `minutes` is the time available and `mood`
        free text. Returns {profile, request, guidance}; the hub recommends nothing itself, so
        follow `guidance` and pick titles from your own knowledge."""
        if kind not in ("film", "book"):
            raise ToolError(f"kind must be 'film' or 'book', not {kind!r}")
        if minutes is not None and not 1 <= minutes <= 1440:
            raise ToolError("minutes must be between 1 and 1440")
        chosen: Literal["film", "book"] = "film" if kind == "film" else "book"

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_taste_profile(repo, deps.settings, deps.clock, chosen)

        profile = await asyncio.to_thread(load)
        return build_what_next(profile, minutes, mood).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_dev_activity")
    async def get_dev_activity_tool(days: int = 30) -> dict[str, Any]:
        """GitHub dev activity of the HomeServer repo: open backlog issues, open ideas and PRs
        merged in the last 24 hours (latest values), plus one point per day for the last `days`
        days (1-3650, default 30) as history, with as_of and a stale flag. Counts are null and
        history empty until the first fetch."""
        if not 1 <= days <= 3650:
            raise ValueError("days must be between 1 and 3650")

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_dev_activity(repo, deps.settings, deps.clock, days)

        result = await asyncio.to_thread(load)
        return DevActivity.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_ship_clock")
    async def get_ship_clock_tool() -> dict[str, Any]:
        """The ship clock: when everything the owner has approved will be built, as a plain-language
        band (for example 'Fri to Sun'), from the agents' recent throughput and the open queue.
        Returns status (ok, not_enough_data, empty, no_throughput), a ready-to-read message,
        throughput_per_day, queue length, needs-human issues stalling the queue, the band in days
        and dates, and amber when the finish is more than a week away. An empty queue carries a
        hint to approve more ideas."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_ship_clock(repo, deps.clock)

        result = await asyncio.to_thread(load)
        return ShipClockOut.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_unblock")
    async def get_unblock_tool() -> dict[str, Any]:
        """The Unblock desk: the few open GitHub issues only the owner can do (label
        needs-human, not parked), ranked by what they switch on per minute. Returns items
        (number, title, age_days, estimated minutes, kind decision or task, unlocks: titles of
        the work that stays dark until it is done) and a ready-to-read total line such as
        '3 things, about 25 minutes, would switch on X, Y and Z'. tinker_block (or null) is a
        read-only suggestion for when to do them: the best free 20-30 minute slot in the next
        7 days (start, end, issue numbers). GitHub trouble gives an empty list and an error
        text."""

        def busy() -> Any:
            with deps.open_repo() as repo:
                return read_busy(repo, deps.settings, deps.clock)

        result = await load_unblock(deps.settings, deps.clock.now(), await asyncio.to_thread(busy))
        return result.model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_shipped")
    async def get_shipped_tool(week: str | None = None) -> dict[str, Any]:
        """What the hub's builders shipped, as up to 8 plain sentences each with the page where
        it lives (link, may be null). Defaults to the latest week; pass an ISO week such as
        2026-W49 for an earlier one. Built every Sunday morning from the week's merged pull
        requests (chores, tests, docs and dependency bumps are left out). Returns week,
        items (area, sentence, link) and generated_at; the list is empty, not an error, before
        the first run or in a quiet week."""
        if week is not None and not re.match(WEEK_PATTERN, week):
            raise ValueError("week must look like 2026-W49")

        def load() -> Any:
            with deps.open_repo() as repo:
                return load_shipped(repo, week)

        result = await asyncio.to_thread(load)
        return ShippedOut.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_agent_yield")
    async def get_agent_yield_tool(days: int = 28) -> dict[str, Any]:
        """What the scheduled agents (autopilot, breakdown, ideas, janitor, merger) cost and
        shipped: per run the tokens in its window, merged PRs, closed and created issues,
        tokens per shipped item, an overlap flag (windows that overlap each other) and an
        idle_burn flag (tokens above the agent's 4-week median and nothing shipped); plus per
        agent and per week totals and tokens per merged PR. Always approximate (approximate:
        true): tokens are apportioned from hourly usage and include interactive sessions."""
        if not 1 <= days <= 365:
            raise ValueError("days must be between 1 and 365")

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_agent_yield(repo, deps.settings, deps.clock, days)

        result = await asyncio.to_thread(load)
        return AgentYieldResponse.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_taste")
    async def get_taste_tool() -> dict[str, Any]:
        """The owner's taste ledger: how past idea issues were treated (approved, rejected,
        parked, waiting) per theme with approval rate, sample size and a too_few flag, plus recent
        decisions with days waited and the owner's quote, and refreshed_at. Struck decisions are
        left out. Use it to propose ideas the owner is likely to approve."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_taste(repo)

        result = await asyncio.to_thread(load)
        return dict(result.model_dump(mode="json"))

    @mcp.tool(annotations=READ_ONLY, name="get_claude_usage")
    async def get_claude_usage_tool(
        granularity: str = "auto", start: str | None = None, end: str | None = None
    ) -> dict[str, Any]:
        """How much Claude Code was used: tokens (input, output, cache read, cache write) and an
        ESTIMATED cost in USD (price table, not the real bill; models without a price count as 0
        and have cost_estimated false). granularity is hour, day, week (Monday first), month or
        auto (hour up to 48 h, day up to 31 days, week up to about 6 months, else month); start and
        end are ISO datetimes (default: the last 7 days up to now; naive times are Copenhagen time).
        Returns buckets, totals, breakdowns by model, project and token kind, and headlines for
        this hour, this week and this month against the previous full one (change in percent, null
        when the previous is zero). For "how much did I use this week" read
        headlines.this_week."""
        try:
            first = datetime.datetime.fromisoformat(start) if start else None
            last = datetime.datetime.fromisoformat(end) if end else None
        except ValueError as exc:
            raise ValueError("start and end must be ISO 8601 datetimes") from exc

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_claude_usage(repo, deps.settings, deps.clock, granularity, first, last)

        result = await asyncio.to_thread(load)
        return ClaudeUsage.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_sleep")
    async def get_sleep_tool(days: int = 7) -> dict[str, Any]:
        """Garmin sleep hours per local day for the last `days` days (1-90, default 7), oldest
        first; null where Garmin has no value. With as_of and a stale flag."""
        if not 1 <= days <= 90:
            raise ValueError("days must be between 1 and 90")

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_sleep(repo, deps.settings, deps.clock, days)

        result = await asyncio.to_thread(load)
        return SleepOut.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_checkins")
    async def get_checkins_tool(days: int = 30) -> dict[str, Any]:
        """Daily mood and energy check-ins (1-5, optional short note) of the last `days` days
        (1-365, default 30), newest first, plus today's entry (null when not answered yet)."""
        if not 1 <= days <= 365:
            raise ValueError("days must be between 1 and 365")

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_checkins(repo, deps.settings, deps.clock, days)

        result = await asyncio.to_thread(load)
        return Checkins.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_budget_summary")
    async def get_budget_summary_tool() -> dict[str, Any]:
        """YNAB budget aggregates only (never individual transactions, payees or memos): month
        progress (day of month vs share of the budget spent), remaining per category group with
        its categories (overspent flagged), account balances and scheduled transactions in the
        next 14 days (amount and category only), in the budget's currency, with as_of and a
        stale flag. Empty and stale until the YNAB source has run."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_budget_summary(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        return Budget.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_lumps")
    async def get_lumps_tool() -> dict[str, Any]:
        """Lumpy months ahead: large irregular yearly outflows (insurance, car tax) projected
        into the next six months from the stored YNAB history. Per month a low/expected/high
        range and per-category detail (category, expected amount, evidence dates of last year's
        charge), the monthly set-aside, and a plain summary line. Category names, amounts and
        dates only, never payees or memos. state is no_data or insufficient_history (under 14
        months of history) when nothing can be projected."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_lumps(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        return Lumps.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_personal_inflation")
    async def get_personal_inflation_tool() -> dict[str, Any]:
        """The owner's own price index: Statistics Denmark's sub-indices weighted by the
        trailing 12 months of budget spending per category group (aggregates only, never payees
        or transactions). Gives personal vs headline 12-month change, each category's weight,
        price change and contribution, whether its monthly allowance fell behind its price
        index, and a one-line summary. state is no_mapping or no_data when it cannot be
        computed yet; includes the source attribution, as_of and a stale flag."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_personal_inflation(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        return Inflation.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_subscriptions")
    async def get_subscriptions_tool() -> dict[str, Any]:
        """Recurring charges found in the budget (monthly or yearly): amount, cadence, next
        charge, whether the price changed recently (with the previous price) and when the service
        was last used (`last_used`, `unknown` for a service the hub cannot observe; `unused_days`
        and `not_used_in_60_days` when 60+ days). Includes a monthly total line. Payee names are
        included here only: no other budget tool returns them. Facts only, no advice."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_subscriptions(repo, deps.settings, deps.clock)

        result = await asyncio.to_thread(load)
        return Subscriptions.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_day_kinds(
        from_date: str | None = None, to_date: str | None = None
    ) -> dict[str, Any]:
        """Whether each day from `from_date` to `to_date` (YYYY-MM-DD, defaults: today and 30
        days later, at most 366 days) is a workday, weekend, public holiday (with its Danish
        name) or bridge day (klemmedag, a workday between a holiday and a weekend)."""
        try:
            start = datetime.date.fromisoformat(from_date) if from_date else None
            end = datetime.date.fromisoformat(to_date) if to_date else None
        except ValueError:
            raise ValueError("from_date and to_date must be YYYY-MM-DD") from None
        with deps.open_repo() as repo:
            result = await build_day_kinds(repo, deps.settings, deps.clock, start, end)
        return result.model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_bridge_days() -> dict[str, Any]:
        """Bridge days (klemmedage) of the next 12 months that are free in the calendar, most days
        off first: each has `date`, `days_off` (consecutive days off if you take it off), the
        block start and end, a ready `text` ("Fri 14 May is a bridge day: take it off and get 4
        days") and `calendar_checked` (false beyond the synced calendar window, treated as
        free). `line` is the best one within 8 weeks, null when there is none."""
        with deps.open_repo() as repo:
            result = await build_bridge_days(repo, deps.settings, deps.clock)
        return result.model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="get_commute")
    async def get_commute_tool(days: int = 14) -> dict[str, Any]:
        """Drive times between home and work from the last `days` days (1-90, default 14), per
        direction (home_to_work, work_to_home): the latest sample, the typical (median) travel
        seconds per weekday (0 = Monday) and hour of day (typical) and per 30-minute slot
        (typical_slots), and the slowest sample, plus typical_now, delta_seconds, age_minutes,
        live (latest sample under 20 minutes old), verdict (learning, normal, slower,
        much_slower, lighter; null when not live) and next_typical (what the next commute window
        usually takes and its worst half hour), with as_of and a stale flag. Each direction also
        has `cause` (why a slow drive is slow, "no known cause" when nothing matches, null when
        the drive is not slow) and `minutes_lost`. `detours` lists errands that cost almost
        nothing on today's drive home (place, tasks, extra_minutes, stop); empty when none."""
        if not 1 <= days <= 90:
            raise ValueError("days must be between 1 and 90")

        def load() -> tuple[Any, dict[str, Any], str | None, list[Any]]:
            with deps.open_repo() as repo:
                status = repo.get_status("commute")
                error = status.last_error if status else None
                found = get_commute(repo, deps.settings, deps.clock, days)
                causes = commute_causes(repo, deps.settings, found) if found else {}
                detours = build_detours(repo, deps.settings, deps.clock)
                return found, causes, error, detours

        result, causes, last_error, detours = await asyncio.to_thread(load)
        if result is None:
            unavailable: dict[str, Any] = {"available": False, "reason": "no commute data yet"}
            if last_error:
                unavailable["last_error"] = last_error
            return unavailable
        data = Commute.from_result(result, causes).model_dump(mode="json")
        data["detours"] = [d.model_dump(mode="json") for d in detours]
        if last_error:
            data["last_error"] = last_error
        return data

    @mcp.tool(annotations=READ_ONLY, name="get_commute_causes")
    async def get_commute_causes_tool(weeks: int = 8) -> list[dict[str, Any]]:
        """Why drives were slow: explained slow drives of the last `weeks` weeks (1-52, default 8)
        grouped by cause, most frequent first. Each has `cause` (venue such as Gigantium, or
        weather, day_kind, none for "no known cause"), `kind`, `count`, `avg_minutes_lost`,
        `last_seen` and `repeat` (true from 3 occurrences). Empty list when there is no history."""
        if not 1 <= weeks <= 52:
            raise ValueError("weeks must be between 1 and 52")

        def load() -> list[CauseOut]:
            with deps.open_repo() as repo:
                return [CauseOut(**vars(c)) for c in get_commute_causes(repo, deps.clock, weeks)]

        return [c.model_dump(mode="json") for c in await asyncio.to_thread(load)]

    @mcp.tool(annotations=READ_ONLY)
    async def get_server_health_status() -> dict[str, Any]:
        """Health of the home server and the hub: overall status (ok, warn, critical), a list of
        problems (disk nearly full, old backup, low memory, stale metrics or sources), the latest
        host metrics, and as_of with a stale flag. Never unavailable: no data yet is a warn."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_server_health(repo, deps.settings, deps.clock, deps.sources())

        result = await asyncio.to_thread(load)
        return ServerHealth.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_squeeze() -> dict[str, Any]:
        """How squeezed the home server is: the newest memory/IO pressure, swap and agent numbers
        (`pressure`), the Docker build cache and per-container memory against its limit
        (`ledger`, null until the daily sampler has run), the 7-day swap and build cache `trend`,
        and `verdict` (the top squeezer, such as swap or build cache, with its cheapest fix; null
        when the box is healthy). Numbers and container names only."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_squeeze(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_runway() -> list[dict[str, Any]]:
        """How many days until something on the home server runs out or expires, most urgent
        first: HTTPS certificate, disk space (trend to 90 % full), backup age, Google OAuth token,
        Garmin session, StoryGraph cookie. Each item has name, days_left (null when unknown, then
        see reason), renew_hint (how to renew) and urgent (under the warning threshold)."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return runway(repo, deps.settings, deps.clock)

        items = await asyncio.to_thread(load)
        return [RunwayItemOut.from_item(i).model_dump(mode="json") for i in items]

    @mcp.tool(annotations=READ_ONLY)
    async def get_data_diet() -> dict[str, Any]:
        """Data diet: how fast the database grows and what that means for backups. A linear fit
        over the weekly table-size samples gives the database size at a 90 day horizon with a
        band, the nightly dump size, the estimated restore time ('backup grows to X GB by <month>,
        restore takes about Y minutes') and the three heaviest high-frequency tables or sources.
        Fewer than three samples says 'not enough data'."""

        def load() -> Any:
            with deps.open_repo() as repo:
                return load_data_diet(repo, deps.clock.now())

        return DataDietOut.from_result(await asyncio.to_thread(load)).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY)
    async def get_today(date: str | None = None) -> dict[str, Any]:
        """One day (ISO date, default today at home) as a merged timeline of calendar events and
        tasks in time order: overdue tasks, all-day events, timed items, then tasks without a
        time. Also tomorrow's first items, today's weather, and per-source freshness."""
        day = datetime.date.fromisoformat(date) if date else None

        def load() -> Any:
            with deps.open_repo() as repo:
                return get_day(repo, deps.settings, deps.clock, day)

        result = await asyncio.to_thread(load)
        return Today.from_result(result).model_dump(mode="json")

    @mcp.tool(annotations=READ_ONLY, name="upcoming_birthdays")
    async def upcoming_birthdays_tool(within_days: int = 14) -> list[dict[str, Any]]:
        """Birthdays in the next `within_days` days (0-366, default 14), soonest first: name,
        date, days_until (0 = today), turning (age, when the birth year is known), notes and the
        open gift ideas. An empty list means none are coming up."""
        if not 0 <= within_days <= 366:
            raise ValueError("within_days must be between 0 and 366")

        def load() -> list[dict[str, Any]]:
            with deps.open_repo() as repo:
                found = upcoming_birthdays(repo, deps.settings, deps.clock, within_days)
                return [
                    {
                        "name": b.name,
                        "date": b.date.isoformat(),
                        "days_until": b.days_until,
                        "turning": b.turning,
                        "notes": b.notes,
                        "gift_ideas": b.gift_ideas,
                    }
                    for b in found
                ]

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def add_birthday(
        name: str, month: int, day: int, year: int | None = None, notes: str | None = None
    ) -> dict[str, Any]:
        """WRITE: store a new person's birthday (month 1-12, day 1-31, optional birth year and
        notes). Not read-only, but it only adds a row; it never changes or deletes anything."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                try:
                    person = repo.add_person(name, month, day, year, notes, deps.clock.now())
                except ValueError as exc:
                    raise ToolError(str(exc)) from None
                repo.session.commit()
                return {"id": person.id, "name": person.name, "month": month, "day": day}

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def add_gift_idea(person: str, text: str) -> dict[str, Any]:
        """WRITE: note a gift idea for a stored person. `person` is matched by name, ignoring
        case (the full name, or a part of it when that is unique). An unknown or ambiguous name
        is an error that lists the candidates. Not read-only, but it only adds a row."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                match = _match_person(repo.list_people(), person)
                try:
                    gift = repo.add_gift_idea(match.id, text, deps.clock.now())
                except ValueError as exc:
                    raise ToolError(str(exc)) from None
                repo.session.commit()
                return {"id": gift.id, "person": match.name, "text": gift.text}

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=READ_ONLY, name="get_goal_progress")
    async def get_goal_progress_tool() -> list[dict[str, Any]]:
        """Progress of every active goal against its pace: progress, target, fraction,
        expected_fraction (share of the period elapsed), projected_total, days_left and a status
        (done, ahead, on_pace, behind). Metrics are computed from stored data (films watched,
        books borrowed) or from manual entries; stale means the source has no data yet. An empty
        list means no goals are set."""

        def load() -> list[dict[str, Any]]:
            with deps.open_repo() as repo:
                goals = get_goal_progress(repo, deps.settings, deps.clock)
                return [GoalProgressOut.from_result(g).model_dump(mode="json") for g in goals]

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def add_wish(name: str, price: int, link: str | None = None) -> dict[str, Any]:
        """WRITE: park something you want to buy in the cooling-off drawer. `price` is whole
        kroner (0-1,000,000), `link` an optional http(s) URL. The decision day is today plus
        the cooling-off period (14 days by default). Not read-only, but it only adds a row."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                try:
                    return add_cooling_wish(
                        repo, deps.settings, deps.clock, WishIn(name=name, price=price, link=link)
                    )
                except ValueError as exc:
                    raise ToolError(str(exc)) from None

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def answer_wish(wish_id: int, answer: str) -> dict[str, Any]:
        """WRITE: answer a cooling-off item (id from list_wishes): `buy`, `drop` (counts as
        saved) or `wait` (asks again after another cooling-off period). An item can only be
        answered once with buy or drop."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                try:
                    return answer_cooling_wish(repo, deps.settings, deps.clock, wish_id, answer)
                except UnknownWish:
                    raise ToolError(f"no wish with id {wish_id}") from None
                except AlreadyDecided:
                    raise ToolError("that wish is already decided") from None
                except ValueError as exc:
                    raise ToolError(str(exc)) from None

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=READ_ONLY)
    async def get_facts() -> dict[str, Any]:
        """Facts ledger ("what the hub believes"): every personal assumption the hub runs on
        (home, timezone, work hours, commute, bin schedule, thresholds, ...) with where it
        lives, what depends on it, when it was last confirmed, when it is due for review and a
        `due` flag. A fact never confirmed counts as due. Confirming is done in the web app."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_facts(repo, deps.clock.now(), deps.settings)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def get_worth_it() -> dict[str, Any]:
        """ "Worth it?": the next past purchase to ask about (transaction id, date, amount in
        kroner, category, days ago; `card` is null when nothing is due) and how many purchases
        you answered yes, meh and no. At most one card per week, and only for purchases at
        least three weeks old above the configured amount in the configured categories."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_worth_it(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=READ_ONLY)
    async def list_wishes() -> dict[str, Any]:
        """The cooling-off drawer: open items (each with its decision day and a `due` flag) and
        the ones already decided (buy or drop)."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                return build_wishes_out(repo, deps.settings, deps.clock)

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def add_goal(
        name: str,
        target: float,
        period_start: datetime.date,
        period_end: datetime.date,
        metric: str = "manual",
        unit: str | None = None,
    ) -> dict[str, Any]:
        """WRITE: set a goal for a period (ISO dates, period_end after period_start, target > 0).
        `metric` is `manual` (progress is logged with add_goal_entry), `films_watched` or
        `library_loans`. Not read-only, but it only adds a row."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                try:
                    goal = repo.add_goal(
                        name, metric, target, unit, period_start, period_end, deps.clock.now()
                    )
                except ValueError as exc:
                    raise ToolError(str(exc)) from None
                repo.session.commit()
                return {"id": goal.id, "name": goal.name, "metric": goal.metric}

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def add_goal_entry(
        goal_id: int,
        amount: float,
        entry_date: datetime.date | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """WRITE: log progress on a `manual` goal (amount to add, date defaults to today).
        Entries on goals with a built-in metric are an error. Not read-only, but it only adds
        a row."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                when = entry_date or deps.clock.now().date()
                try:
                    entry = repo.add_goal_entry(goal_id, amount, when, note)
                except ValueError as exc:
                    raise ToolError(str(exc)) from None
                repo.session.commit()
                return {"id": entry.id, "goal_id": goal_id, "amount": entry.amount}

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=READ_ONLY)
    async def list_tripwires(state: str = "open") -> dict[str, Any]:
        """Tripwires ("tell me when X crosses Y"): `state` is `open` (armed) or `fired`.
        Also returns the vocabulary of sources, fields and comparators add_tripwire accepts."""

        def load() -> dict[str, Any]:
            with deps.open_repo() as repo:
                try:
                    found = repo.list_tripwires(state)
                except ValueError as exc:
                    raise ToolError(str(exc)) from None
                return {
                    "tripwires": [
                        TripwireOut.from_tripwire(t).model_dump(mode="json") for t in found
                    ],
                    "vocabulary": vocabulary(),
                }

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def add_tripwire(
        text: str, predicate: dict[str, Any], rearm: bool = False
    ) -> dict[str, Any]:
        """WRITE: arm a tripwire that fires when a value crosses a threshold. `predicate` is
        {"source", "field", "comparator", "threshold", "for_hours"?} from the vocabulary in
        list_tripwires, for example {"source": "fuel", "field": "petrol_dkk_per_liter",
        "comparator": "<", "threshold": 13}. `rearm` lets it fire again after 24 hours. Not
        read-only, but it only adds a row."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                try:
                    tripwire = create_tripwire(repo, text, predicate, rearm, deps.clock.now())
                except PredicateError as exc:
                    raise ToolError(str(exc)) from None
                repo.session.commit()
                return TripwireOut.from_tripwire(tripwire).model_dump(mode="json")

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def log_papercut(
        text: str | None = None,
        screen: str | None = None,
        card: str | None = None,
        device_kind: str | None = None,
        build_version: str | None = None,
    ) -> dict[str, Any]:
        """WRITE: log a papercut, a one-line "this annoyed me" about the hub or its screens.
        Everything is optional (an empty note is fine); `screen` and `card` say where it happened.
        Recurring papercuts become backlog issues. Not read-only, but it only adds a row."""

        def save() -> dict[str, Any]:
            body = PapercutIn(
                text=text,
                screen=screen,
                card=card,
                device_kind=device_kind,
                build_version=build_version,
            )
            with deps.open_repo() as repo:
                found = log_papercut_row(repo, body, deps.clock.now())
                repo.session.commit()
                return PapercutOut.from_papercut(found).model_dump(mode="json")

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def cancel_tripwire(tripwire_id: int) -> dict[str, Any]:
        """WRITE: cancel a tripwire so it never fires again. The row is kept, not deleted."""

        def save() -> dict[str, Any]:
            with deps.open_repo() as repo:
                if not repo.cancel_tripwire(tripwire_id, deps.clock.now()):
                    raise ToolError(f"unknown tripwire: {tripwire_id}")
                repo.session.commit()
                return {"id": tripwire_id, "cancelled": True}

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=READ_ONLY)
    async def get_meal_plan(week: str | None = None) -> dict[str, Any]:
        """The dinner plan of an ISO week (`2026-W51`, default: this week) with all recipes and
        the merged grocery list the week needs. Use it before suggesting meals: the recipes (with
        their notes, such as diet or household size) are the cookbook to choose from."""

        def load() -> dict[str, Any]:
            wk = week or current_week(deps.settings, deps.clock.now())
            with deps.open_repo() as repo:
                try:
                    start, end = week_range(wk)
                except ValueError as exc:
                    raise ToolError(str(exc)) from None
                meals = MealsRepo(repo.session)
                return {
                    "week": wk,
                    "plan": [
                        PlanOut.of(e).model_dump(mode="json") for e in meals.get_plan(start, end)
                    ],
                    "recipes": [
                        RecipeOut.of(r).model_dump(mode="json") for r in meals.list_recipes()
                    ],
                    "grocery": [
                        {"name": i.name, "qty": i.qty, "unit": i.unit, "text": item_text(i)}
                        for i in week_items(repo, wk)
                    ],
                }

        return await asyncio.to_thread(load)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def add_recipe(
        name: str,
        servings: int,
        ingredients: list[dict[str, Any]] | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        """WRITE: add an own recipe. `ingredients` is a list of {"name", "qty", "unit"?}; `notes`
        is free text (diet, household size, method). Not read-only, but it only adds a row."""

        def save() -> dict[str, Any]:
            try:
                body = RecipeIn(
                    name=name,
                    servings=servings,
                    ingredients=[IngredientModel(**i) for i in ingredients or []],
                    notes=notes,
                )
            except ValueError as exc:
                raise ToolError(str(exc)) from None
            with deps.open_repo() as repo:
                found = MealsRepo(repo.session).add_recipe(
                    body.name,
                    body.servings,
                    [Ingredient(i.name, i.qty, i.unit) for i in body.ingredients],
                    body.notes,
                )
                repo.session.commit()
                return RecipeOut.of(found).model_dump(mode="json")

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def plan_meal(
        date: str, recipe_id: int | None = None, free_text: str | None = None
    ) -> dict[str, Any]:
        """WRITE: set the dinner of a day (`date` as YYYY-MM-DD) to a recipe id from get_meal_plan,
        to free text ("takeaway"), or both; it replaces what was planned that day. Not
        read-only, but it only sets one plan row."""

        def save() -> dict[str, Any]:
            try:
                day = datetime.date.fromisoformat(date)
            except ValueError:
                raise ToolError(f"not a date (expected YYYY-MM-DD): {date}") from None
            text = free_text.strip() if free_text else None
            if recipe_id is None and not text:
                raise ToolError("give a recipe_id or free_text")
            with deps.open_repo() as repo:
                try:
                    entry = MealsRepo(repo.session).set_plan(day, recipe_id, text or None)
                except UnknownRecipeError:
                    raise ToolError(f"unknown recipe: {recipe_id}") from None
                repo.session.commit()
                return PlanOut.of(entry).model_dump(mode="json")

        return await asyncio.to_thread(save)

    @mcp.tool(annotations=ADDITIVE_WRITE)
    async def push_grocery_list(week: str | None = None) -> dict[str, Any]:
        """WRITE: create one Todoist task per grocery item of the week's dinner plan (`week` as
        2026-W51, default: this week). Items already pushed for that week are skipped, so it is
        safe to call again after changing the plan. Not read-only: it adds tasks in Todoist."""
        wk = week or current_week(deps.settings, deps.clock.now())
        try:
            week_range(wk)
        except ValueError as exc:
            raise ToolError(str(exc)) from None

        with deps.open_repo() as repo:
            try:
                result = await push_grocery(repo, deps.settings, deps.clock.now(), wk)
            except GroceryNotConfigured:
                raise ToolError("todoist is not configured") from None
            except TodoistWriteError:
                raise ToolError("todoist request failed") from None
        return {"week": result.week, "created": result.created, "skipped": result.skipped}

    return mcp


def build_mcp_app(mcp: MCPServer, settings: Settings) -> Starlette:
    """Streamable-HTTP ASGI app serving the endpoint at "/" of the sub-app it is mounted as."""
    # DNS-rebinding protection: only the configured hostnames (any port) may be used as Host.
    # The bare name covers a Host header without a port, "name:*" any port.
    allowed = [
        entry for h in settings.allowed_host_list for entry in ((h,) if ":" in h else (h, f"{h}:*"))
    ]
    return mcp.streamable_http_app(
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=allowed
        ),
    )
