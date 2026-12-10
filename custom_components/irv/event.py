"""Event platform for IRV (one-shot BUTTON peripherals).

A BUTTON peripheral is the reverse of a switch: the board tells HA that
something happened by publishing to notification/<board>/<name>, and HA
fires a single "pressed" event. There is no state and nothing is
published back.
"""
from __future__ import annotations

import logging

from homeassistant.components import mqtt
from homeassistant.components.event import EventDeviceClass, EventEntity

from .const import DOMAIN, notification_topic
from .peripheral import Peripheral

_LOGGER = logging.getLogger(__name__)

EVENT_PRESSED = "pressed"


class IRVButtonEvent(EventEntity):
    """Fires 'pressed' once per message on notification/<board>/<name>."""

    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = [EVENT_PRESSED]

    def __init__(self, handler, peripheral: Peripheral, device_info):
        self.handler = handler
        self.peripheral = peripheral
        self._mqtt_topic = notification_topic(peripheral.board, peripheral.name)

        self._attr_device_info = device_info
        self._attr_has_entity_name = True
        self._attr_name = peripheral.name.replace("_", " ").title()
        self._attr_unique_id = f"irv_{peripheral.board}_{peripheral.name}_event"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        unsub = await mqtt.async_subscribe(
            self.hass, self._mqtt_topic, self._on_notification
        )
        self.async_on_remove(unsub)

    async def _on_notification(self, msg):
        # Any payload counts as a trigger. Retained messages are ignored so
        # a stale trigger isn't replayed on every HA restart/resubscribe.
        if getattr(msg, "retain", False):
            return
        self._trigger_event(EVENT_PRESSED)
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, async_add_entities):
    handler = hass.data[DOMAIN]["handler"]
    handler.add_event_entities = async_add_entities
    async_add_entities([])
