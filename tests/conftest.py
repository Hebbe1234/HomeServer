import pytest


@pytest.fixture(autouse=True)
def _auth_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Existing API tests call the app anonymously; auth tests opt in with auth_enforce=True."""
    monkeypatch.setenv("HOMESERVER_AUTH_ENFORCE", "false")
    monkeypatch.delenv("HOMESERVER_TRUSTED_NETWORKS", raising=False)
