import asyncio
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from homeserver.spoken_brief import piper_synth, rotate, run_record, run_spoken_brief

TODAY = date(2026, 11, 30)


class Harness:
    def __init__(self, out_dir: Path, *, fail: bool = False, empty: bool = False) -> None:
        self.out_dir = out_dir
        self.fail = fail
        self.empty = empty
        self.texts: list[str] = []
        self.ok: list[int] = []
        self.seconds: list[float] = []
        self.errors: list[str] = []

    async def synth(self, text: str, path: Path) -> None:
        self.texts.append(text)
        if self.fail:
            await asyncio.to_thread(path.write_bytes, b"partial")
            raise RuntimeError("piper crashed")
        await asyncio.to_thread(path.write_bytes, b"" if self.empty else b"mp3-bytes")

    def _success(self, size: int, seconds: float) -> None:
        self.ok.append(size)
        self.seconds.append(seconds)

    async def run(self, keep: int = 14, build=lambda: "hello") -> bool:
        return await run_spoken_brief(
            build_text=build,
            synth=self.synth,
            out_dir=self.out_dir,
            today=TODAY,
            keep=keep,
            mark_success=self._success,
            mark_error=self.errors.append,
        )


def _seed(out_dir: Path, days: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for d in range(1, days + 1):
        (out_dir / f"2026-11-{d:02d}.mp3").write_bytes(b"old")


async def test_writes_the_dated_file_and_records_success(tmp_path: Path) -> None:
    h = Harness(tmp_path / "brief")
    assert await h.run() is True
    assert (tmp_path / "brief" / "2026-11-30.mp3").read_bytes() == b"mp3-bytes"
    assert h.texts == ["hello"]
    assert h.ok == [9]
    assert h.errors == []
    assert [p.name for p in (tmp_path / "brief").iterdir()] == ["2026-11-30.mp3"]


async def test_rotates_to_the_newest_14(tmp_path: Path) -> None:
    out = tmp_path / "brief"
    _seed(out, 20)
    (out / "notes.txt").write_text("not ours")
    h = Harness(out)
    assert await h.run() is True
    names = sorted(p.name for p in out.glob("*.mp3"))
    assert len(names) == 14
    assert names[0] == "2026-11-08.mp3"
    assert names[-1] == "2026-11-30.mp3"
    assert (out / "notes.txt").exists()


async def test_failing_synth_keeps_old_files_and_reports(tmp_path: Path) -> None:
    out = tmp_path / "brief"
    _seed(out, 14)
    h = Harness(out, fail=True)
    assert await h.run() is False
    assert sorted(p.name for p in out.iterdir()) == [f"2026-11-{d:02d}.mp3" for d in range(1, 15)]
    assert h.errors == ["piper crashed"]
    assert h.ok == []


async def test_empty_output_is_a_failure(tmp_path: Path) -> None:
    h = Harness(tmp_path / "brief", empty=True)
    assert await h.run() is False
    assert "empty" in h.errors[0]
    assert list((tmp_path / "brief").iterdir()) == []


async def test_text_build_failure_is_reported(tmp_path: Path) -> None:
    def boom() -> str:
        raise ValueError("no data")

    h = Harness(tmp_path / "brief")
    assert await h.run(build=boom) is False
    assert h.errors == ["no data"]
    assert h.texts == []


def test_rotate_keeps_newest(tmp_path: Path) -> None:
    _seed(tmp_path, 5)
    assert rotate(tmp_path, 2) == ["2026-11-01.mp3", "2026-11-02.mp3", "2026-11-03.mp3"]


async def test_piper_synth_reports_a_failing_subprocess(tmp_path: Path) -> None:
    # The real worker cannot import piper here, so the subprocess exits non-zero.
    synth = piper_synth(sys.executable, str(tmp_path / "missing.onnx"))
    with pytest.raises(RuntimeError, match="synthesis exited with"):
        await synth("hello", tmp_path / "out.mp3")


async def test_piper_synth_reports_a_missing_interpreter(tmp_path: Path) -> None:
    synth = piper_synth(str(tmp_path / "no-such-python"), "v.onnx")
    with pytest.raises(FileNotFoundError):
        await synth("hello", tmp_path / "out.mp3")


async def test_success_reports_the_run_time(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    assert await h.run()
    assert len(h.seconds) == 1 and h.seconds[0] >= 0


def test_run_record_carries_size_and_run_time_per_day() -> None:
    at = datetime(2026, 11, 30, 5, 31, tzinfo=UTC)
    r = run_record(TODAY, 123456, 41.234, at)
    assert (r.source, r.kind, r.external_id) == ("spoken_brief", "run", "2026-11-30")
    assert r.payload == {"day": "2026-11-30", "bytes": 123456, "seconds": 41.2}
    assert r.observed_at == at
