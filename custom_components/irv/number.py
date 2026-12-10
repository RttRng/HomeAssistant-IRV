"""Number platform for IRV (desired duty cycle for PWM peripherals)."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode

from .const import DOMAIN, control_topic
from .peripheral import Peripheral


class IRVPWMNumber(NumberEntity):
    """Desired-state PWM. Publishes an int 0-100 to control/<board>/<n>."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_mode = NumberMode.SLIDER

    def __init__(self, handler, peripheral: Peripheral, device_info):
        self.handler = handler
        self.peripheral = peripheral
        self._mqtt_topic = control_topic(peripheral.board, peripheral.name)

        self._attr_device_info = device_info
        self._attr_has_entity_name = True
        self._attr_name = peripheral.name.replace("_", " ").title()
        self._attr_unique_id = f"irv_{peripheral.board}_{peripheral.name}_pwm"

        # None = desired value not known yet (never set, nothing saved)
        self._value: int | None = None

    @property
    def native_value(self):
        return self._value

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        saved = self.handler.get_saved_state(self)
        if saved is not None:
            # UI only: the retained MQTT message already tells the board.
            try:
                self._value = max(0, min(100, int(float(saved))))
            except (TypeError, ValueError):
                pass

    async def async_publish_state(self):
        """Publish the effective value (same settings as a switch).

        Switch on -> the slider value. Switch off (or not yet known) -> 0,
        ignoring the slider. The slider value and the switch state are
        remembered separately, so turning back on restores the level.
        """
        if self._value is not None:
            await self.handler.remember(self.unique_id, str(self._value))

        ents = self.handler.entities.get(self.peripheral.key, {})
        sw = ents.get("pwm_switch")
        on = sw.is_on if sw is not None else True

        if on is None and self._value is None:
            return  # nothing known yet
        if on is True and self._value is None:
            return

        await self.handler.publish(
            self._mqtt_topic,
            str(self._value if on is True else 0),
            retain=True,
            qos=2,
        )

    async def async_set_native_value(self, value: float):
        self._value = max(0, min(100, int(round(value))))
        self.async_write_ha_state()
        await self.async_publish_state()


async def async_setup_entry(hass, entry, async_add_entities):
    handler = hass.data[DOMAIN]["handler"]
    handler.add_number_entities = async_add_entities
    async_add_entities([])
