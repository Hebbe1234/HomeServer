from dataclasses import asdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.api.rhythms import RhythmOut
from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository
from homeserver.weekly_review import WeeklyReview, get_weekly_review

router = APIRouter()

GUIDANCE = (
    "Write the weekly review from `sections` (this_week, previous_week, delta per metric). "
    "The hub only assembles numbers and does not call an LLM itself; you write the text. "
    "Use this fixed template so weeks stay comparable, in this order, skipping sections that "
    "are absent: Activities, Sleep, Tasks, Calendar, Spending, Weather, Library, Dev activity, "
    'Presence (days out of the house, longest indoor streak), Mood, then "Tasks you keep '
    'postponing" from `graveyard` when present (the top 5 stuck tasks, plus the label and '
    "project with the highest reschedule rate; suggest shrinking, delegating or burying each). "
    "Add the `forecast_line` (which weather model was most accurate at home) as one line under "
    "Weather when present. List `overdue_rhythms` (things you do at a steady interval that "
    'are overdue, at most 3) as one row "Overdue rhythms" when present. Put a short '
    "free-form commentary on top, then the sections. "
    "Add `quest_line` (side quests done this month, with the last stamp) as one line when "
    "present, `bridge_line` (free bridge days ahead and the days off each gives) as one row "
    "when present, and `horizon_line` (the longest stretch with nothing to look forward to) as one "
    "row when present. Add `triage_line` (tasks triaged in the evening and how many were "
    "buried) as one line under Tasks when present, and `third_time_line` (answers to the "
    "third-time stop card) as one line next to the postponing graveyard when present. "
    "When `inbox` is not empty add a section "
    '"From your inbox": the shared links and notes still unprocessed after more than a day '
    "(`inbox_total` counts all of them, `inbox` lists the oldest five); suggest turning each "
    "into a task, archiving or dismissing it. Keep it to about "
    "300 words, short, plain and pattern-oriented: name what changed against the week before "
    "and what repeats, not every number. A null delta means the previous week is unknown. "
    "Say which sections are missing and why, using `sources_missing` (a source had no data in "
    "the week or was not fetched to its end). Repeat each line of `notes` (days of a source left "
    "out because its data was incomplete) as a short footnote. "
    "Add `nature_line` (a notable bird sighting near home, logged in the last two weeks) as "
    'one row "Nature" when present. '
    "Add `errata_line` (claims the hub made that turned out wrong this week) as one short line "
    "when present, so the owner knows what not to trust. "
    "Add `novelty_line` (how new the last 30 days were and the stalest area) as one line "
    "when present. "
    "Add `line_line` (a verdict on the home internet line: evening slowdowns and outages, only "
    'present when the line was bad) as one row "Line" when present. '
    "Add `fjord_line` (last month's highest and lowest fjord level and water temperature) as one "
    "line when present; it appears only in the first review of a month. "
    "Add `plans_line` (the price tags of the coming week's events against the money left in the "
    "discretionary budget categories) as one line under Spending when present. "
    "Add `subscription_lines` (subscriptions whose price changed and ones not used in 60 days, "
    'first review of a month only) as rows under Spending, headed "Subscriptions", facts only, '
    "no advice, when present. "
    "Add `worth_it_lines` (per spending category, how many past purchases the owner answered "
    '"worth it", shown from five answers and only in the first review of a month) as one row '
    'each under Spending, headed "Worth it?", when present. '
    "Add `almanac_lines` (Danish admin dates, such as tax deadlines, due within 30 days and not "
    'dismissed) as rows under "Coming up" when present. '
    "Add `company_line` (evenings with company this week against the owner's own median) as one "
    "line when present, and `company_nudge` (a quiet stretch and the Circle person longest unseen) "
    "as one gentle sentence when present; never guess at who the visitors were. "
    "Add `dead_series` (at most two recurring calendar series that are dying quietly, each with "
    '`name` and an `evidence` line) as one row each headed "Series going quiet" when present; '
    "the owner answers keep, fortnightly or end on the Admin page. "
    "Add `lumps_line` (the next month with a big yearly expense, such as insurance, and what to "
    "set aside each month) as one line under Spending when present. "
    "Add `squeeze_line` (what is squeezing the home server most, such as swap or the Docker "
    'build cache, and the cheapest fix) as one row "Server squeeze" when present. '
    "Add `folketing_line` (Danish Parliament bills touching the owner's topics that moved to a "
    'new stage this week; source Folketinget) as one row "Folketinget" when present. '
    "Add `margin_line` (how many waking hours the week left free, against a normal week) as one "
    "line when present. "
    "Add `wish_line` (what the owner asked the hub for that it could not give, and any silently "
    'broken tool) as one row "Asked but missing" when present. '
    "Add `saved_line` (what the owner saved by dropping things in the cooling-off drawer, this "
    'week and in total) as one row "Saved by waiting" when present. '
    "Add `unusual_line` (the week's day furthest from the climate normal) as one row "
    '"Most unusual day" when present. '
    "Add `priorities_line` (hours per life area last month against the goals set; first review "
    'of a month only) as one section "Stated versus lived", numbers only, no verdict. '
    "Add `ship_line` (when everything the owner approved will be built, from the agents' recent "
    "throughput) as one line when present. "
    "Add `inflation_line` (the owner's own 12-month price rise against the headline) as one line "
    "when present. "
    "Add `papercut_line` (how many papercuts the owner logged this week and how many are "
    'recurring) as one row "Papercuts" when present. '
    "Add `slow_drive_line` (the top repeat causes of slow drives with average minutes lost) as "
    'one row "Slow drives" when present. '
    "Add `circle` (people you have not seen for much longer than usual, at most 3, with free "
    'slots this week) as rows under "Circle" using each row\'s `line` as written; only mention '
    "the people, never suggest contacting anyone automatically. "
    "Add `yield_line` (what each scheduled agent cost in tokens and shipped last week, "
    'approximate) as one row "Agent yield" when present, with its idle-burn count as written. '
    "Add `shipped` (plain sentences about what the builders shipped this week) as a section "
    '"Shipped this week", one bullet per sentence, only when the list is not empty. '
    "Add `dark_launch_line` (features built but not running that newly went dark or came on "
    'since last week) as one row "Built, not running" when present. '
    "End with a few questions to reflect on."
)


class MetricOut(BaseModel):
    this_week: float | None
    previous_week: float | None
    delta: float | None


class StuckTaskOut(BaseModel):
    id: str
    content: str
    postponements: int


class WorstRateOut(BaseModel):
    key: str
    tasks: int
    postponements: int
    rate: float


class GraveyardOut(BaseModel):
    tasks: list[StuckTaskOut]
    top_label: WorstRateOut | None
    top_project: WorstRateOut | None


class InboxItemOut(BaseModel):
    id: int
    kind: str
    text: str | None
    url: str | None
    age_days: int


class CircleRowOut(BaseModel):
    name: str
    weeks_since: int
    typical_gap_weeks: int
    ratio: float
    free_slots: list[str]
    line: str


class DeadSeriesRowOut(BaseModel):
    series_id: str
    name: str
    evidence: str


class WeeklyReviewOut(BaseModel):
    week_start: date
    week_end: date
    sections: dict[str, dict[str, MetricOut]]
    sources_missing: list[str]
    graveyard: GraveyardOut | None = None
    forecast_line: str | None = None
    overdue_rhythms: list[RhythmOut] = []
    quest_line: str | None = None
    horizon_line: str | None = None
    notes: list[str] = []
    triage_line: str | None = None
    inbox: list[InboxItemOut] = []
    inbox_total: int = 0
    bridge_line: str | None = None
    nature_line: str | None = None
    errata_line: str | None = None
    novelty_line: str | None = None
    fjord_line: str | None = None
    margin_line: str | None = None
    wish_line: str | None = None
    saved_line: str | None = None
    unusual_line: str | None = None
    priorities_line: str | None = None
    ship_line: str | None = None
    inflation_line: str | None = None
    papercut_line: str | None = None
    slow_drive_line: str | None = None
    circle: list[CircleRowOut] = []
    yield_line: str | None = None
    shipped: list[str] = []
    line_line: str | None = None
    plans_line: str | None = None
    worth_it_lines: list[str] = []
    almanac_lines: list[str] = []
    company_line: str | None = None
    company_nudge: str | None = None
    dead_series: list[DeadSeriesRowOut] = []
    third_time_line: str | None = None
    lumps_line: str | None = None
    dark_launch_line: str | None = None
    squeeze_line: str | None = None
    folketing_line: str | None = None
    subscription_lines: list[str] = []

    @classmethod
    def from_result(cls, result: WeeklyReview) -> "WeeklyReviewOut":
        return cls(
            week_start=result.week_start,
            week_end=result.week_end,
            sections={
                name: {m: MetricOut(**vars(v)) for m, v in metrics.items()}
                for name, metrics in result.sections.items()
            },
            sources_missing=result.sources_missing,
            graveyard=GraveyardOut.model_validate(asdict(result.graveyard))
            if result.graveyard
            else None,
            forecast_line=result.forecast_line,
            overdue_rhythms=[RhythmOut(**vars(r)) for r in result.overdue_rhythms],
            quest_line=result.quest_line,
            horizon_line=result.horizon_line,
            notes=result.notes,
            triage_line=result.triage_line,
            inbox=[InboxItemOut(**vars(i)) for i in result.inbox],
            inbox_total=result.inbox_total,
            bridge_line=result.bridge_line,
            nature_line=result.nature_line,
            errata_line=result.errata_line,
            novelty_line=result.novelty_line,
            fjord_line=result.fjord_line,
            margin_line=result.margin_line,
            wish_line=result.wish_line,
            saved_line=result.saved_line,
            unusual_line=result.unusual_line,
            priorities_line=result.priorities_line,
            ship_line=result.ship_line,
            inflation_line=result.inflation_line,
            papercut_line=result.papercut_line,
            slow_drive_line=result.slow_drive_line,
            circle=[CircleRowOut(**vars(r)) for r in result.circle],
            yield_line=result.yield_line,
            shipped=result.shipped,
            line_line=result.line_line,
            plans_line=result.plans_line,
            worth_it_lines=result.worth_it_lines,
            almanac_lines=result.almanac_lines,
            company_line=result.company_line,
            company_nudge=result.company_nudge,
            dead_series=[DeadSeriesRowOut(**r) for r in result.dead_series],
            third_time_line=result.third_time_line,
            lumps_line=result.lumps_line,
            dark_launch_line=result.dark_launch_line,
            squeeze_line=result.squeeze_line,
            folketing_line=result.folketing_line,
            subscription_lines=result.subscription_lines,
        )


def build_weekly_review(
    repo: Repository, settings: Settings, clock: Clock, week_start: date | None
) -> WeeklyReviewOut:
    """Raises ValueError for a week_start that is not a Monday or lies in the future."""
    return WeeklyReviewOut.from_result(get_weekly_review(repo, settings, clock, week_start))


@router.get("/weekly-review")
def weekly_review(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    week_start: Annotated[date | None, Query(description="Monday; default last full week")] = None,
) -> WeeklyReviewOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    try:
        return build_weekly_review(repo, settings, clock, week_start)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
