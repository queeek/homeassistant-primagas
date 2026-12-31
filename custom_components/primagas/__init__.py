"""The Primagas integration."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PrimagasAPI, PrimagasAuthError, PrimagasAPIError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

UPDATE_INTERVAL = timedelta(minutes=30)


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
    )

    # Create coordinator
    coordinator = PrimagasDataUpdateCoordinator(hass, api)

    # Fetch initial data so we have data when entities subscribe
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await api.close()
        raise

    hass.data[DOMAIN][entry.entry_id] = coordinator

    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.api.close()

    return unload_ok


class PrimagasDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from the Primagas API."""

    def __init__(self, hass: HomeAssistant, api: PrimagasAPI) -> None:
        """Initialize."""
        self.api = api
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )

    async def _async_update_data(self):
        """Update data via library."""
        try:
            return await self.api.get_tank_readings()
        except (PrimagasAuthError, PrimagasAPIError) as exception:
            raise UpdateFailed(exception) from exception