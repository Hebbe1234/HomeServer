from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = ROOT / "docs" / "home-assistant.md"


def test_runbook_covers_required_topics() -> None:
    text = RUNBOOK.read_text().lower()
    for word in ["ha_host", "onboarding", "ha_config", "restart", "stale", "kiosk"]:
        assert word in text, word


def test_runbook_gives_tablet_url_and_backup_gap() -> None:
    text = RUNBOOK.read_text()
    assert "http://<server-lan-ip>:8123/dashboard-homeserver" in text
    assert "#66" in text


def test_readme_links_to_runbook() -> None:
    readme = (ROOT / "README.md").read_text()
    assert "docs/home-assistant.md" in readme
    deploy = readme.split("## Deploy to the home server", 1)[1].split("\n## ", 1)[0]
    assert "docs/home-assistant.md" in deploy
