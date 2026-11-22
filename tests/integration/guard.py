from sqlalchemy.engine import make_url


def check_test_database_url(test_url: str, app_url: str | None) -> None:
    """Raise ValueError unless it is safe to wipe the database `test_url` points at.

    The integration fixtures drop and recreate the public schema, so the database name must
    contain "test" and must not be the application's own database.
    """
    if app_url and test_url == app_url:
        raise ValueError("HOMESERVER_TEST_DATABASE_URL must differ from HOMESERVER_DATABASE_URL")
    name = make_url(test_url).database
    if not name or "test" not in name.lower():
        raise ValueError(
            f"refusing to wipe database {name!r}: its name must contain 'test' "
            "(HOMESERVER_TEST_DATABASE_URL)"
        )
