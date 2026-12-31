"""The Primagas integration."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PrimagasAPI, PrimagasAuthError, PrimagasAPIError
from .const import DOMAIN, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Primagas from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # Create API client
    api = PrimagasAPI(
        username=entry.data["username"],
        password=entry.data["password"],
        account_id=entry.data["account_id"],
        delivery_point_id=entry.data["delivery_point_id"],
        asset_id=entry.data["asset_id"],
        session=async_get_clientsession(hass),
        # B2C needs isolated, unquoted cookies; polling uses HA's shared client.
        auth_session=async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar(quote_cookie=False)),
    )

    # Create coordinator
    coordinator = PrimagasDataUpdateCoordinator(hass, api, entry)

    # Fetch initial data so we have data when entities subscribe
    try:
        await coordinator.async_config_entry_first_refresh()
        hass.data[DOMAIN][entry.entry_id] = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        await api.close()
        raise
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.api.close()

    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply changed polling options."""
    await hass.config_entries.async_reload(entry.entry_id)


class PrimagasDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Class to manage fetching data from the Primagas API."""

    def __init__(self, hass: HomeAssistant, api: PrimagasAPI, entry: ConfigEntry) -> None:
        """Initialize."""
        self.api = api
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(
                minutes=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Update data via library."""
        try:
            return await self.api.get_tank_readings()
        except PrimagasAuthError as exception:
            raise ConfigEntryAuthFailed(str(exception)) from exception
        except PrimagasAPIError as exception:
            raise UpdateFailed(str(exception)) from exception