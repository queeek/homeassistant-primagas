"""API client for Primagas."""
from __future__ import annotations

import logging
import asyncio
import re
from html import unescape
from typing import Any, Dict, Optional

import aiohttp
from yarl import URL

from .auth import PrimagasAuth, PrimagasAuthError
from .const import API_BASE_URL, BUSINESS_UNIT, PORTAL_URL

_LOGGER = logging.getLogger(__name__)


class PrimagasAPIError(Exception):
    """API error."""


class PrimagasAPI:
    """API client for Primagas."""

    def __init__(
        self,
        username: str,
        password: str,
        account_id: str,
        delivery_point_id: str,
        asset_id: str,
    ) -> None:
        """Initialize the API client."""
        self.username = username
        self.password = password
        self.account_id = account_id
        self.delivery_point_id = delivery_point_id
        self.asset_id = asset_id
        self.session: Optional[aiohttp.ClientSession] = None
        self.auth: Optional[PrimagasAuth] = None
        self._subscription_key: str | None = None
        self._auth_lock = asyncio.Lock()

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=30),
                # Azure AD B2C rejects quoted cookie values.
                cookie_jar=aiohttp.CookieJar(quote_cookie=False),
            )
            self.auth = None
            self._subscription_key = None
        return self.session

    async def _get_auth(self) -> PrimagasAuth:
        """Get or create auth handler."""
        session = await self._get_session()
        if self.auth is None:
            self.auth = PrimagasAuth(session)
        return self.auth

    async def close(self) -> None:
        """Close the session."""
        if self.session and not self.session.closed:
            await self.session.close()

    async def authenticate(self) -> bool:
        """Authenticate with Primagas API using OAuth2 flow."""
        try:
            auth = await self._get_auth()
            await auth.authenticate(self.username, self.password)
            return True
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise PrimagasAPIError("Could not connect to Primagas sign-in service") from err

    def set_tokens(self, access_token: str, refresh_token: str = None) -> None:
        """Set authentication tokens manually."""
        if self.auth:
            self.auth.set_tokens(access_token, refresh_token)

    async def _ensure_authenticated(self, force_refresh: bool = False) -> None:
        """Ensure we have a valid access token."""
        async with self._auth_lock:
            auth = await self._get_auth()
            if not force_refresh and auth.is_token_valid():
                return
            if auth.refresh_token:
                try:
                    await auth.refresh_access_token()
                    return
                except PrimagasAuthError:
                    _LOGGER.info("Primagas token renewal rejected; signing in again")
            await self.authenticate()

    async def _get_api_headers(self) -> dict[str, str]:
        """Include the gateway headers published by the customer portal."""
        async with self._auth_lock:
            session = await self._get_session()
            if self._subscription_key is None:
                async with session.get(PORTAL_URL, allow_redirects=False) as response:
                    if response.status != 200:
                        raise PrimagasAPIError(
                            f"Could not load Primagas portal configuration (HTTP {response.status})"
                        )
                    page = await response.text()
                portal = URL(PORTAL_URL)
                scripts = [
                    portal.join(URL(unescape(src)))
                    for src in re.findall(
                        r"""<script\b[^>]*\bsrc=["']([^"']+)["']""", page, re.IGNORECASE
                    )
                ]
                app_scripts = [
                    url for url in scripts
                    if url.origin() == portal.origin()
                    and re.fullmatch(r"/_next/static/chunks/pages/_app-[^/]+\.js", url.path)
                ]
                if len(app_scripts) != 1:
                    raise PrimagasAPIError("Could not locate Primagas portal API configuration")
                async with session.get(app_scripts[0], allow_redirects=False) as response:
                    if response.status != 200:
                        raise PrimagasAPIError(
                            f"Could not load Primagas portal application (HTTP {response.status})"
                        )
                    script = await response.text()
                match = re.search(
                    r"""restApiHeaders\s*:\s*\{[^{}]*["']Ocp-Apim-Subscription-Key["']"""
                    r"""\s*:\s*String\(\s*["']([0-9a-fA-F]{32})["']\s*\)""",
                    script,
                )
                if not match:
                    raise PrimagasAPIError("Could not read Primagas portal API subscription key")
                self._subscription_key = match.group(1)
            auth = await self._get_auth()
            return {
                **auth.get_auth_headers(),
                "cp-client": "web",
                "assetType": "Tank",
                "Ocp-Apim-Subscription-Key": self._subscription_key,
            }

    async def get_tank_readings(self) -> Dict[str, Any]:
        """Get tank readings from the API."""
        try:
            await self._ensure_authenticated()
            session = await self._get_session()
            
            # Build API URL
            api_url = (
                f"{API_BASE_URL}/business-units/{BUSINESS_UNIT}"
                f"/accounts/{self.account_id}"
                f"/delivery-points/{self.delivery_point_id}"
                f"/assets/{self.asset_id}/readings"
            )
            
            _LOGGER.debug("Making API request to: %s", api_url)

            for attempt in range(2):
                headers = await self._get_api_headers()
                async with session.get(
                    api_url, headers=headers, allow_redirects=False
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_tank_data(data)
                    if response.status == 401:
                        challenge = response.headers.get("WWW-Authenticate", "").lower()
                        if "azureapimanagementkey" in challenge:
                            if attempt == 0:
                                self._subscription_key = None
                                _LOGGER.info("Primagas gateway key rejected; reloading portal configuration")
                                continue
                            raise PrimagasAPIError("Primagas API gateway rejected the subscription key")
                        if attempt == 0:
                            _LOGGER.info("Primagas access token rejected; renewing authentication")
                            await self._ensure_authenticated(force_refresh=True)
                            continue
                        raise PrimagasAuthError("Primagas rejected the renewed access token")
                    response.raise_for_status()
                    raise PrimagasAPIError(f"Unexpected Primagas API response (HTTP {response.status})")
            raise PrimagasAPIError("Primagas API request failed after retry")
                
        except PrimagasAuthError:
            raise
        except PrimagasAPIError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise PrimagasAPIError("Could not retrieve Primagas tank readings") from err
        except Exception as err:
            _LOGGER.error("Unexpected error getting tank readings: %s", err)
            raise PrimagasAPIError(f"Unexpected error: {err}") from err

    def _parse_tank_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Parse tank data from API response."""
        try:
            _LOGGER.debug("Parsing tank data: %s", data)
            
            # Handle different possible response structures
            readings = []
            if isinstance(data, dict):
                if "value" in data:
                    readings = data["value"]
                elif "readings" in data:
                    readings = data["readings"]
                elif "data" in data:
                    readings = data["data"]
                else:
                    # Assume the data itself is the reading
                    readings = [data]
            elif isinstance(data, list):
                readings = data
            
            if not readings:
                _LOGGER.warning("No readings found in API response")
                return {
                    "tank_level": None,
                    "tank_volume": None,
                    "last_reading": None,
                    "raw_data": data,
                }
            
            # Get the most recent reading (assume first is most recent)
            latest_reading = readings[0] if readings else {}
            
            # Try different possible field names for tank level
            tank_level = (
                latest_reading.get("level_percentage") or
                latest_reading.get("levelPercentage") or
                latest_reading.get("level") or
                latest_reading.get("percentage") or
                latest_reading.get("fill_level")
            )
            
            # Try different possible field names for tank volume
            tank_volume = (
                latest_reading.get("volume_liters") or
                latest_reading.get("volumeLiters") or
                latest_reading.get("volume") or
                latest_reading.get("liters") or
                latest_reading.get("current_volume")
            )
            
            # Try different possible field names for timestamp
            last_reading = (
                latest_reading.get("timestamp") or
                latest_reading.get("reading_date") or
                latest_reading.get("date") or
                latest_reading.get("created_at") or
                latest_reading.get("measured_at")
            )
            
            result = {
                "tank_level": tank_level,
                "tank_volume": tank_volume,
                "last_reading": last_reading,
                "raw_data": latest_reading,
            }
            
            _LOGGER.debug("Parsed tank data: %s", result)
            return result
            
        except Exception as err:
            _LOGGER.error("Failed to parse tank data: %s", err)
            raise PrimagasAPIError(f"Failed to parse tank data: {err}") from err

    async def test_connection(self) -> bool:
        """Test the connection to the API."""
        data = await self.get_tank_readings()
        return data is not None