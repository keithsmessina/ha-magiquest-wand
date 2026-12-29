import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    DOMAIN,
    CONF_ENTITIES,
    CONF_UDP_PORT,
    CONF_ADMIN_SECONDS,
    CONF_ENABLE_FIZZLE,
    DEFAULT_UDP_PORT,
    DEFAULT_ADMIN_SECONDS,
    DEFAULT_ENABLE_FIZZLE,
)

def _build_schema(defaults: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_ENTITIES, default=defaults.get(CONF_ENTITIES, [])
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=["light", "switch"],
                    multiple=True,
                )
            ),
            vol.Optional(
                CONF_ADMIN_SECONDS,
                default=defaults.get(CONF_ADMIN_SECONDS, DEFAULT_ADMIN_SECONDS),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=3,
                    max=30,
                    step=1,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(
                CONF_ENABLE_FIZZLE,
                default=defaults.get(CONF_ENABLE_FIZZLE, DEFAULT_ENABLE_FIZZLE),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_UDP_PORT,
                default=defaults.get(CONF_UDP_PORT, DEFAULT_UDP_PORT),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1024,
                    max=65535,
                    step=1,
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )

class MagiQuestWandConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            user_input[CONF_UDP_PORT] = int(user_input[CONF_UDP_PORT])
            user_input[CONF_ADMIN_SECONDS] = int(user_input[CONF_ADMIN_SECONDS])
            return self.async_create_entry(
                title="MagiQuest Magic Wand", data=user_input
            )

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema({}),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MagiQuestWandOptionsFlow()

class MagiQuestWandOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            user_input[CONF_UDP_PORT] = int(user_input[CONF_UDP_PORT])
            user_input[CONF_ADMIN_SECONDS] = int(user_input[CONF_ADMIN_SECONDS])
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(current),
        )
