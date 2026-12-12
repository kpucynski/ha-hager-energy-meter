"""Tests for the Hager energy meter config flow."""

import dataclasses
from unittest.mock import AsyncMock

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.hager_energy_meter.api import HagerError
from custom_components.hager_energy_meter.const import CONF_DEVICE_ID, DOMAIN

from .conftest import SERIAL, make_info

USER_INPUT = {CONF_HOST: "10.0.1.42", CONF_PORT: 502, CONF_DEVICE_ID: 111}


async def test_user_flow(hass: HomeAssistant, mock_meter: AsyncMock) -> None:
    """Test a successful user flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hager ECR380D"
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == SERIAL
    mock_meter.close.assert_awaited()


async def test_user_flow_device_id_from_number_box(
    hass: HomeAssistant, mock_meter: AsyncMock
) -> None:
    """Test that the number box value is stored as an integer device ID."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    data_schema = result["data_schema"].schema
    device_id_selector = data_schema[CONF_DEVICE_ID].validators[0]
    assert device_id_selector.config["mode"] == "box"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_DEVICE_ID: 5.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_DEVICE_ID] == 5
    assert isinstance(result["data"][CONF_DEVICE_ID], int)


@pytest.mark.parametrize(
    ("side_effect", "return_value", "error"),
    [
        (HagerError("timeout"), None, "cannot_connect"),
        (RuntimeError("boom"), None, "unknown"),
        (None, dataclasses.replace(make_info(), vendor="Other"), "not_hager"),
        (None, dataclasses.replace(make_info(), serial_number=""), "not_hager"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    mock_meter: AsyncMock,
    side_effect: Exception | None,
    return_value: object,
    error: str,
) -> None:
    """Test errors shown by the user flow, and recovery afterwards."""
    mock_meter.async_get_device_info.side_effect = side_effect
    mock_meter.async_get_device_info.return_value = return_value
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_meter.async_get_device_info.side_effect = None
    mock_meter.async_get_device_info.return_value = make_info()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_already_configured(
    hass: HomeAssistant, mock_meter: AsyncMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the same meter cannot be added twice, and its address is updated."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_HOST: "10.0.1.41"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_config_entry.data[CONF_HOST] == "10.0.1.41"
