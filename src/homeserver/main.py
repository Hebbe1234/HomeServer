import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from homeserver.agent_ship_event_job import make_agent_ship_event_job
from homeserver.almanac_job import make_almanac_verification_job
from homeserver.api.activities import router as activities_router
from homeserver.api.admin import router as admin_router
from homeserver.api.admin_tap import router as admin_tap_router
from homeserver.api.agent_gate import router as agent_gate_router
from homeserver.api.agent_yield import router as agent_yield_router
from homeserver.api.almanac import router as almanac_router
from homeserver.api.arr import router as arr_router
from homeserver.api.attention import router as attention_router
from homeserver.api.auth import router as auth_router
from homeserver.api.autopsy import router as autopsy_router
from homeserver.api.backlog import router as backlog_router
from homeserver.api.birthdays import router as birthdays_router
from homeserver.api.books import router as books_router
from homeserver.api.bridge_days import router as bridge_days_router
from homeserver.api.brief import router as brief_router
from homeserver.api.budget import router as budget_router
from homeserver.api.capture import RATE_MAX as CAPTURE_RATE_MAX
from homeserver.api.capture import RATE_WINDOW as CAPTURE_RATE_WINDOW
from homeserver.api.capture import router as capture_router
from homeserver.api.checkin import router as checkin_router
from homeserver.api.circle import router as circle_router
from homeserver.api.claude_usage import router as claude_usage_router
from homeserver.api.commute import router as commute_router
from homeserver.api.company import router as company_router
from homeserver.api.contrarian import router as contrarian_router
from homeserver.api.cooling_off import router as cooling_off_router
from homeserver.api.dark_launches import router as dark_launches_router
from homeserver.api.day_kinds import router as day_kinds_router
from homeserver.api.dead_series import router as dead_series_router
from homeserver.api.detour import router as detour_router
from homeserver.api.dev_activity import router as dev_activity_router
from homeserver.api.edition import router as edition_router
from homeserver.api.engine import router as engine_router
from homeserver.api.errata import router as errata_router
from homeserver.api.events import router as events_router
from homeserver.api.exposure import router as exposure_router
from homeserver.api.facts import router as facts_router
from homeserver.api.feed import router as feed_router
from homeserver.api.film_night import router as film_night_router
from homeserver.api.films import router as films_router
from homeserver.api.fjord import router as fjord_router
from homeserver.api.folketing import router as folketing_router
from homeserver.api.fresh_start import router as fresh_start_router
from homeserver.api.fuel import router as fuel_router
from homeserver.api.gap_reads import router as gap_reads_router
from homeserver.api.garmin_sleep import router as garmin_sleep_router
from homeserver.api.goals import router as goals_router
from homeserver.api.guest_mode import router as guest_mode_router
from homeserver.api.homework import router as homework_router
from homeserver.api.horizon import router as horizon_router
from homeserver.api.inflation import router as inflation_router
from homeserver.api.layout import router as layout_router
from homeserver.api.library import router as library_router
from homeserver.api.light import make_weekly_job as make_light_job
from homeserver.api.light import router as light_router
from homeserver.api.line import router as line_router
from homeserver.api.meals import router as meals_router
from homeserver.api.media import router as media_router
from homeserver.api.meter import router as meter_router
from homeserver.api.moot import router as moot_router
from homeserver.api.nature import router as nature_router
from homeserver.api.network import router as network_router
from homeserver.api.news import router as news_router
from homeserver.api.night_shift import router as night_shift_router
from homeserver.api.notes import router as notes_router
from homeserver.api.novelty import router as novelty_router
from homeserver.api.oauth_google import PROVIDER as GOOGLE_PROVIDER
from homeserver.api.oauth_google import router as oauth_google_router
from homeserver.api.papercuts import router as papercuts_router
from homeserver.api.parcels import router as parcels_router
from homeserver.api.pencilled import make_weekly_job as make_pencilled_job
from homeserver.api.pencilled import router as pencilled_router
from homeserver.api.people import router as people_router
from homeserver.api.pet import router as pet_router
from homeserver.api.pocket import router as pocket_router
from homeserver.api.podcast import router as podcast_router
from homeserver.api.presence import router as presence_router
from homeserver.api.prices import router as prices_router
from homeserver.api.priorities import router as priorities_router
from homeserver.api.pruning import router as pruning_router
from homeserver.api.reading_list import router as reading_list_router
from homeserver.api.reentry import router as reentry_router
from homeserver.api.retyped import router as retyped_router
from homeserver.api.rhythms import router as rhythms_router
from homeserver.api.sealed import router as sealed_router
from homeserver.api.search import router as search_router
from homeserver.api.series import router as series_router
from homeserver.api.server_health import router as server_health_router
from homeserver.api.shelf_trim import router as shelf_trim_router
from homeserver.api.ship_clock import router as ship_clock_router
from homeserver.api.shipped import router as shipped_router
from homeserver.api.sky import router as sky_router
from homeserver.api.source_badges import router as source_badges_router
from homeserver.api.sources import router as sources_router
from homeserver.api.squeeze import router as squeeze_router
from homeserver.api.standing_orders import router as standing_orders_router
from homeserver.api.stockpile import router as stockpile_router
from homeserver.api.streaming import router as streaming_router
from homeserver.api.subscriptions import router as subscriptions_router
from homeserver.api.tap import router as tap_router
from homeserver.api.tasks import router as tasks_router
from homeserver.api.taste import router as taste_router
from homeserver.api.timeline import router as timeline_router
from homeserver.api.today import router as today_router
from homeserver.api.trips import router as trips_router
from homeserver.api.tripwires import router as tripwires_router
from homeserver.api.ui_engagement import make_weekly_job as make_ui_engagement_job
from homeserver.api.ui_engagement import router as ui_engagement_router
from homeserver.api.ui_events import RATE_MAX_BATCHES, RATE_WINDOW
from homeserver.api.ui_events import make_cleanup as make_ui_event_cleanup
from homeserver.api.ui_events import router as ui_events_router
from homeserver.api.unblock import router as unblock_router
from homeserver.api.weather import router as weather_router
from homeserver.api.week_margin import router as week_margin_router
from homeserver.api.weekly_review import router as weekly_review_router
from homeserver.api.welfare import router as welfare_router
from homeserver.api.what_next import router as what_next_router
from homeserver.api.whats_on import router as whats_on_router
from homeserver.api.wish_log import router as wish_log_router
from homeserver.api.worth_it import router as worth_it_router
from homeserver.autopsy_job import make_autopsy_job
from homeserver.backlog_job import make_backlog_job
from homeserver.box_pet_job import make_box_pet_job
from homeserver.capture_archive import make_capture_archiver
from homeserver.company_job import make_company_job
from homeserver.contrarian_job import make_contrarian_job
from homeserver.core.auth import AuthMiddleware
from homeserver.core.clock import Clock, SystemClock
from homeserver.core.config import Settings, get_settings
from homeserver.core.headers import SecurityHeadersMiddleware
from homeserver.core.health import router as health_router
from homeserver.core.logging import configure_logging
from homeserver.core.loop_watchdog import LoopWatchdog
from homeserver.core.ratelimit import FailureLimiter, RateLimiter
from homeserver.core.scheduler import build_scheduler
from homeserver.dark_launches import record_snapshot
from homeserver.dead_series_admin import make_dead_series_job
from homeserver.edition_job import make_edition_job
from homeserver.errata_grading import make_grading_job
from homeserver.field_fill_job import make_field_fill_job
from homeserver.folketing import parse_topics
from homeserver.gap_healer import make_gap_healer_job
from homeserver.hub_tasks_job import make_hub_tasks_job
from homeserver.lumps_job import make_lumps_job
from homeserver.mail_capture_job import MAIL_CAPTURE_MINUTES, make_mail_capture_job
from homeserver.mcp.exposure_rollup import make_exposure_job
from homeserver.mcp.server import McpDeps, build_mcp, build_mcp_app
from homeserver.moot_state import make_moot_job
from homeserver.novelty_job import make_novelty_job
from homeserver.papercut_job import make_papercut_job
from homeserver.priorities import load_rulebook
from homeserver.pruning_admin import make_pruning_job
from homeserver.retyped_job import make_retyped_job
from homeserver.sealed_job import make_sealed_job
from homeserver.search.indexer import make_reindex_jobs
from homeserver.ship_clock_job import make_ship_clock_job
from homeserver.shipped_job import make_shipped_job
from homeserver.slow_drives_job import make_slow_drives_job
from homeserver.source_pages import default_badges
from homeserver.sources.agent_runs.source import AgentRunsSource
from homeserver.sources.arr.client import ArrService
from homeserver.sources.arr.source import ArrSource
from homeserver.sources.base import SourceRegistry
from homeserver.sources.checkin.source import CheckinSource
from homeserver.sources.claude_usage.source import (
    OFFSET_KIND,
    USAGE_KIND,
    ClaudeUsageSource,
    Stored,
)
from homeserver.sources.climate.client import parse_base_years
from homeserver.sources.climate.source import ClimateSource
from homeserver.sources.commute.source import CommuteSource
from homeserver.sources.commute.windows import parse_windows
from homeserver.sources.data_diet.source import DataDietSource
from homeserver.sources.detour.source import DetourSource
from homeserver.sources.edition.source import EditionSource
from homeserver.sources.electricity.source import ElectricitySource
from homeserver.sources.fjord.client import parse_stations
from homeserver.sources.fjord.source import FjordSource
from homeserver.sources.folketing.source import FolketingSource
from homeserver.sources.fuel.source import FuelSource
from homeserver.sources.garmin.auth import garmin_enabled
from homeserver.sources.garmin.client import GarminClient
from homeserver.sources.garmin.source import GarminSource, Known
from homeserver.sources.gcal.source import GcalSource
from homeserver.sources.github.source import GithubSource
from homeserver.sources.inflation.client import parse_category_map
from homeserver.sources.inflation.source import InflationSource
from homeserver.sources.instapaper.archive_job import make_archive_runner
from homeserver.sources.instapaper.client import InstapaperClient
from homeserver.sources.instapaper.source import InstapaperSource
from homeserver.sources.jellyfin.source import JellyfinSource
from homeserver.sources.letterboxd.import_csv import WatchlistEntry
from homeserver.sources.letterboxd.source import LetterboxdSource
from homeserver.sources.letterboxd.watchlist import MARKER_KIND, WatchlistSource
from homeserver.sources.letterboxd.watchlist import State as WatchlistState
from homeserver.sources.library import build_library_client
from homeserver.sources.library.source import LibrarySource
from homeserver.sources.line.download import make_line_download_job
from homeserver.sources.line.probe import Prober
from homeserver.sources.line.rollup import make_line_rollup_job
from homeserver.sources.line.source import LineSource
from homeserver.sources.meter.client import MeterClient
from homeserver.sources.meter.source import MeterSource
from homeserver.sources.nature.source import NatureSource
from homeserver.sources.network.client import RouterClient
from homeserver.sources.network.source import NetworkSource
from homeserver.sources.news.client import NewsFeed, parse_news_feeds_config
from homeserver.sources.news.source import NewsSource
from homeserver.sources.obsidian.source import ObsidianSource
from homeserver.sources.parcels.client import ParcelsClient
from homeserver.sources.parcels.source import ParcelsSource
from homeserver.sources.run_log import make_run_prune_job
from homeserver.sources.runway.source import RunwaySource
from homeserver.sources.server.source import ServerHealthSource
from homeserver.sources.simkl.client import SimklHttpClient
from homeserver.sources.simkl.source import MARKER_KIND as SIMKL_MARKER_KIND
from homeserver.sources.simkl.source import SimklSource
from homeserver.sources.simkl.source import State as SimklState
from homeserver.sources.space_weather.source import SpaceWeatherSource
from homeserver.sources.squeeze.source import SqueezeSource
from homeserver.sources.storygraph import build_storygraph_client
from homeserver.sources.storygraph.source import StoryGraphSource
from homeserver.sources.streaming.source import KIND as STREAMING_KIND
from homeserver.sources.streaming.source import StreamingSource
from homeserver.sources.todoist.source import TodoistSource
from homeserver.sources.weather.forecast import WeatherForecastSource
from homeserver.sources.weather.source import WeatherSource
from homeserver.sources.whats_on.aalborg_teater import AalborgTeaterAdapter
from homeserver.sources.whats_on.aalborgbibliotekerne import AalborgBibliotekerneAdapter
from homeserver.sources.whats_on.akkc import AkkcAdapter
from homeserver.sources.whats_on.biffen import BiffenAdapter
from homeserver.sources.whats_on.drift import BASELINE_RUNS, KEEP_RUNS, RunStats
from homeserver.sources.whats_on.gigantium import GigantiumAdapter
from homeserver.sources.whats_on.jyske_opera import JyskeOperaAdapter
from homeserver.sources.whats_on.kunsten import KunstenAdapter
from homeserver.sources.whats_on.musikkens_hus import MusikkensHusAdapter
from homeserver.sources.whats_on.nordisk_film import NordiskFilmAdapter
from homeserver.sources.whats_on.nordkraft import NordkraftAdapter
from homeserver.sources.whats_on.opdagdanmark import OpdagDanmarkAdapter
from homeserver.sources.whats_on.skraaen import SkraaenAdapter
from homeserver.sources.whats_on.source import WhatsOnSource
from homeserver.sources.whats_on.vendelbohus import VendelbohusAdapter
from homeserver.sources.whats_on.visit_aalborg import VisitAalborgAdapter
from homeserver.sources.ynab.client import YnabClient
from homeserver.sources.ynab.source import YnabSource
from homeserver.spoken_brief import make_spoken_brief_runner
from homeserver.standing_orders_check import make_standing_orders_job
from homeserver.store.db import OpenRepo, make_engine, make_open_repo
from homeserver.taste_job import make_taste_job
from homeserver.tripwires import make_tripwire_hook
from homeserver.unblock_job import make_unblock_job
from homeserver.vault.writer import make_vault_job
from homeserver.web import mount_web
from homeserver.welfare_job import make_welfare_job
from homeserver.wish_log import WishLog, install_mcp_recording

logger = logging.getLogger(__name__)


class _BareMcpPath:
    """ASGI app serving the MCP app for exactly /mcp (no trailing slash), without a redirect."""

    def __init__(self, mcp_app: ASGIApp) -> None:
        self._mcp_app = mcp_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        inner = dict(scope, path="/", root_path=scope.get("root_path", "") + "/mcp")
        await self._mcp_app(inner, receive, send)


def _news_feeds(raw: str) -> list[NewsFeed]:
    try:
        return parse_news_feeds_config(raw)
    except ValueError as exc:  # a bad config disables the source instead of stopping the hub
        logger.error("news source disabled: %s", exc)
        return []


def default_registry(settings: Settings, open_repo: OpenRepo | None = None) -> SourceRegistry:
    registry = SourceRegistry()
    registry.register(
        WeatherSource(
            settings.home_lat,
            settings.home_lon,
            settings.weather_interval_minutes,
            settings.weather_max_age_minutes,
        )
    )
    registry.register(
        WeatherForecastSource(
            settings.home_lat,
            settings.home_lon,
            settings.weather_forecast_interval_minutes,
            settings.weather_forecast_max_age_minutes,
        )
    )
    if open_repo is not None:
        registry.register(
            ClimateSource(
                settings.home_lat,
                settings.home_lon,
                settings.timezone,
                parse_base_years(settings.climate_base_years),
                settings.climate_interval_minutes,
                settings.climate_max_age_minutes,
                open_repo,
            )
        )
    registry.register(
        ElectricitySource(
            settings.electricity_area,
            settings.electricity_interval_minutes,
            settings.electricity_max_age_minutes,
        )
    )
    registry.register(
        FuelSource(
            settings.fuel_station_id,
            ZoneInfo(settings.timezone),
            settings.fuel_interval_minutes,
            settings.fuel_max_age_minutes,
        )
    )
    registry.register(
        SpaceWeatherSource(
            settings.space_weather_interval_minutes,
            settings.space_weather_max_age_minutes,
        )
    )
    inflation_map = parse_category_map(settings.inflation_category_map)
    if inflation_map:
        registry.register(
            InflationSource(
                inflation_map,
                settings.inflation_interval_minutes,
                settings.inflation_max_age_minutes,
            )
        )
    registry.register(
        FjordSource(
            parse_stations(settings.fjord_stations),
            settings.fjord_interval_minutes,
            settings.fjord_max_age_minutes,
            settings.fjord_value_max_age_minutes,
        )
    )
    if settings.nature_enabled:
        registry.register(
            NatureSource(
                settings.home_lat,
                settings.home_lon,
                settings.nature_radius_km,
                settings.nature_interval_minutes,
                settings.nature_max_age_minutes,
            )
        )
    if settings.folketing_enabled and open_repo is not None:
        registry.register(
            FolketingSource(
                parse_topics(settings.folketing_topics),
                settings.folketing_interval_minutes,
                settings.folketing_max_age_minutes,
                open_repo,
                SystemClock(),
                settings.timezone,
            )
        )
    if settings.todoist_token is not None:
        registry.register(
            TodoistSource(
                settings.todoist_token.get_secret_value(),
                settings.todoist_interval_minutes,
                settings.todoist_max_age_minutes,
            )
        )
    if (
        settings.tomtom_api_key is not None
        and settings.commute_home is not None
        and settings.commute_work is not None
    ):
        registry.register(
            CommuteSource(
                settings.tomtom_api_key.get_secret_value(),
                settings.commute_home,
                settings.commute_work,
                ZoneInfo(settings.timezone),
                settings.commute_interval_minutes,
                settings.commute_max_age_minutes,
                windows=parse_windows(settings.commute_windows),
                idle_interval_minutes=settings.commute_idle_interval_minutes,
            )
        )
    if settings.letterboxd_user is not None:
        registry.register(
            LetterboxdSource(
                settings.letterboxd_user,
                ZoneInfo(settings.timezone),
                settings.letterboxd_interval_minutes,
                settings.letterboxd_max_age_minutes,
            )
        )
        if open_repo is not None:
            registry.register(
                WatchlistSource(settings.letterboxd_user, _watchlist_state_reader(open_repo))
            )
    if settings.simkl_client_id and settings.simkl_refresh_token is not None:
        registry.register(
            SimklSource(
                _simkl_state_reader(open_repo) if open_repo else lambda: (None, None),
                SimklHttpClient(
                    settings.simkl_client_id, settings.simkl_refresh_token.get_secret_value()
                ),
            )
        )
    if settings.parcels_api_key is not None and open_repo is not None:
        registry.register(
            ParcelsSource(
                open_repo,
                ParcelsClient(settings.parcels_api_key.get_secret_value(), httpx.AsyncClient()),
                SystemClock(),
            )
        )
    if settings.jellyfin_url is not None and settings.jellyfin_api_key is not None:
        registry.register(
            JellyfinSource(
                settings.jellyfin_url,
                settings.jellyfin_api_key.get_secret_value(),
                settings.jellyfin_interval_minutes,
                settings.jellyfin_max_age_minutes,
            )
        )
    arr_services = [
        ArrService(kind, url, key.get_secret_value())
        for kind, url, key in (
            ("sonarr", settings.sonarr_url, settings.sonarr_api_key),
            ("radarr", settings.radarr_url, settings.radarr_api_key),
        )
        if url is not None and key is not None
    ]
    registry.register(
        ArrSource(arr_services, settings.arr_interval_minutes, settings.arr_max_age_minutes)
    )
    if settings.tmdb_api_key is not None:
        registry.register(
            StreamingSource(
                settings.tmdb_api_key.get_secret_value(),
                settings.streaming_my_service_ids,
                settings.streaming_free_services,
                _streaming_watchlist_reader(open_repo),
                _streaming_previous_reader(open_repo),
                settings.streaming_interval_minutes,
                settings.streaming_max_age_minutes,
                tz=ZoneInfo(settings.timezone),
            )
        )
    if settings.edition_enabled:
        registry.register(
            EditionSource(
                {"DR": settings.edition_dr_url, "Nordjyske": settings.edition_nordjyske_url},
                settings.edition_interval_minutes,
                settings.edition_max_age_minutes,
            )
        )
    news_feeds = _news_feeds(settings.news_feeds)
    if news_feeds:
        registry.register(
            NewsSource(news_feeds, settings.news_interval_minutes, settings.news_max_age_minutes)
        )
    if settings.github_token is not None:
        registry.register(
            GithubSource(
                settings.github_token.get_secret_value(),
                settings.github_repo,
                settings.github_interval_minutes,
                settings.github_max_age_minutes,
            )
        )
    if garmin_enabled(settings):
        registry.register(
            GarminSource(
                GarminClient(
                    Path(settings.garmin_token_file),
                    settings.garmin_email,
                    settings.garmin_password.get_secret_value()
                    if settings.garmin_password is not None
                    else None,
                ),
                _garmin_known_reader(open_repo),
                ZoneInfo(settings.timezone),
                settings.garmin_interval_minutes,
                settings.garmin_max_age_minutes,
            )
        )
    if settings.agent_log_dir is not None:
        registry.register(
            AgentRunsSource(
                Path(settings.agent_log_dir),
                settings.agent_runs_interval_minutes,
                settings.agent_runs_max_age_minutes,
                ZoneInfo(settings.timezone),
            )
        )
    if settings.claude_usage_dir is not None:
        registry.register(
            ClaudeUsageSource(
                Path(settings.claude_usage_dir),
                _claude_usage_state_reader(open_repo),
                settings.claude_usage_interval_minutes,
                settings.claude_usage_max_age_minutes,
            )
        )
    if settings.obsidian_dir is not None:
        registry.register(
            ObsidianSource(
                Path(settings.obsidian_dir),
                settings.obsidian_folder_list,
                settings.obsidian_exclude_list,
                settings.obsidian_interval_minutes,
                settings.obsidian_max_age_minutes,
                ZoneInfo(settings.timezone),
            )
        )
    if settings.instapaper_access_token is not None:
        registry.register(
            InstapaperSource(
                InstapaperClient(settings.instapaper_access_token.get_secret_value()),
                _instapaper_known_reader(open_repo),
                settings.instapaper_interval_minutes,
                settings.instapaper_max_age_minutes,
            )
        )
    if settings.ynab_access_token is not None and settings.ynab_budget_id is not None:
        registry.register(
            YnabSource(
                YnabClient(settings.ynab_access_token.get_secret_value(), settings.ynab_budget_id),
                settings.ynab_interval_minutes,
                settings.ynab_max_age_minutes,
                tz=ZoneInfo(settings.timezone),
            )
        )
    if settings.whats_on_enabled:
        registry.register(
            WhatsOnSource(
                [
                    SkraaenAdapter(ZoneInfo(settings.timezone)),
                    NordiskFilmAdapter(ZoneInfo(settings.timezone)),
                    BiffenAdapter(ZoneInfo(settings.timezone)),
                    MusikkensHusAdapter(ZoneInfo(settings.timezone)),
                    JyskeOperaAdapter(ZoneInfo(settings.timezone)),
                    KunstenAdapter(ZoneInfo(settings.timezone)),
                    NordkraftAdapter(ZoneInfo(settings.timezone)),
                    VendelbohusAdapter(ZoneInfo(settings.timezone)),
                    OpdagDanmarkAdapter(ZoneInfo(settings.timezone)),
                    AkkcAdapter(ZoneInfo(settings.timezone)),
                    GigantiumAdapter(ZoneInfo(settings.timezone)),
                    AalborgTeaterAdapter(ZoneInfo(settings.timezone)),
                    VisitAalborgAdapter(ZoneInfo(settings.timezone)),
                    AalborgBibliotekerneAdapter(
                        ZoneInfo(settings.timezone),
                        exclude_children=settings.library_exclude_children,
                        branches=settings.library_branch_list,
                    ),
                ],
                settings.whats_on_interval_minutes,
                settings.whats_on_max_age_minutes,
                last_runs=_whats_on_last_runs_reader(open_repo),
                stats_store=_WhatsOnStatsStore(open_repo) if open_repo is not None else None,
            )
        )
    if (
        settings.router_url is not None
        and settings.router_user is not None
        and settings.router_password is not None
    ):
        registry.register(
            NetworkSource(
                RouterClient(
                    settings.router_url,
                    settings.router_user,
                    settings.router_password.get_secret_value(),
                ),
                _network_known_reader(open_repo),
                settings.router_interval_minutes,
                settings.router_max_age_minutes,
            )
        )
    if settings.line_enabled:
        line_router_host = settings.line_router_host or (
            urlparse(settings.router_url).hostname if settings.router_url else None
        )
        if line_router_host is None:
            logger.warning("line source not started: set HOMESERVER_LINE_ROUTER_HOST")
        else:
            registry.register(
                LineSource(
                    Prober(
                        line_router_host,
                        settings.line_router_port,
                        settings.line_dns_name,
                        settings.line_https_url,
                    ),
                    settings.line_interval_minutes,
                    settings.line_max_age_minutes,
                )
            )
    library_client = build_library_client(settings)
    if (
        library_client is not None
        and settings.library_card is not None
        and settings.library_pin is not None
    ):
        registry.register(
            LibrarySource(
                library_client,
                [settings.library_card.get_secret_value(), settings.library_pin.get_secret_value()],
                settings.library_interval_minutes,
                settings.library_max_age_minutes,
            )
        )
    meter_client = None
    if settings.eloverblik_refresh_token is not None and settings.eloverblik_metering_point:
        meter_client = MeterClient(
            httpx.AsyncClient(),
            settings.eloverblik_refresh_token.get_secret_value(),
            settings.eloverblik_metering_point,
        )
    # Registered even without secrets: it then idles and says so in its status.
    registry.register(
        MeterSource(meter_client, settings.meter_interval_minutes, settings.meter_max_age_minutes)
    )
    storygraph_client = build_storygraph_client(settings)
    if storygraph_client is not None and settings.storygraph_cookie is not None:
        registry.register(
            StoryGraphSource(
                storygraph_client,
                [settings.storygraph_cookie.get_secret_value()],
                settings.storygraph_interval_minutes,
                settings.storygraph_max_age_minutes,
            )
        )
    if settings.google_client_id is not None and settings.google_client_secret is not None:
        # Registered once the client is configured; it idles until the one-time consent has
        # stored a refresh token, so no restart is needed after consenting.
        repo_opener = open_repo

        def get_refresh_token() -> str | None:
            if repo_opener is None:
                return None
            with repo_opener() as repo:
                token = repo.get_oauth_token(GOOGLE_PROVIDER)
                return token.refresh_token if token is not None else None

        registry.register(
            GcalSource(
                settings.google_client_id,
                settings.google_client_secret.get_secret_value(),
                get_refresh_token,
                settings.gcal_interval_minutes,
                settings.gcal_max_age_minutes,
                series_window_days=settings.gcal_series_window_days,
            )
        )
    registry.register(CheckinSource())
    registry.register(
        ServerHealthSource(
            settings.server_health_disk_path_list,
            _database_size_reader(open_repo),
            settings.server_health_interval_minutes,
            settings.server_health_max_age_minutes,
            settings.backup_dir,
        )
    )
    if settings.squeeze_enabled:
        registry.register(
            SqueezeSource(
                settings.squeeze_interval_minutes,
                settings.squeeze_max_age_minutes,
                squeeze_dir=Path(settings.squeeze_dir) if settings.squeeze_dir else None,
            )
        )
    if open_repo is not None:
        registry.register(
            RunwaySource(
                settings,
                open_repo,
                SystemClock(),
                settings.runway_interval_minutes,
                settings.runway_max_age_minutes,
            )
        )
        registry.register(
            DataDietSource(
                open_repo,
                SystemClock(),
                settings.backup_dir,
                settings.data_diet_interval_minutes,
                settings.data_diet_max_age_minutes,
            )
        )
        if (
            settings.tomtom_api_key is not None
            and settings.commute_home is not None
            and settings.commute_work is not None
        ):
            registry.register(
                DetourSource(
                    settings,
                    settings.tomtom_api_key.get_secret_value(),
                    settings.commute_home,
                    settings.commute_work,
                    open_repo,
                    SystemClock(),
                    settings.detour_interval_minutes,
                    settings.detour_max_age_minutes,
                )
            )
    return registry


class _WhatsOnStatsStore:
    """Drift sentinel run stats in the database."""

    def __init__(self, open_repo: OpenRepo) -> None:
        self._open_repo = open_repo

    def history(self, adapter: str) -> list[RunStats]:
        with self._open_repo() as repo:
            rows = repo.whats_on_run_stats(adapter, BASELINE_RUNS)
        return [RunStats(c, share, span) for c, share, span in rows]

    def add(self, adapter: str, at: datetime, stats: RunStats) -> None:
        with self._open_repo() as repo:
            repo.add_whats_on_run_stat(
                adapter, at, stats.count, stats.valid_share, stats.median_span_days, KEEP_RUNS
            )
            repo.session.commit()


def _whats_on_last_runs_reader(open_repo: OpenRepo | None) -> Callable[[], dict[str, datetime]]:
    def read() -> dict[str, datetime]:
        if open_repo is None:
            return {}
        latest: dict[str, datetime] = {}
        with open_repo() as repo:
            for record in repo.list_records("whats_on", "event"):
                provider = str(record.payload.get("provider") or "")
                if provider:
                    latest[provider] = max(
                        record.observed_at, latest.get(provider, record.observed_at)
                    )
        return latest

    return read


def _database_size_reader(open_repo: OpenRepo | None) -> Callable[[], int | None]:
    def read() -> int | None:
        if open_repo is None:
            return None
        with open_repo() as repo:
            return repo.database_size()

    return read


def _garmin_known_reader(open_repo: OpenRepo | None) -> Callable[[], Known]:
    def read() -> Known:
        if open_repo is None:
            return Known(has_activities=False, days=set())
        with open_repo() as repo:
            days = {r.external_id for r in repo.list_records("garmin", "daily_summary")}
            return Known(
                has_activities=repo.latest_record("garmin", "activity") is not None, days=days
            )

    return read


def _simkl_state_reader(open_repo: OpenRepo) -> Callable[[], SimklState]:
    def read() -> SimklState:
        with open_repo() as repo:
            marker = repo.latest_record("simkl", SIMKL_MARKER_KIND)
            if marker is None:
                return None, None
            return marker.observed_at, marker.payload.get("activities")

    return read


def _watchlist_state_reader(open_repo: OpenRepo) -> Callable[[], WatchlistState]:
    def read() -> WatchlistState:
        with open_repo() as repo:
            marker = repo.list_records("letterboxd", MARKER_KIND)
            films = repo.list_records("letterboxd", "film_watchlist")
            return (
                marker[0].observed_at if marker else None,
                {r.external_id: r.observed_at for r in films},
            )

    return read


def _streaming_watchlist_reader(
    open_repo: OpenRepo | None,
) -> Callable[[], list[WatchlistEntry]]:
    def read() -> list[WatchlistEntry]:
        if open_repo is None:
            return []
        with open_repo() as repo:
            return [
                WatchlistEntry(
                    title=r.payload["title"],
                    year=r.payload.get("year"),
                    added=r.observed_at.date(),
                    uri=r.payload.get("link") or "",
                )
                for r in repo.list_records("letterboxd", "film_watchlist")
                if r.payload.get("link")
            ]

    return read


def _streaming_previous_reader(
    open_repo: OpenRepo | None,
) -> Callable[[], dict[str, dict[str, Any]]]:
    def read() -> dict[str, dict[str, Any]]:
        if open_repo is None:
            return {}
        with open_repo() as repo:
            return {
                r.external_id: r.payload for r in repo.list_records("streaming", STREAMING_KIND)
            }

    return read


def _claude_usage_state_reader(open_repo: OpenRepo | None) -> Callable[[], Stored]:
    def read() -> Stored:
        if open_repo is None:
            return Stored()
        with open_repo() as repo:
            return Stored(
                offsets={
                    r.external_id: int(r.payload.get("offset", 0))
                    for r in repo.list_records("claude_usage", OFFSET_KIND)
                },
                hours={
                    r.external_id: r.payload for r in repo.list_records("claude_usage", USAGE_KIND)
                },
            )

    return read


def _instapaper_known_reader(
    open_repo: OpenRepo | None,
) -> Callable[[], dict[str, dict[str, Any]]]:
    def read() -> dict[str, dict[str, Any]]:
        if open_repo is None:
            return {}
        with open_repo() as repo:
            return {
                r.external_id: r.payload
                for r in repo.list_records("instapaper", "bookmark")
                if not r.payload.get("gone")
            }

    return read


def _network_known_reader(
    open_repo: OpenRepo | None,
) -> Callable[[], dict[str, dict[str, Any]]]:
    def read() -> dict[str, dict[str, Any]]:
        if open_repo is None:
            return {}
        with open_repo() as repo:
            return {r.external_id: r.payload for r in repo.list_records("network", "device")}

    return read


def create_app(
    settings: Settings | None = None,
    registry: SourceRegistry | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    configure_logging(resolved.log_level)
    # A malformed priorities file stops startup here; unknown goal ids are checked in the lifespan.
    rulebook = load_rulebook(resolved.priorities_file)
    engine = make_engine(resolved.database_url)
    open_repo = make_open_repo(engine)
    sources = registry if registry is not None else default_registry(resolved, open_repo)
    app_clock: Clock = clock if clock is not None else SystemClock()

    mcp = build_mcp(
        McpDeps(
            settings=resolved,
            clock=app_clock,
            sources=sources.all,
            # Looked up on app.state at call time so tests can substitute it.
            open_repo=lambda: app.state.open_repo(),
            rulebook=lambda: app.state.rulebook,
        )
    )
    # Must be created before the lifespan runs: it creates mcp.session_manager.
    mcp_app = build_mcp_app(mcp, resolved)
    wish_log = WishLog(lambda: app.state.open_repo(), app_clock, resolved.wish_log_retention_days)
    install_mcp_recording(mcp, wish_log)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if rulebook is not None:
            with open_repo() as repo:
                rulebook.check_goal_ids(g.id for g in repo.list_goals(include_archived=True))
        try:
            record_snapshot(resolved, open_repo, app_clock.now())
        except Exception:
            logger.exception("dark launch snapshot failed")
        nightly = []
        if resolved.instapaper_access_token is not None:
            nightly.append(
                (
                    "instapaper_archive",
                    make_archive_runner(resolved, open_repo, app_clock),
                    resolved.archive_hour_utc,
                )
            )
        reindex_nightly, reindex_source = make_reindex_jobs(resolved, open_repo)
        nightly.append(
            ("gap_healer", make_gap_healer_job(resolved, open_repo, app_clock, sources.all), 4)
        )
        nightly.append(("source_run_prune", make_run_prune_job(open_repo, app_clock), 3))
        if resolved.line_enabled:
            nightly.append(("line_rollup", make_line_rollup_job(open_repo, app_clock), 3))
        nightly.append(("exposure_rollup", make_exposure_job(open_repo, app_clock), 3))
        nightly.append(("idea_autopsy", make_autopsy_job(resolved, open_repo, app_clock), 5))
        nightly.append(("novelty", make_novelty_job(resolved, open_repo, app_clock), 5))
        nightly.append(("errata_grading", make_grading_job(resolved, open_repo, app_clock), 5))
        nightly.append(("field_fill", make_field_fill_job(resolved, open_repo, app_clock), 6))
        nightly.append(("wish_log_purge", wish_log.purge_job(), 3))
        nightly.append(("search_reindex", reindex_nightly, resolved.search_reindex_hour_utc))
        nightly.append(
            ("ui_event_cleanup", make_ui_event_cleanup(resolved, open_repo, app_clock), 3)
        )
        local_daily = []
        if resolved.spoken_brief_enabled:
            local_daily.append(
                (
                    "spoken_brief",
                    make_spoken_brief_runner(resolved, open_repo, app_clock),
                    resolved.spoken_brief_hour_local,
                    resolved.spoken_brief_minute_local,
                )
            )
        if resolved.edition_enabled:
            local_daily.append(
                ("edition_build", make_edition_job(resolved, open_repo, app_clock), 6, 30)
            )
        if resolved.github_token is not None:
            local_daily.append(("taste", make_taste_job(resolved, open_repo, app_clock), 3, 30))
            local_daily.append(("backlog_map", make_backlog_job(resolved, open_repo), 3, 45))
            local_daily.append(
                ("ship_clock", make_ship_clock_job(resolved, open_repo, app_clock), 4, 0)
            )
            local_daily.append(("shipped", make_shipped_job(resolved, open_repo, app_clock), 8, 0))
            # Sundays only (the job checks the local day); one counts-only record per week.
            local_daily.append(("unblock", make_unblock_job(resolved, open_repo, app_clock), 8, 10))
            local_daily.append(
                (
                    "agent_ship_events",
                    make_agent_ship_event_job(resolved, open_repo, app_clock),
                    4,
                    15,
                )
            )
        if resolved.line_enabled and resolved.line_download_url:
            local_daily.append(
                ("line_download", make_line_download_job(resolved, open_repo, app_clock), 3, 30)
            )
        local_daily.append(
            ("slow_drives", make_slow_drives_job(resolved, open_repo, app_clock), 4, 30)
        )
        # end of the local day: the pet's final mood feeds the streak
        local_daily.append(
            ("box_pet", make_box_pet_job(resolved, open_repo, app_clock, sources.all), 23, 55)
        )
        local_daily.append(("company", make_company_job(resolved, open_repo, app_clock), 23, 50))
        # first run of a month makes the pick; later runs the same month are no-ops
        local_daily.append(
            ("contrarian", make_contrarian_job(resolved, open_repo, app_clock), 7, 20)
        )
        # days 1-3 of a month only (the job checks the local day); one row per month
        if resolved.sealed_evening_enabled:
            local_daily.append(
                ("sealed_evening", make_sealed_job(resolved, open_repo, app_clock), 7, 30)
            )
        # nightly: suggest at most one open task the world has already finished (never closes)
        local_daily.append(("moot", make_moot_job(resolved, open_repo, app_clock), 5, 5))
        # nightly: is each promise the hub made still armed? (report only)
        local_daily.append(
            (
                "standing_orders",
                make_standing_orders_job(resolved, open_repo, app_clock, sources.all),
                5,
                35,
            )
        )
        local_daily.append(("dead_series", make_dead_series_job(open_repo, app_clock), 5, 15))
        local_daily.append(("lumps", make_lumps_job(open_repo, resolved, app_clock), 5, 25))
        local_daily.append(
            (
                "almanac_verification",
                make_almanac_verification_job(resolved, open_repo, app_clock),
                5,
                45,
            )
        )
        local_daily.append(
            (
                "pruning",
                make_pruning_job(open_repo, app_clock, resolved.pruning_review_interval_days),
                5,
                0,
            )
        )
        if resolved.vault_dir:
            local_daily.append(
                (
                    "vault",
                    make_vault_job(resolved, open_repo, app_clock),
                    resolved.vault_hour_local,
                    resolved.vault_minute_local,
                )
            )
        every = []
        if resolved.welfare_enabled:
            every.append(
                (
                    "welfare",
                    make_welfare_job(resolved, open_repo, app_clock),
                    resolved.welfare_check_minutes,
                )
            )
        if resolved.mail_capture_enabled:
            every.append(
                (
                    "mail_capture",
                    make_mail_capture_job(
                        resolved,
                        open_repo,
                        app_clock,
                        make_capture_archiver(resolved, open_repo, app_clock),
                    ),
                    MAIL_CAPTURE_MINUTES,
                )
            )
        if resolved.hub_tasks_enabled and resolved.todoist_token is not None:
            every.append(
                (
                    "hub_tasks",
                    make_hub_tasks_job(resolved, open_repo, app_clock, sources.all),
                    resolved.hub_tasks_minutes,
                )
            )
        if resolved.github_token is not None:
            # New papercuts become pending ideas within minutes (the owner approves them on Admin).
            every.append(("papercuts", make_papercut_job(resolved, open_repo, app_clock), 5))
        tripwire_hook = make_tripwire_hook(resolved, open_repo, app_clock)

        async def after_source(name: str) -> None:
            try:
                await reindex_source(name)
            finally:
                await tripwire_hook(name)

        scheduler = build_scheduler(
            sources,
            open_repo,
            app_clock,
            nightly,
            after_source,
            local_daily,
            resolved.timezone,
            every,
            [
                ("ui_engagement", make_ui_engagement_job(resolved, open_repo, app_clock), 4),
                ("pencilled", make_pencilled_job(resolved, open_repo, app_clock), 4),
                ("light", make_light_job(resolved, open_repo, app_clock), 4),
                # Monday 00:15 local = Sunday night; the job is a no-op unless the flag is on.
                ("retyped", make_retyped_job(resolved, open_repo, app_clock), 0),
            ],
        )
        scheduler.start()
        watchdog = LoopWatchdog(asyncio.get_running_loop())
        watchdog.start()
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            watchdog.stop()
            scheduler.shutdown(wait=False)
            engine.dispose()

    app = FastAPI(title="HomeServer", lifespan=lifespan)
    limiter = FailureLimiter()
    # Added first so it runs after TrustedHostMiddleware (the last added is the outermost).
    app.add_middleware(
        AuthMiddleware,
        settings=resolved,
        clock=app_clock,
        open_repo=lambda: app.state.open_repo,
        routes=lambda: app.router.routes,
        web_mounted=lambda: bool(getattr(app.state, "web_mounted", False)),
        mcp_tools=lambda: mcp,
        limiter=limiter,
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)  # phones load over slow links
    app.add_middleware(SecurityHeadersMiddleware)  # outermost: also on 401/403/429 and 400s
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=resolved.allowed_host_list)
    app.state.settings = resolved
    app.state.rulebook = rulebook
    app.state.engine = engine
    app.state.clock = app_clock
    app.state.registry = sources
    app.state.badges = default_badges
    app.state.open_repo = open_repo
    app.state.mcp = mcp
    app.state.wish_log = wish_log
    app.state.auth_limiter = limiter
    app.state.ui_event_limiter = RateLimiter(RATE_MAX_BATCHES, RATE_WINDOW)
    app.state.capture_archiver = make_capture_archiver(resolved, open_repo, app_clock)
    app.state.capture_limiter = RateLimiter(CAPTURE_RATE_MAX, CAPTURE_RATE_WINDOW)
    app.include_router(health_router)
    app.include_router(weather_router)
    app.include_router(prices_router)
    app.include_router(commute_router)
    app.include_router(detour_router)
    app.include_router(day_kinds_router)
    app.include_router(bridge_days_router)
    app.include_router(films_router)
    app.include_router(series_router)
    app.include_router(film_night_router)
    app.include_router(streaming_router)
    app.include_router(arr_router)
    app.include_router(media_router)
    app.include_router(shelf_trim_router)
    app.include_router(contrarian_router)
    app.include_router(whats_on_router)
    app.include_router(network_router)
    app.include_router(presence_router)
    app.include_router(reading_list_router)
    app.include_router(books_router)
    app.include_router(what_next_router)

    app.include_router(dev_activity_router)
    app.include_router(ship_clock_router)
    app.include_router(unblock_router)
    app.include_router(dark_launches_router)
    app.include_router(shipped_router)
    app.include_router(autopsy_router)
    app.include_router(agent_yield_router)
    app.include_router(agent_gate_router)
    app.include_router(taste_router)
    app.include_router(claude_usage_router)
    app.include_router(budget_router)
    app.include_router(inflation_router)
    app.include_router(subscriptions_router)
    app.include_router(activities_router)
    app.include_router(garmin_sleep_router)
    app.include_router(birthdays_router)
    app.include_router(goals_router)
    app.include_router(trips_router)
    app.include_router(guest_mode_router)
    app.include_router(tripwires_router)
    app.include_router(parcels_router)
    app.include_router(notes_router)
    app.include_router(meals_router)
    app.include_router(papercuts_router)
    app.include_router(pruning_router)
    app.include_router(retyped_router)
    app.include_router(backlog_router)
    app.include_router(worth_it_router)
    app.include_router(facts_router)
    app.include_router(pencilled_router)
    app.include_router(sealed_router)
    app.include_router(fresh_start_router)
    app.include_router(moot_router)
    app.include_router(homework_router)
    app.include_router(stockpile_router)
    app.include_router(gap_reads_router)
    app.include_router(fuel_router)
    app.include_router(checkin_router)
    app.include_router(layout_router)
    app.include_router(ui_events_router)
    app.include_router(capture_router)
    app.include_router(ui_engagement_router)
    app.include_router(tasks_router)
    app.include_router(rhythms_router)
    app.include_router(circle_router)
    app.include_router(people_router)
    app.include_router(library_router)
    app.include_router(events_router)
    app.include_router(today_router)
    app.include_router(brief_router)
    app.include_router(feed_router)
    app.include_router(podcast_router)
    app.include_router(timeline_router)
    app.include_router(weekly_review_router)
    app.include_router(light_router)
    app.include_router(pocket_router)
    app.include_router(nature_router)
    app.include_router(folketing_router)
    app.include_router(errata_router)
    app.include_router(almanac_router)
    app.include_router(dead_series_router)
    app.include_router(novelty_router)
    app.include_router(pet_router)
    app.include_router(standing_orders_router)
    app.include_router(company_router)
    app.include_router(edition_router)
    app.include_router(news_router)
    app.include_router(wish_log_router)
    app.include_router(cooling_off_router)
    app.include_router(fjord_router)
    app.include_router(line_router)
    app.include_router(meter_router)
    app.include_router(reentry_router)
    app.include_router(attention_router)
    app.include_router(night_shift_router)
    app.include_router(engine_router)
    app.include_router(week_margin_router)
    app.include_router(priorities_router)
    app.include_router(horizon_router)
    app.include_router(welfare_router)
    app.include_router(tap_router)
    app.include_router(sky_router)
    app.include_router(search_router)
    app.include_router(source_badges_router)
    app.include_router(sources_router)
    app.include_router(server_health_router)
    app.include_router(squeeze_router)
    app.include_router(oauth_google_router)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(admin_tap_router)
    app.include_router(exposure_router)
    # Mounted under /mcp (the SDK serves its endpoint at "/" of the sub-app) so every other path
    # keeps FastAPI's JSON 404 and trailing-slash redirects. A bare /mcp (what clients are
    # configured with) is served directly: a Mount alone would answer it with a redirect.
    app.router.routes.append(Route("/mcp", endpoint=_BareMcpPath(mcp_app)))
    app.mount("/mcp", mcp_app)
    if resolved.web_dist and (Path(resolved.web_dist) / "index.html").is_file():
        mount_web(app, Path(resolved.web_dist))  # last: its catch-all must not shadow any route
        app.state.web_mounted = True
    return app
