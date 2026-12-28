"""Simkl API (AUTH V2, read-only). The refresh token does not rotate, so it stays in the config."""

from typing import Any

import httpx

BASE_URL = "https://api.simkl.com"
TIMEOUT_SECONDS = 60.0
APP = {"app-name": "homeserver", "app-version": "1.0"}
USER_AGENT = "homeserver/1.0"


class SimklFetchError(Exception):
    """A request failed; the message never carries a token or a response body."""


class SimklClient:
    def __init__(self, client_id: str, refresh_token: str, http: httpx.AsyncClient) -> None:
        self._client_id = client_id
        self._refresh_token = refresh_token
        self._http = http
        self._access_token: str | None = None

    async def _request(self, what: str, method: str, path: str, **kwargs: Any) -> Any:
        params = {"client_id": self._client_id, **APP, **kwargs.pop("params", {})}
        headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
        try:
            response = await self._http.request(
                method,
                BASE_URL + path,
                params=params,
                headers=headers,
                timeout=TIMEOUT_SECONDS,
                **kwargs,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise SimklFetchError(f"simkl {what} failed: HTTP {status}") from None
        except (httpx.HTTPError, ValueError) as exc:
            raise SimklFetchError(f"simkl {what} failed: {type(exc).__name__}") from None

    async def _get(self, what: str, path: str, params: dict[str, str] | None = None) -> Any:
        if self._access_token is None:
            token = await self._request(
                "token",
                "POST",
                "/oauth2/token",
                data={
                    "grant_type": "refresh_token",
                    "client_id": self._client_id,
                    "refresh_token": self._refresh_token,
                },
            )
            self._access_token = str(token["access_token"])
        headers = {"Authorization": f"Bearer {self._access_token}"}
        return await self._request(what, "GET", path, params=params or {}, headers=headers)

    async def activities(self) -> str:
        """When anything on the account last changed."""
        return str((await self._get("activities", "/sync/activities"))["all"])

    async def all_items(self, kind: str) -> list[Any]:
        """Every list entry of `shows` or `anime`, with the watched episodes."""
        data = await self._get(
            f"{kind} list",
            f"/sync/all-items/{kind}",
            {"extended": "full", "episode_watched_at": "yes", "include_all_episodes": "yes"},
        )
        return list((data or {}).get(kind, []))


class SimklHttpClient:
    """What the source uses in the app: a new HTTP client (and access token) for each call group."""

    def __init__(self, client_id: str, refresh_token: str) -> None:
        self._client_id = client_id
        self._refresh_token = refresh_token

    async def activities(self) -> str:
        async with httpx.AsyncClient() as http:
            return await SimklClient(self._client_id, self._refresh_token, http).activities()

    async def all_items(self, kind: str) -> list[Any]:
        async with httpx.AsyncClient() as http:
            return await SimklClient(self._client_id, self._refresh_token, http).all_items(kind)
