"""API client for Primagas."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Optional

import aiohttp

from .auth import PrimagasAuth
from .const import API_BASE_URL, BUSINESS_UNIT

_LOGGER = logging.getLogger(__name__)


class PrimagasAuthError(Exception):
    """Authentication error."""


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

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=30)
            )
        return self.session

    async def _get_auth(self) -> PrimagasAuth:
        """Get or create auth handler."""
        if self.auth is None:
            session = await self._get_session()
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
            
            # For now, return the authorization URL for manual token extraction
            auth_url = auth.get_authorization_url()
            _LOGGER.warning(
                "OAuth2 flow requires manual intervention. "
                "Please visit this URL and extract tokens manually: %s",
                auth_url
            )
            
            # In a production environment, you would implement proper OAuth2 flow
            # or provide a way for users to manually input tokens
            return False
            
        except Exception as err:
            _LOGGER.error("Authentication failed: %s", err)
            raise PrimagasAuthError(f"Authentication failed: {err}") from err

    def set_tokens(self, access_token: str, refresh_token: str = None) -> None:
        """Set authentication tokens manually."""
        if self.auth:
            self.auth.set_tokens(access_token, refresh_token)

    async def _ensure_authenticated(self) -> None:
        """Ensure we have a valid access token."""
        auth = await self._get_auth()
        if not await auth.ensure_valid_token():
            raise PrimagasAuthError("No valid authentication token available")

    async def get_tank_readings(self) -> Dict[str, Any]:
        """Get tank readings from the API."""
        try:
            await self._ensure_authenticated()
            session = await self._get_session()
            auth = await self._get_auth()
            
            # Build API URL
            api_url = (
                f"{API_BASE_URL}/business-units/{BUSINESS_UNIT}"
                f"/accounts/{self.account_id}"
                f"/delivery-points/{self.delivery_point_id}"
                f"/assets/{self.asset_id}/readings"
            )
            
            # Add filter parameter if needed
            params = {"$filter": ""}  # You can add filters here if needed
            
            headers = auth.get_auth_headers()
            
            _LOGGER.debug("Making API request to: %s", api_url)
            
            async with session.get(api_url, headers=headers, params=params) as response:
                if response.status == 401:
                    # Token expired, try to refresh
                    _LOGGER.info("Token expired, attempting to refresh")
                    if await auth.ensure_valid_token():
                        headers = auth.get_auth_headers()
                        async with session.get(api_url, headers=headers, params=params) as retry_response:
                            retry_response.raise_for_status()
                            data = await retry_response.json()
                    else:
                        raise PrimagasAuthError("Failed to refresh authentication token")
                elif response.status == 200:
                    data = await response.json()
                else:
                    error_text = await response.text()
                    _LOGGER.error("API request failed: %s - %s", response.status, error_text)
                    response.raise_for_status()
                
                _LOGGER.debug("API response received: %s", data)
                return self._parse_tank_data(data)
                
        except PrimagasAuthError:
            raise
        except aiohttp.ClientError as err:
            _LOGGER.error("API request failed: %s", err)
            raise PrimagasAPIError(f"API request failed: {err}") from err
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
        try:
            data = await self.get_tank_readings()
            return data is not None
        except Exception as err:
            _LOGGER.error("Connection test failed: %s", err)
            return False