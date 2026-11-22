import pytest

from tests.integration.guard import check_test_database_url

TEST_URL = "postgresql://u:p@localhost:5432/homeserver_test"
APP_URL = "postgresql://u:p@localhost:5432/homeserver"


def test_accepts_database_with_test_in_name() -> None:
    check_test_database_url(TEST_URL, APP_URL)
    check_test_database_url(TEST_URL, None)


def test_refuses_database_without_test_in_name() -> None:
    with pytest.raises(ValueError, match="test"):
        check_test_database_url(APP_URL, None)


def test_refuses_url_equal_to_app_database_url() -> None:
    with pytest.raises(ValueError, match="HOMESERVER_DATABASE_URL"):
        check_test_database_url(TEST_URL, TEST_URL)


def test_refuses_url_without_database_name() -> None:
    with pytest.raises(ValueError):
        check_test_database_url("postgresql://u:p@localhost:5432", None)
