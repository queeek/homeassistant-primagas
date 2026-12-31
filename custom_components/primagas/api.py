"""API client for Primagas."""
from __future__ import annotations

import logging
import asyncio
import re
import math
from datetime import datetime
from html import unescape
from typing import Any, Optional

import aiohttp
from yarl import URL

from .auth import PrimagasAuth, PrimagasAuthError
from .const import (
    API_BASE_URL, BUSINESS_UNIT, CUSTOMER_PORTALS_API_BASE_URL, PORTAL_URL, USER_INFO_URL,
)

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
        session: aiohttp.ClientSession,
        auth_session: aiohttp.ClientSession,
    ) -> None:
        """Initialize the API client."""
        self.username = username
        self.password = password
        self.account_id = account_id
        self.delivery_point_id = delivery_point_id
        self.asset_id = asset_id
        self.session = session
        self.auth_session = auth_session
        self.auth: Optional[PrimagasAuth] = None
        self._subscription_key: str | None = None
        self._auth_lock = asyncio.Lock()

    async def _get_auth(self) -> PrimagasAuth:
        """Get or create auth handler."""
        if self.auth is None:
            self.auth = PrimagasAuth(self.auth_session)
        return self.auth

    async def close(self) -> None:
        """Release the login client without closing HA's shared connector."""
        self.auth_session.detach()

    async def authenticate(self) -> bool:
        """Authenticate with Primagas API using OAuth2 flow."""
        try:
            auth = await self._get_auth()
            await auth.authenticate(self.username, self.password)
            return True
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise PrimagasAPIError("Could not connect to Primagas sign-in service") from err

    def set_tokens(self, access_token: str, refresh_token: str | None = None) -> None:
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
            session = self.session
            if self._subscription_key is None:
                async with session.get(PORTAL_URL, allow_redirects=False, timeout=30) as response:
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
                async with session.get(app_scripts[0], allow_redirects=False, timeout=30) as response:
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

    async def _request_api_json(self, api_url: str) -> dict[str, Any]:
        """Fetch API data, distinguishing gateway and credential failures."""
        for attempt in range(2):
            headers = await self._get_api_headers()
            async with self.session.get(
                api_url, headers=headers, allow_redirects=False, timeout=30
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    if not isinstance(data, dict):
                        raise PrimagasAPIError("Primagas returned an invalid JSON object")
                    return data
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
                if response.status == 403:
                    raise PrimagasAuthError("Primagas denied access to the requested data")
                response.raise_for_status()
                raise PrimagasAPIError(f"Unexpected Primagas API response (HTTP {response.status})")
        raise PrimagasAPIError("Primagas API request failed after retry")

    async def get_account_ids(self) -> list[str]:
        """Read the linked accounts from the portal's authenticated user info."""
        try:
            await self._ensure_authenticated()
            data = await self._request_api_json(USER_INFO_URL)
            user = data.get("user")
            if not isinstance(user, dict) or not isinstance(user.get("group-scopes"), list):
                raise PrimagasAPIError("Primagas returned invalid user account information")
            accounts: list[str] = []
            for group in user["group-scopes"]:
                if not isinstance(group, dict):
                    raise PrimagasAPIError("Primagas returned an invalid account group")
                scope = group.get("scope")
                if scope is None:
                    continue
                if not isinstance(scope, dict):
                    raise PrimagasAPIError("Primagas returned an invalid account scope")
                account = scope.get("account")
                if account is None:
                    continue
                if not isinstance(account, str) or not account.strip():
                    raise PrimagasAPIError("Primagas returned an invalid account ID")
                account = account.strip()
                if account not in accounts:
                    accounts.append(account)
            return accounts
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise PrimagasAPIError("Could not retrieve Primagas accounts") from err
        except ValueError as err:
            raise PrimagasAPIError("Primagas returned invalid user info JSON") from err

    @staticmethod
    def _unique_ids(items: Any, field: str) -> list[str]:
        """Validate identifiers from an API list while preserving their order."""
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise PrimagasAPIError(f"Primagas returned an invalid {field} list")
        ids: list[str] = []
        for item in items:
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise PrimagasAPIError(f"Primagas returned an invalid {field}")
            value = value.strip()
            if value not in ids:
                ids.append(value)
        return ids

    async def get_delivery_point_ids(self) -> list[str]:
        """Read delivery addresses belonging to the selected account."""
        try:
            await self._ensure_authenticated()
            data = await self._request_api_json(
                f"{CUSTOMER_PORTALS_API_BASE_URL}/business-units/{BUSINESS_UNIT}"
                f"/accounts/{self.account_id}/delivery-points"
            )
            return self._unique_ids(data.get("results"), "deliveryAddressId")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise PrimagasAPIError("Could not retrieve Primagas delivery points") from err
        except ValueError as err:
            raise PrimagasAPIError("Primagas returned invalid delivery point JSON") from err

    async def _get_tank_assets(self) -> list[dict[str, Any]]:
        """Fetch tank assets for the selected account and delivery point."""
        await self._ensure_authenticated()
        data = await self._request_api_json(
            f"{API_BASE_URL}/business-units/{BUSINESS_UNIT}/accounts/{self.account_id}"
            f"/delivery-points/{self.delivery_point_id}/assets"
        )
        assets = data.get("assets")
        if not isinstance(assets, list) or not all(
            isinstance(item, dict) and isinstance(item.get("assetType"), str) for item in assets
        ):
            raise PrimagasAPIError("Primagas returned an invalid assets list")
        return [item for item in assets if item["assetType"] == "Tank"]

    async def get_asset_ids(self) -> list[str]:
        """Read actual tank IDs, excluding meters and other asset types."""
        try:
            return self._unique_ids(await self._get_tank_assets(), "assetId")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise PrimagasAPIError("Could not retrieve Primagas tank assets") from err
        except ValueError as err:
            raise PrimagasAPIError("Primagas returned invalid asset JSON") from err

    async def get_tank_readings(self) -> dict[str, Any]:
        """Fetch the configured tank, its readings, and its forecast together."""
        try:
            assets = await self._get_tank_assets()
            delivery_url = (
                f"{API_BASE_URL}/business-units/{BUSINESS_UNIT}"
                f"/accounts/{self.account_id}"
                f"/delivery-points/{self.delivery_point_id}"
            )
            asset = next((item for item in assets if item.get("assetId") == self.asset_id), None)
            if asset is None:
                raise PrimagasAPIError("The configured tank was not found in this delivery point")
            readings = await self._request_api_json(
                f"{delivery_url}/assets/{self.asset_id}/readings"
            )
            return self._parse_tank_data(readings, asset)
        except (PrimagasAuthError, PrimagasAPIError):
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise PrimagasAPIError("Could not retrieve Primagas tank readings") from err
        except ValueError as err:
            raise PrimagasAPIError("Primagas returned invalid JSON data") from err

    @staticmethod
    def _number(value: Any, field: str) -> float | None:
        """Validate a numeric API field without discarding zero."""
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise PrimagasAPIError(f"Invalid numeric Primagas field: {field}")
        return float(value)

    @staticmethod
    def _timestamp(value: Any, field: str) -> datetime | None:
        """Parse an API timestamp with an explicit timezone."""
        if value is None:
            return None
        try:
            if not isinstance(value, str):
                raise ValueError
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.utcoffset() is None:
                raise ValueError
            return parsed
        except ValueError as err:
            raise PrimagasAPIError(f"Invalid Primagas timestamp: {field}") from err

    def _parse_tank_data(self, data: dict[str, Any], asset: dict[str, Any]) -> dict[str, Any]:
        """Map the portal's actual readings and asset fields to entity values."""
        readings = data.get("results")
        if not isinstance(readings, list):
            raise PrimagasAPIError("Primagas returned an invalid readings list")
        latest: dict[str, Any] | None = None
        latest_time: datetime | None = None
        latest_level: float | None = None
        for reading in readings:
            if not isinstance(reading, dict) or reading.get("readingUnit") != "%":
                raise PrimagasAPIError("Primagas returned an unsupported tank reading")
            timestamp = self._timestamp(reading.get("readingDateTime"), "readingDateTime")
            level = self._number(reading.get("reading"), "reading")
            if timestamp is None or level is None:
                raise PrimagasAPIError("Primagas returned an incomplete tank reading")
            if latest_time is None or timestamp > latest_time:
                latest, latest_time, latest_level = reading, timestamp, level
        if not readings:
            _LOGGER.warning("Primagas returned no historical tank readings")
        level = self._number(asset.get("assetCurrentLevelPercentage"), "assetCurrentLevelPercentage")
        if level is None:
            level = latest_level
        if level is None:
            raise PrimagasAPIError("Primagas returned no tank level")
        forecast = asset.get("tankForecast")
        if forecast is None:
            forecast = {}
        if not isinstance(forecast, dict):
            raise PrimagasAPIError("Primagas returned an invalid tank forecast")
        return {
            "tank_level": level,
            "tank_volume": self._number(asset.get("assetCurrentFillingVolume"), "assetCurrentFillingVolume"),
            "tank_capacity": self._number(asset.get("assetCapacity"), "assetCapacity"),
            "last_reading": latest_time,
            "remaining_days": self._number(forecast.get("stockLeftInDays"), "stockLeftInDays"),
            "next_delivery": self._timestamp(
                forecast.get("predictedReplenishmentDeliveryDate"), "predictedReplenishmentDeliveryDate"
            ),
            "next_order": self._timestamp(
                forecast.get("predictedReplenishmentOrderDate"), "predictedReplenishmentOrderDate"
            ),
            "predicted_runout": self._timestamp(forecast.get("predictedRunoutDate"), "predictedRunoutDate"),
            "last_inner_maintenance": self._timestamp(
                asset.get("innerAssetLatestMaintenanceDate"), "innerAssetLatestMaintenanceDate"
            ),
            "last_outer_maintenance": self._timestamp(
                asset.get("outerAssetLatestMaintenanceDate"), "outerAssetLatestMaintenanceDate"
            ),
            "asset_info": {
                "asset_number": asset.get("assetNumber"),
                "asset_status": asset.get("assetStatus"),
                "telemetry_enabled": asset.get("assetTelemetryEnabled"),
                "installation_type": asset.get("assetInstallationType"),
                "color": asset.get("assetColor"),
                "maximum_filling_level": self._number(
                    asset.get("assetMaximumFillingLevelPercentage"), "assetMaximumFillingLevelPercentage"
                ),
                "maximum_filling_volume": self._number(
                    asset.get("assetMaximumFillingVolume"), "assetMaximumFillingVolume"
                ),
                "forecast_updated_at": forecast.get("forecastDateTime"),
                "forecast_level": self._number(
                    forecast.get("estimatedCurrentFillingLevelPercentage"), "estimatedCurrentFillingLevelPercentage"
                ),
                "replenishment_level": self._number(
                    forecast.get("replenishmentFillingLevelPercentage"), "replenishmentFillingLevelPercentage"
                ),
                "replenishment_volume": self._number(
                    forecast.get("replenishmentVolumeToDeliverLiter"), "replenishmentVolumeToDeliverLiter"
                ),
            },
            "raw_data": {"reading": latest, "asset": asset},
        }

    async def test_connection(self) -> bool:
        """Test the connection to the API."""
        data = await self.get_tank_readings()
        return data is not None