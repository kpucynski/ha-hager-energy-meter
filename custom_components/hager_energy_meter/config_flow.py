"""Config flow for the Hager energy meter integration."""

import logging
from typing import Any, override

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)
import probatio

from .api import HagerDeviceInfo, HagerError, HagerMeter
from .const import (
    CONF_DEVICE_ID,
    DEFAULT_DEVICE_ID,
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    DOMAIN,
    MANUFACTURER,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Optional(CONF_PORT, default=DEFAULT_PORT): probatio.Port(),
        probatio.Optional(CONF_DEVICE_ID, default=DEFAULT_DEVICE_ID): probatio.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=1, max=247, step=1, mode=NumberSelectorMode.BOX
                )
            ),
            probatio.Coerce(int),
        ),
    }
)


class HagerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a Hager energy meter."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api = HagerMeter(
                user_input[CONF_HOST],
                user_input[CONF_PORT],
                user_input[CONF_DEVICE_ID],
                DEFAULT_TIMEOUT,
            )
            info: HagerDeviceInfo | None = None
            try:
                info = await api.async_get_device_info()
            except HagerError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            finally:
                await api.close()

            if info is not None:
                if info.vendor != MANUFACTURER or not info.serial_number:
                    errors["base"] = "not_hager"
                else:
                    await self.async_set_unique_id(info.serial_number)
                    self._abort_if_unique_id_configured(updates=user_input)
                    return self.async_create_entry(
                        title=f"{MANUFACTURER} {info.product_code}", data=user_input
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, user_input
            ),
            errors=errors,
        )
