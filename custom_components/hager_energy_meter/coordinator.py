"""Data update coordinator for the Hager energy meter integration."""

import datetime as dt
import logging
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import HagerData, HagerDeviceInfo, HagerError, HagerMeter
from .const import CONF_DEVICE_ID, DEFAULT_INTERVAL, DEFAULT_TIMEOUT, DOMAIN

_LOGGER = logging.getLogger(__name__)

type HagerConfigEntry = ConfigEntry[HagerCoordinator]


class HagerCoordinator(DataUpdateCoordinator[HagerData]):
    """Poll a Hager energy meter."""

    config_entry: HagerConfigEntry
    device_info: HagerDeviceInfo

    def __init__(self, hass: HomeAssistant, entry: HagerConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.data[CONF_HOST],
            update_interval=dt.timedelta(seconds=DEFAULT_INTERVAL),
        )
        self.host: str = entry.data[CONF_HOST]
        self.api = HagerMeter(
            self.host,
            entry.data[CONF_PORT],
            entry.data[CONF_DEVICE_ID],
            DEFAULT_TIMEOUT,
        )

    def _update_failed(self, err: HagerError) -> UpdateFailed:
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"host": self.host, "error": str(err)},
        )

    @override
    async def _async_setup(self) -> None:
        try:
            self.device_info = await self.api.async_get_device_info()
        except HagerError as err:
            raise self._update_failed(err) from err

    @override
    async def _async_update_data(self) -> HagerData:
        try:
            return await self.api.async_get_data()
        except HagerError as err:
            raise self._update_failed(err) from err

    @override
    async def async_shutdown(self) -> None:
        """Close the Modbus connection."""
        await super().async_shutdown()
        await self.api.close()
