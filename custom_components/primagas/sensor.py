"""Sensor platform for Primagas integration."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import PrimagasDataUpdateCoordinator
from .const import DOMAIN, SENSOR_TYPES

_LOGGER = logging.getLogger(__name__)

SENSOR_DESCRIPTIONS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="tank_level",
        name="Tank Level",
        native_unit_of_measurement=PERCENTAGE,
        icon="mdi:propane-tank",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="tank_volume",
        name="Tank Volume",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        icon="mdi:propane-tank",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="last_reading",
        name="Last Reading",
        icon="mdi:clock-outline",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Primagas sensor platform."""
    coordinator: PrimagasDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    entities = [
        PrimagasSensor(coordinator, config_entry, description)
        for description in SENSOR_DESCRIPTIONS
    ]

    async_add_entities(entities)


class PrimagasSensor(CoordinatorEntity[PrimagasDataUpdateCoordinator], SensorEntity):
    """Representation of a Primagas sensor."""

    def __init__(
        self,
        coordinator: PrimagasDataUpdateCoordinator,
        config_entry: ConfigEntry,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._config_entry = config_entry
        
        # Set unique ID
        self._attr_unique_id = f"{config_entry.entry_id}_{description.key}"
        
        # Set device info
        self._attr_device_info = {
            "identifiers": {(DOMAIN, config_entry.entry_id)},
            "name": f"Primagas Tank {config_entry.data['asset_id']}",
            "manufacturer": "Primagas",
            "model": "Gas Tank",
            "sw_version": "1.0.0",
        }

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"Primagas {self.entity_description.name}"

    @property
    def native_value(self) -> Any:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None

        data = self.coordinator.data
        key = self.entity_description.key

        if key == "tank_level":
            return data.get("tank_level")
        elif key == "tank_volume":
            return data.get("tank_volume")
        elif key == "last_reading":
            timestamp = data.get("last_reading")
            if timestamp:
                try:
                    # Try to parse the timestamp
                    if isinstance(timestamp, str):
                        return dt_util.parse_datetime(timestamp)
                    elif isinstance(timestamp, datetime):
                        return timestamp
                except (ValueError, TypeError):
                    _LOGGER.warning("Could not parse timestamp: %s", timestamp)
                    return None
            return None

        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional state attributes."""
        if not self.coordinator.data:
            return None

        attributes = {}
        
        # Add raw data for debugging
        if "raw_data" in self.coordinator.data:
            attributes["raw_data"] = self.coordinator.data["raw_data"]
        
        # Add account information
        attributes.update({
            "account_id": self._config_entry.data["account_id"],
            "delivery_point_id": self._config_entry.data["delivery_point_id"],
            "asset_id": self._config_entry.data["asset_id"],
        })

        return attributes

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()
        _LOGGER.debug("Added Primagas sensor: %s", self.entity_id)

    async def async_will_remove_from_hass(self) -> None:
        """When entity will be removed from hass."""
        await super().async_will_remove_from_hass()
        _LOGGER.debug("Removing Primagas sensor: %s", self.entity_id)