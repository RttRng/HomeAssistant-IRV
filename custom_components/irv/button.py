import asyncio

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers import entity_registry as er

from .const import BUTTONS, DOMAIN, TOPIC_STATUS

# unique_id of the removed "Goodbye" button (irv_button_<topic>)
_OLD_GOODBYE_UNIQUE_ID = "irv_button_status"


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


class IRVCheckButton(ButtonEntity):
    """Marks every board offline (goodbye), waits 1 s, then sends check.

    Boards that are really alive answer the check and come back online;
    dead ones stay offline. Keeps the old name/unique_id, so the entity
    is still button.check.
    """

    def __init__(self, handler):
        self.handler = handler
        self._attr_name = "Check"
        self._attr_unique_id = "irv_button_check"

    async def async_press(self):
        await self.handler.publish(TOPIC_STATUS, "goodbye", retain=False, qos=1)
        await asyncio.sleep(1)
        await self.handler.publish("check", "ALL", retain=False, qos=1)


class IRVReloadButton(ButtonEntity):
    """Reloads the whole integration: all entities are unloaded and rebuilt
    from the (retained) discovery messages, no HA restart needed."""

    def __init__(self, hass, entry):
        self.hass = hass
        self._entry = entry
        self._attr_name = "Reload"
        self._attr_unique_id = "irv_button_reload"

    async def async_press(self):
        # Run as a separate task: the reload removes this very entity,
        # which must not happen inside its own press call.
        self.hass.async_create_task(
            self.hass.config_entries.async_reload(self._entry.entry_id)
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

    # The Goodbye button is gone (Check does it now): drop its stale registry entry.
    registry = er.async_get(hass)
    old = registry.async_get_entity_id("button", DOMAIN, _OLD_GOODBYE_UNIQUE_ID)
    if old:
        registry.async_remove(old)

    entities = [
        IRVButton(handler, name, topic, payload)
        for name, topic, payload in BUTTONS
    ]
    entities.append(IRVCheckButton(handler))
    entities.append(IRVReloadButton(hass, entry))
    entities.append(IRVSendAllSwitchesButton(handler))

    async_add_entities(entities)