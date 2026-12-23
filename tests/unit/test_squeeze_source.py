from datetime import UTC, datetime
from pathlib import Path

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.base import is_replayable
from homeserver.sources.squeeze.collector import collect_pressure
from homeserver.sources.squeeze.source import KIND, SqueezeSource

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)

PSI_MEM = (
    "some avg10=1.50 avg60=1.00 avg300=0.75 total=123\n"
    "full avg10=0.50 avg60=0.40 avg300=0.25 total=45\n"
)
PSI_IO = (
    "some avg10=3.00 avg60=2.00 avg300=1.00 total=9\n"
    "full avg10=2.00 avg60=1.00 avg300=0.50 total=8\n"
)


def _proc(
    root: Path,
    *,
    psi: bool = True,
    swap: tuple[int, int] = (2000000, 1500000),
    procs: dict[int, tuple[str, str | None]] | None = None,
) -> Path:
    (root / "meminfo").write_text(
        f"MemTotal: 16000000 kB\nMemAvailable: 4000000 kB\n"
        f"SwapTotal: {swap[0]} kB\nSwapFree: {swap[1]} kB\n"
    )
    if psi:
        (root / "pressure").mkdir()
        (root / "pressure" / "memory").write_text(PSI_MEM)
        (root / "pressure" / "io").write_text(PSI_IO)
    for pid, (comm, rss) in (procs or {}).items():
        d = root / str(pid)
        d.mkdir()
        (d / "comm").write_text(comm + "\n")
        if rss is not None:
            (d / "status").write_text(f"Name:\t{comm}\nVmRSS:\t{rss} kB\n")
    return root


def test_normal(tmp_path: Path) -> None:
    proc = _proc(
        tmp_path,
        procs={
            1: ("claude", "1000"),
            2: ("claude", "500"),
            3: ("bash", "99"),
            4: ("claude-x", "7"),
        },
    )
    (tmp_path / "self").mkdir()  # non-pid entry is ignored
    assert collect_pressure(proc_dir=proc) == {
        "memory_some_avg10": 1.5,
        "memory_some_avg300": 0.75,
        "memory_full_avg10": 0.5,
        "memory_full_avg300": 0.25,
        "io_some_avg10": 3.0,
        "io_some_avg300": 1.0,
        "io_full_avg10": 2.0,
        "io_full_avg300": 0.5,
        "swap_total_bytes": 2000000 * 1024,
        "swap_free_bytes": 1500000 * 1024,
        "swap_used_bytes": 500000 * 1024,
        "mem_available_bytes": 4000000 * 1024,
        "claude_processes": 2,
        "claude_rss_bytes": 1500 * 1024,
    }


def test_heavy_swap(tmp_path: Path) -> None:
    m = collect_pressure(proc_dir=_proc(tmp_path, swap=(2000000, 0)))
    assert m["swap_used_bytes"] == 2000000 * 1024
    assert m["claude_processes"] == 0
    assert m["claude_rss_bytes"] == 0


def test_no_psi_gives_nulls(tmp_path: Path) -> None:
    m = collect_pressure(proc_dir=_proc(tmp_path, psi=False))
    assert m["memory_some_avg10"] is None
    assert m["io_full_avg300"] is None
    assert m["swap_total_bytes"] == 2000000 * 1024


def test_empty_proc_never_fails(tmp_path: Path) -> None:
    m = collect_pressure(proc_dir=tmp_path)
    assert m["mem_available_bytes"] is None
    assert m["swap_used_bytes"] is None
    assert m["claude_processes"] == 0


def test_unreadable_pids(tmp_path: Path) -> None:
    proc = _proc(tmp_path, procs={1: ("claude", None)})
    (tmp_path / "2").mkdir()  # no comm at all (process vanished)
    d = tmp_path / "3"
    d.mkdir()
    (d / "comm").write_text("claude\n")
    (d / "status").write_text("VmRSS:\tgarbage kB\n")
    m = collect_pressure(proc_dir=proc)
    assert m["claude_processes"] == 2
    assert m["claude_rss_bytes"] == 0


async def test_source_emits_one_pressure_record(tmp_path: Path) -> None:
    source = SqueezeSource(60, 180, proc_dir=_proc(tmp_path), now=lambda: NOW)
    [record] = await source.fetch()
    assert (record.source, record.kind, record.external_id) == ("squeeze", KIND, NOW.isoformat())
    assert record.payload["swap_used_bytes"] == 500000 * 1024
    assert record.observed_at == NOW


def test_registered_by_default_and_can_be_disabled() -> None:
    def make(**extra: object) -> Settings:
        return Settings(  # type: ignore[call-arg]
            _env_file=None,
            database_url="postgresql://u@h/db",
            home_lat=55.68,
            home_lon=12.57,
            **extra,
        )

    [s] = [s for s in default_registry(make()).all() if s.name == "squeeze"]
    assert (s.interval_minutes, s.max_age_minutes) == (60, 180)
    assert not is_replayable(s)
    off = default_registry(make(squeeze_enabled=False))
    assert "squeeze" not in [x.name for x in off.all()]
