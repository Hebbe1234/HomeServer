import homeserver


def test_package_exposes_version() -> None:
    assert homeserver.__version__ == "0.1.0"
