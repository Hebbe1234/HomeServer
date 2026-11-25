from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path

from homeserver.sources.claude_usage.parser import (
    UsageBucket,
    UsageEntry,
    aggregate_hourly,
    parse_line,
    parse_lines,
    project_from_dirname,
    read_incremental,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "claude_usage"
SESSION = FIXTURES / "-home-user-HomeServer" / "sess-1.jsonl"


def _line(mid: str, ts: str, model: str = "m", out: int = 1, req: str | None = None) -> str:
    d: dict = {
        "type": "assistant",
        "timestamp": ts,
        "message": {"id": mid, "model": model, "usage": {"output_tokens": out}},
    }
    if req:
        d["requestId"] = req
    return json.dumps(d)


def test_project_name_decoding() -> None:
    assert project_from_dirname("-home-claude-srv-HomeServer") == "HomeServer"
    assert project_from_dirname("-home-user-HomeServer") == "HomeServer"
    assert project_from_dirname("plain") == "plain"
    assert project_from_dirname("-") == "unknown"


def test_parse_line_extracts_counts() -> None:
    line = SESSION.read_text().splitlines()[1]
    e = parse_line(line)
    assert e is not None
    assert e.model == "model-a"
    assert e.timestamp == datetime(2026, 1, 1, 10, 10, tzinfo=UTC)
    assert (e.input_tokens, e.output_tokens, e.cache_read_tokens, e.cache_write_tokens) == (
        10,
        20,
        100,
        5,
    )
    assert e.key == "msg_1:req_1"


def test_parse_line_skips_garbage_and_non_usage() -> None:
    assert parse_line("this is not json") is None
    assert parse_line("[1,2]") is None
    assert parse_line('{"type":"user","message":{"content":"x"}}') is None
    assert parse_line('{"type":"assistant","timestamp":"bad","message":{"usage":{}}}') is None
    assert parse_line("") is None


def test_missing_token_fields_default_to_zero() -> None:
    e = parse_line(_line("a", "2026-01-01T00:00:00Z"))
    assert e is not None
    assert e.input_tokens == 0 and e.cache_read_tokens == 0 and e.cache_write_tokens == 0


def test_dedupe_and_hour_boundary() -> None:
    entries = parse_lines(SESSION.read_text().splitlines())
    assert [e.key for e in entries] == ["msg_1:req_1", "msg_2:req_2", "msg_3:req_3"]
    buckets = aggregate_hourly(entries, project="HomeServer", session_id="sess-1")
    by = {(b.hour, b.model): b for b in buckets}
    a = by[(datetime(2026, 1, 1, 10, tzinfo=UTC), "model-a")]
    assert (a.input_tokens, a.output_tokens, a.cache_read_tokens, a.cache_write_tokens) == (
        11,
        22,
        100,
        5,
    )
    assert a.message_count == 2
    assert a.project == "HomeServer"
    b = by[(datetime(2026, 1, 1, 11, tzinfo=UTC), "model-b")]
    assert b.message_count == 1 and b.cache_write_tokens == 6


def test_aggregation_merges_same_key_across_sessions() -> None:
    e = parse_lines([_line("a", "2026-01-01T10:00:00Z", out=2)])
    e2 = parse_lines([_line("b", "2026-01-01T10:30:00Z", out=3)])
    buckets = aggregate_hourly(e + e2, project="P", session_id="s")
    assert len(buckets) == 1 and buckets[0].output_tokens == 5


def test_output_has_no_text_fields() -> None:
    for cls in (UsageEntry, UsageBucket):
        names = {f.name for f in dataclasses.fields(cls)}
        assert not names & {"text", "content", "prompt", "response", "message"}
    blob = repr(
        aggregate_hourly(parse_lines(SESSION.read_text().splitlines()), project="p", session_id="s")
    )
    assert "synthetic" not in blob


def test_read_incremental_full_then_nothing_new(tmp_path: Path) -> None:
    d = tmp_path / "-home-x-Proj"
    d.mkdir()
    f = d / "abc.jsonl"
    f.write_text(SESSION.read_text())
    buckets, off = read_incremental(f, 0)
    assert off == f.stat().st_size
    assert sum(b.message_count for b in buckets) == 3
    assert {b.project for b in buckets} == {"Proj"}
    assert {b.session_id for b in buckets} == {"abc"}
    again, off2 = read_incremental(f, off)
    assert again == [] and off2 == off


def test_read_incremental_incomplete_trailing_line(tmp_path: Path) -> None:
    f = tmp_path / "-p-X" / "s.jsonl"
    f.parent.mkdir()
    full = _line("a", "2026-01-01T10:00:00Z") + "\n"
    partial = _line("b", "2026-01-01T10:00:00Z")
    f.write_text(full + partial)
    buckets, off = read_incremental(f, 0)
    assert off == len(full.encode())
    assert sum(b.message_count for b in buckets) == 1
    with f.open("a") as fh:
        fh.write("\n")
    buckets, off = read_incremental(f, off)
    assert sum(b.message_count for b in buckets) == 1
    assert off == f.stat().st_size


def test_read_incremental_shrunk_file_resets(tmp_path: Path) -> None:
    f = tmp_path / "-p-X" / "s.jsonl"
    f.parent.mkdir()
    f.write_text(
        _line("a", "2026-01-01T10:00:00Z") + "\n" + _line("b", "2026-01-01T10:00:00Z") + "\n"
    )
    _, off = read_incremental(f, 0)
    f.write_text(_line("c", "2026-01-01T10:00:00Z") + "\n")
    buckets, off2 = read_incremental(f, off)
    assert sum(b.message_count for b in buckets) == 1
    assert off2 == f.stat().st_size


def test_read_incremental_missing_file(tmp_path: Path) -> None:
    assert read_incremental(tmp_path / "-p-X" / "no.jsonl", 5) == ([], 0)
