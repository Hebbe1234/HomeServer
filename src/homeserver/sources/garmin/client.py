"""Thin wrapper around python-garminconnect (optional "garmin" extra, imported lazily).

The library is synchronous; call these methods from a thread (asyncio.to_thread). To respect
Garmin's rate limits a run uses one session, a daily summary costs two calls, an activity
listing one, and an expired token triggers at most one re-login per client. 429s are never
retried. Error messages never contain credentials or tokens.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homeserver.sources.garmin.auth import read_token, write_token

log = logging.getLogger(__name__)

_AUTH_ERRORS: tuple[type[BaseException], ...] = ()
_RATE_ERRORS: tuple[type[BaseException], ...] = ()


class GarminError(Exception):
    """Garmin could not be reached or returned an unusable response."""


class GarminAuthError(GarminError):
    """Token missing or expired and it could not be renewed."""


class GarminRateLimitError(GarminError):
    """Garmin answered 429; do not retry this run."""


@dataclass(frozen=True)
class Activity:
    id: int
    name: str
    type: str
    start_local: str
    distance_m: int
    duration_s: int
    calories: int | None
    avg_hr: int | None


@dataclass(frozen=True)
class DailySummary:
    day: str
    sleep_seconds: int | None
    resting_hr: int | None
    steps: int | None


def _load_library() -> Any:
    global _AUTH_ERRORS, _RATE_ERRORS
    try:
        import garminconnect
    except ImportError:
        raise GarminError("python-garminconnect is missing: install the 'garmin' extra") from None
    _AUTH_ERRORS = (garminconnect.GarminConnectAuthenticationError,)
    _RATE_ERRORS = (garminconnect.GarminConnectTooManyRequestsError,)
    return garminconnect.Garmin


class GarminClient:
    def __init__(
        self,
        token_file: Path,
        email: str | None = None,
        password: str | None = None,
        factory: Callable[..., Any] | None = None,
    ) -> None:
        self._token_file = token_file
        self._email = email
        self._password = password
        self._factory = factory
        self._api: Any = None
        self._relogged = False

    def fetch_activities(self, start: str, end: str) -> list[Activity]:
        """Activities between two YYYY-MM-DD dates (one API call)."""
        raw = self._call(lambda api: api.get_activities_by_date(start, end))
        out = []
        for item in raw if isinstance(raw, list) else []:
            activity = _parse_activity(item)
            if activity is not None:
                out.append(activity)
        return out

    def fetch_daily(self, day: str) -> DailySummary:
        """Sleep, resting heart rate and steps for one YYYY-MM-DD day (two API calls)."""
        summary = self._call(lambda api: api.get_user_summary(day))
        sleep = self._call(lambda api: api.get_sleep_data(day))
        sleep_dto = sleep.get("dailySleepDTO") if isinstance(sleep, dict) else None
        summary = summary if isinstance(summary, dict) else {}
        return DailySummary(
            day=day,
            sleep_seconds=_int(sleep_dto.get("sleepTimeSeconds"))
            if isinstance(sleep_dto, dict)
            else None,
            resting_hr=_int(summary.get("restingHeartRate")),
            steps=_int(summary.get("totalSteps")),
        )

    def _call(self, fn: Callable[[Any], Any]) -> Any:
        try:
            return fn(self._session())
        except GarminError:
            raise
        except Exception as exc:
            if _is(exc, _RATE_ERRORS):
                raise GarminRateLimitError("garmin rate limit hit (429); try again later") from None
            if not _is(exc, _AUTH_ERRORS):
                raise GarminError(f"garmin request failed ({type(exc).__name__})") from None
        # Auth error: the session token expired.
        self._api = None
        self._renew()
        try:
            return fn(self._session())
        except Exception as exc:
            if _is(exc, _RATE_ERRORS):
                raise GarminRateLimitError("garmin rate limit hit (429); try again later") from None
            if _is(exc, _AUTH_ERRORS):
                raise GarminAuthError("garmin token expired and re-login failed") from None
            raise GarminError(f"garmin request failed ({type(exc).__name__})") from None

    def _make(self, **kwargs: Any) -> Any:
        return (self._factory or _load_library())(**kwargs)

    def _session(self) -> Any:
        if self._api is not None:
            return self._api
        token = read_token(self._token_file)
        if token is None:
            if self._email is None or self._password is None:
                raise GarminAuthError(
                    "no garmin token: run `python -m homeserver.sources.garmin.login` "
                    "and copy the token file, or set email and password"
                )
            self._api = self._login_with_credentials()
            return self._api
        api = self._make()
        try:
            api.login(tokenstore=token)
        except Exception as exc:
            if _is(exc, _RATE_ERRORS):
                raise GarminRateLimitError("garmin rate limit hit (429); try again later") from None
            if not _is(exc, _AUTH_ERRORS):
                raise GarminError(f"garmin login failed ({type(exc).__name__})") from None
            self._renew()
            return self._api
        self._api = api
        return api

    def _renew(self) -> None:
        """Re-login from stored credentials (once per client), else fail with a clear message."""
        if self._email is None or self._password is None:
            raise GarminAuthError(
                "garmin token expired: run `python -m homeserver.sources.garmin.login` again"
            )
        if self._relogged:
            raise GarminAuthError("garmin token expired and re-login failed")
        self._api = self._login_with_credentials()

    def _login_with_credentials(self) -> Any:
        self._relogged = True
        api = self._make(email=self._email, password=self._password)
        try:
            api.login()
        except Exception as exc:
            if _is(exc, _RATE_ERRORS):
                raise GarminRateLimitError("garmin rate limit hit (429); try again later") from None
            raise GarminAuthError(f"garmin re-login failed ({type(exc).__name__})") from None
        try:
            write_token(self._token_file, api.client.dumps())
        except Exception as exc:
            # Caching the token is best effort: a good login must not fail because the token
            # directory is read-only or full (it only means the next run logs in again).
            log.warning("could not store the garmin token (%s)", type(exc).__name__)
        log.info("garmin token renewed from stored credentials")
        return api


def _is(exc: BaseException, kinds: tuple[type[BaseException], ...]) -> bool:
    return bool(kinds) and isinstance(exc, kinds)


def _int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return round(value)


def _parse_activity(item: object) -> Activity | None:
    if not isinstance(item, dict):
        return None
    ident = item.get("activityId")
    start = item.get("startTimeLocal")
    if isinstance(ident, bool) or not isinstance(ident, int) or not isinstance(start, str):
        return None
    kind = item.get("activityType")
    type_key = kind.get("typeKey") if isinstance(kind, dict) else None
    return Activity(
        id=ident,
        name=str(item.get("activityName") or ""),
        type=type_key if isinstance(type_key, str) else "other",
        start_local=start,
        distance_m=_int(item.get("distance")) or 0,
        duration_s=_int(item.get("duration")) or 0,
        calories=_int(item.get("calories")),
        avg_hr=_int(item.get("averageHR")),
    )
