"""Sensor platform for Primagas integration."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfVolume, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.entity import EntityCategory

from . import PrimagasDataUpdateCoordinator
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SENSOR_DESCRIPTIONS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="asset_id",
        translation_key="asset_id",
        icon="mdi:propane-tank",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="asset_number",
        translation_key="asset_number",
        icon="mdi:identifier",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="tank_level",
        translation_key="tank_level",
        native_unit_of_measurement=PERCENTAGE,
        icon="mdi:propane-tank",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="tank_volume",
        translation_key="tank_volume",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        icon="mdi:propane-tank",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="last_reading",
        translation_key="last_reading",
        icon="mdi:clock-outline",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    SensorEntityDescription(
        key="tank_capacity",
        translation_key="tank_capacity",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        icon="mdi:propane-tank",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="remaining_days",
        translation_key="remaining_days",
        native_unit_of_measurement=UnitOfTime.DAYS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="next_delivery",
        translation_key="next_delivery",
        icon="mdi:truck-delivery",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    SensorEntityDescription(
        key="next_order",
        translation_key="next_order",
        icon="mdi:calendar-check",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    SensorEntityDescription(
        key="predicted_runout",
        translation_key="predicted_runout",
        icon="mdi:calendar-alert",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    SensorEntityDescription(
        key="last_inner_maintenance",
        translation_key="last_inner_maintenance",
        icon="mdi:wrench",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="last_outer_maintenance",
        translation_key="last_outer_maintenance",
        icon="mdi:wrench",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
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

    _attr_has_entity_name = True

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
        asset_info = coordinator.data["asset_info"]
        self._attr_device_info = {
            "identifiers": {(DOMAIN, config_entry.entry_id)},
            "name": f"Primagas Tank {asset_info.get('asset_number') or config_entry.data['asset_id']}",
            "manufacturer": "Primagas",
            "model": "Gas Tank",
            "serial_number": None,
        }

    @property
    def native_value(self) -> Any:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None

        if self.entity_description.key == "asset_id":
            return self._config_entry.data["asset_id"]
        if self.entity_description.key == "asset_number":
            return self.coordinator.data["asset_info"].get("asset_number")
        return self.coordinator.data.get(self.entity_description.key)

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
        attributes.update(self.coordinator.data["asset_info"])

        return attributes

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return super().available and self.native_value is not None

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()
        _LOGGER.debug("Added Primagas sensor: %s", self.entity_id)

    async def async_will_remove_from_hass(self) -> None:
        """When entity will be removed from hass."""
        await super().async_will_remove_from_hass()
        _LOGGER.debug("Removing Primagas sensor: %s", self.entity_id)