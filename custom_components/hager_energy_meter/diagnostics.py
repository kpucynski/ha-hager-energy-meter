"""Diagnostics support for the Hager energy meter integration."""

import dataclasses
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import HagerConfigEntry

TO_REDACT = {"serial_number"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, config_entry: HagerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = config_entry.runtime_data
    return {
        "device_info": async_redact_data(
            dataclasses.asdict(coordinator.device_info), TO_REDACT
        ),
        "values": coordinator.data.values,
    }
