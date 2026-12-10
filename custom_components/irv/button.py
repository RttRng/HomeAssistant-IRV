from homeassistant.components.button import ButtonEntity

from .const import BUTTONS, DOMAIN, control_topic
from .peripheral import Peripheral


class IRVButton(ButtonEntity):
    """Static MQTT action button."""

    def __init__(self, handler, name, topic, payload):
        self.handler = handler
        self._attr_name = name
        self._attr_unique_id = f"irv_button_{topic.replace('/', '_')}"
        self.topic = topic
        self.payload = payload

    async def async_press(self):
        await self.handler.publish(self.topic, self.payload, retain=False, qos=1)


class IRVPWMCommandButton(ButtonEntity):
    """SWEEP-mode PWM command (ON/OFF/UP/DOWN) sent to control/<board>/<n>.

    One-shot: never retained, so a board reconnecting doesn't replay it,
    and nothing is saved/restored. The button is named after the label
    the board announced in discovery.
    """

    def __init__(self, handler, peripheral: Peripheral, device_info, attr, command):
        self.handler = handler
        self.peripheral = peripheral
        self._command = command
        self._mqtt_topic = control_topic(peripheral.board, peripheral.name)

        self._attr_device_info = device_info
        self._attr_has_entity_name = True
        self._attr_name = getattr(peripheral, attr)
        self._attr_unique_id = (
            f"irv_{peripheral.board}_{peripheral.name}_pwm_{command.lower()}"
        )

    async def async_press(self):
        await self.handler.publish(
            self._mqtt_topic, self._command, retain=False, qos=2
        )


class IRVSendAllSwitchesButton(ButtonEntity):
    """Re-sends every control entity's desired state (switches + SGReady)."""

    def __init__(self, handler):
        self.handler = handler
        self._attr_name = "Send All Controls"
        self._attr_unique_id = "irv_button_send_all_switches"  # kept so the entity isn't duplicated

    async def async_press(self):
        await self.handler.send_all_controls()

async def async_setup_entry(hass, entry, async_add_entities):
    handler = hass.data[DOMAIN]["handler"]
    handler.add_button_entities = async_add_entities

    entities = [
        IRVButton(handler, name, topic, payload)
        for name, topic, payload in BUTTONS
    ]
    entities.append(IRVSendAllSwitchesButton(handler))

    async_add_entities(entities)