import pytest

from homeserver.core.config import Settings


def make(**extra: object) -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        **extra,  # type: ignore[arg-type]
    )


def test_defaults_deny_everyone() -> None:
    s = make(auth_enforce=True)
    assert s.auth_enforce is True
    assert s.trusted_network_list == []


def test_trusted_networks_parse_cidrs_and_hosts() -> None:
    s = make(trusted_networks="10.0.0.0/24, 192.168.1.5")
    assert [str(n) for n in s.trusted_network_list] == ["10.0.0.0/24", "192.168.1.5/32"]


@pytest.mark.parametrize(
    "bad", ["0.0.0.0/0", "127.0.0.1", "127.0.0.0/8", "::1", "::/0", "0.0.0.0/1", "nonsense"]
)
def test_trusted_networks_reject_loopback_and_everything(bad: str) -> None:
    with pytest.raises(ValueError):
        make(trusted_networks=bad)
