from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.integration.test_ship_clock_api import NOW, app, get  # noqa: F401


def seed_usage(session: Session, hours_ago: int, tokens: int) -> None:
    hour = (NOW - timedelta(hours=hours_ago)).replace(minute=0, second=0, microsecond=0)
    Repository(session).upsert_record(
        Record(
            "claude_usage",
            "usage_hour",
            f"{hour:%Y-%m-%dT%H}|m|p",
            {
                "input_tokens": tokens // 2,
                "output_tokens": tokens - tokens // 2,
                "cache_read_tokens": 9_999_999,  # never counted
                "cache_write_tokens": 0,
            },
            hour,
        )
    )
    session.flush()


async def test_limits_unset_is_green(app: FastAPI, session: Session) -> None:  # noqa: F811
    seed_usage(session, 1, 50_000_000)
    resp = await get(app, "/agent-gate/budget")
    assert resp.status_code == 200
    body = resp.json()
    assert body["verdict"] == "green" and body["reason"] == "budget check off"
    assert body["five_hour_tokens"] == 50_000_000


async def test_over_five_hour_limit_is_red(app: FastAPI, session: Session) -> None:  # noqa: F811
    app.state.settings = app.state.settings.model_copy(update={"agent_gate_5h_tokens": 1000})
    seed_usage(session, 1, 1500)
    seed_usage(session, 30, 400)
    body = (await get(app, "/agent-gate/budget")).json()
    assert body["verdict"] == "red" and "5-hour" in body["reason"]
    assert body["five_hour_tokens"] == 1500 and body["week_tokens"] == 1900
    assert set(body) == {"verdict", "reason", "five_hour_tokens", "week_tokens"}
