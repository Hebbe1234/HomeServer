from fastapi.testclient import TestClient

from homeserver.core.config import Settings
from homeserver.main import create_app


def test_large_answers_are_compressed() -> None:
    settings = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    client = TestClient(create_app(settings))  # no lifespan: no database, no scheduler

    answer = client.get("/openapi.json", headers={"Accept-Encoding": "gzip", "Host": "localhost"})

    assert answer.status_code == 200
    assert answer.headers["content-encoding"] == "gzip"
