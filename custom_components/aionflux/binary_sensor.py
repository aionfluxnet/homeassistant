from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AionFluxCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    coordinator: AionFluxCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        AionFluxOnlineSensor(coordinator, device_id)
        for device_id in coordinator.data
    ]
    for device_id, device in coordinator.data.items():
        if device.get("telemetry", {}).get("door_open") is not None:
            entities.append(AionFluxDoorSensor(coordinator, device_id))
        if device.get("telemetry", {}).get("water_leak") is not None:
            entities.append(AionFluxLeakSensor(coordinator, device_id))
    async_add_entities(entities)


class AionFluxOnlineSensor(CoordinatorEntity, BinarySensorEntity):
    def __init__(self, coordinator: AionFluxCoordinator, device_id: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        dev = coordinator.data[device_id]
        slug = dev["dev_eui"]
        self._attr_unique_id = f"aionflux_{slug}_online"
        self._attr_name = f"{dev['name']} Online"
        self._attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, slug)},
            name=dev["name"],
            manufacturer="AionFlux",
            model="LoRaWAN Sensor",
            configuration_url=coordinator.api_url,
        )

    @property
    def is_on(self) -> bool:
        device = self.coordinator.data.get(self._device_id)
        return bool(device and device.get("is_online", False))


class AionFluxDoorSensor(CoordinatorEntity, BinarySensorEntity):
    def __init__(self, coordinator: AionFluxCoordinator, device_id: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        dev = coordinator.data[device_id]
        slug = dev["dev_eui"]
        self._attr_unique_id = f"aionflux_{slug}_door_open"
        self._attr_name = f"{dev['name']} Door"
        self._attr_device_class = BinarySensorDeviceClass.DOOR
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, slug)},
            name=dev["name"],
            manufacturer="AionFlux",
            model="LoRaWAN Sensor",
            configuration_url=coordinator.api_url,
        )

    @property
    def is_on(self) -> bool | None:
        device = self.coordinator.data.get(self._device_id)
        if not device:
            return None
        val = device.get("telemetry", {}).get("door_open")
        if val is None:
            return None
        return bool(val)


class AionFluxLeakSensor(CoordinatorEntity, BinarySensorEntity):
    """Water leak (rope / point leak sensors). ON = leak detected."""

    def __init__(self, coordinator: AionFluxCoordinator, device_id: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        dev = coordinator.data[device_id]
        slug = dev["dev_eui"]
        self._attr_unique_id = f"aionflux_{slug}_water_leak"
        self._attr_name = f"{dev['name']} Water Leak"
        self._attr_device_class = BinarySensorDeviceClass.MOISTURE
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, slug)},
            name=dev["name"],
            manufacturer="AionFlux",
            model="LoRaWAN Sensor",
            configuration_url=coordinator.api_url,
        )

    @property
    def is_on(self) -> bool | None:
        device = self.coordinator.data.get(self._device_id)
        if not device:
            return None
        val = device.get("telemetry", {}).get("water_leak")
        if val is None:
            return None
        return bool(val)
