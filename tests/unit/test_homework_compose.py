from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_compose_passes_the_homework_settings_to_the_app() -> None:
    env = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]["app"]["environment"]

    assert env["HOMESERVER_HOMEWORK_LABEL"] == "${HOMESERVER_HOMEWORK_LABEL:-lektie}"
    assert env["HOMESERVER_HOMEWORK_SKIP_WORDS"] == "${HOMESERVER_HOMEWORK_SKIP_WORDS:-}"
