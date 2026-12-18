"""Binary sensor platform for IRV."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from .const import DOMAIN
from .peripheral import Peripheral


class IRVBinarySensor(BinarySensorEntity):
    """Actual on/off state of a RELE/VENTIL peripheral, fed from MQTT reports."""

    def __init__(self, handler, peripheral: Peripheral, device_info):
        self.handler = handler
        self.peripheral = peripheral

        self._attr_device_info = device_info
        self._attr_has_entity_name = True
        self._attr_name = peripheral.name.replace("_", " ").title()
        self._attr_unique_id = f"irv_{peripheral.board}_{peripheral.name}_state"

        self._state = False

    @property
    def is_on(self):
        return self._state

    def update_value(self, value):
        if self.hass is None:
            return
        self._state = bool(value)
        self.async_write_ha_state()


class IRVStatusBinarySensor(BinarySensorEntity):
    """Online/offline heartbeat status for a board (check/goodbye)."""

    def __init__(self, board: str, device_info):
        self.board = board

        self._attr_device_info = device_info
        self._attr_has_entity_name = True
        self._attr_name = "Status"
        self._attr_unique_id = f"irv_{board}_status"

        self._state = False

    @property
    def is_on(self):
        return self._state

    def set_online(self):
        self._state = True
        self.async_write_ha_state()

    def set_offline(self):
        self._state = False
        self.async_write_ha_state()


class IRVBrokerStatusBinarySensor(BinarySensorEntity):
    """MQTT broker loopback: off when a test message is sent, on when it
    comes back."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self):
        self._attr_name = "MQTT Broker Status"
        self._attr_unique_id = "irv_mqtt_broker_status"
        self._state = False

    @property
    def is_on(self):
        return self._state

    def set_state(self, state: bool):
        if self.hass is None:
            return
        self._state = state
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    handler = hass.data[DOMAIN]["handler"]
    handler.add_binary_sensor_entities = async_add_entities
    broker = IRVBrokerStatusBinarySensor()
    handler.broker_status_entity = broker
    async_add_entities([broker])