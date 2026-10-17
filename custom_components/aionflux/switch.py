from __future__ import annotations

import logging
import re

import aiohttp
from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AionFluxCoordinator

_LOGGER = logging.getLogger(__name__)

# Matches the relayN-on/relayN-off action ids the console's device profiles
# define (see iot-platform db/migrate_010_makerfabs_profiles.sql) -- any
# device whose profile has these gets a switch per channel, everything else
# (the vast majority of devices -- plain sensors) gets none.
_RELAY_ACTION_RE = re.compile(r"^relay(\d+)-(on|off)$")


def _relay_channels(device: dict) -> dict[str, dict[str, dict]]:
    """Group a device's actions into {channel_number: {"on": action, "off": action}}."""
    channels: dict[str, dict[str, dict]] = {}
    for action in device.get("actions", []):
        match = _RELAY_ACTION_RE.match(action.get("id", ""))
        if not match:
            continue
        channel, state = match.group(1), match.group(2)
        channels.setdefault(channel, {})[state] = action
    return channels


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    coordinator: AionFluxCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for device_id, device in coordinator.data.items():
        for channel, pair in _relay_channels(device).items():
            if "on" in pair and "off" in pair:
                entities.append(AionFluxRelaySwitch(coordinator, device_id, channel, pair))
    async_add_entities(entities)


class AionFluxRelaySwitch(CoordinatorEntity, SwitchEntity):
    """A single relay channel on a device like the AgroSense 4-Channel Relay.

    Reads its current state from the device's own latest telemetry
    (relay_N), the same source the AionFlux app/console use -- not from
    whatever we last commanded, so it self-corrects if a downlink didn't
    actually land on the physical device (LoRaWAN duty-cycle limits can
    delay/drop a downlink). Turning it on/off sends the real command through
    the same endpoint the app uses, so it actually reaches the device.
    """

    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(
        self,
        coordinator: AionFluxCoordinator,
        device_id: str,
        channel: str,
        actions: dict[str, dict],
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        self._channel = channel
        self._on_action_id = actions["on"]["id"]
        self._off_action_id = actions["off"]["id"]

        dev = coordinator.data[device_id]
        slug = dev["dev_eui"]
        custom_name = dev.get("relay_labels", {}).get(channel)
        name_suffix = custom_name if custom_name else f"Relay {channel}"

        self._attr_unique_id = f"aionflux_{slug}_relay_{channel}"
        self._attr_name = f"{dev['name']} {name_suffix}"
        self._attr_icon = "mdi:electric-switch"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, slug)},
            name=dev["name"],
            manufacturer="AionFlux",
            model="LoRaWAN Relay",
            configuration_url=coordinator.api_url,
        )

    @property
    def is_on(self) -> bool | None:
        device = self.coordinator.data.get(self._device_id)
        if not device:
            return None
        return device.get("telemetry", {}).get(f"relay_{self._channel}")

    async def async_turn_on(self, **kwargs) -> None:
        await self._send_action(self._on_action_id)

    async def async_turn_off(self, **kwargs) -> None:
        await self._send_action(self._off_action_id)

    async def _send_action(self, action_id: str) -> None:
        session = async_get_clientsession(self.coordinator.hass)
        try:
            async with session.post(
                f"{self.coordinator.api_url}/api/integrations/ha/devices/{self._device_id}/actions",
                headers={"Authorization": f"Bearer {self.coordinator.api_key}"},
                json={"actionId": action_id},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                if response.status == 403:
                    raise HomeAssistantError(
                        "AionFlux API key is missing the devices:command scope -- "
                        "edit the key in the AionFlux console and grant it, or "
                        "generate a new one."
                    )
                if response.status != 200:
                    body = await response.text()
                    raise HomeAssistantError(f"AionFlux API returned {response.status}: {body}")
        except aiohttp.ClientError as err:
            raise HomeAssistantError(f"Connection error: {err}") from err
        # The command is async over LoRaWAN -- request a refresh so the
        # switch's state catches up once the device actually reports it,
        # rather than waiting for the next scheduled poll.
        await self.coordinator.async_request_refresh()
