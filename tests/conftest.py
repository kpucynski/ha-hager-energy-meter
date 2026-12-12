"""Fixtures for the Hager energy meter tests."""

from collections.abc import Generator
from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_HOST, CONF_PORT
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.hager_energy_meter.api import HagerData, HagerDeviceInfo
from custom_components.hager_energy_meter.const import CONF_DEVICE_ID, DOMAIN

SERIAL = "3472310279"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable loading custom integrations in all tests."""


def make_info() -> HagerDeviceInfo:
    """Return the identification of an ECR380D."""
    return HagerDeviceInfo(
        vendor="Hager",
        product_code="ECR380D",
        product_name="3P Meter 80A 4M",
        model_name="MODBUS Screw MID",
        serial_number=SERIAL,
        sw_version="1.2",
        hw_version="1.0",
    )


def make_data() -> HagerData:
    """Return values of a three-phase meter without phase-to-phase voltages."""
    return HagerData(
        values={
            "voltage_l1": 239.58,
            "voltage_l2": 242.57,
            "voltage_l3": 244.23,
            "voltage_l1_l2": None,
            "voltage_l2_l3": None,
            "voltage_l3_l1": None,
            "frequency": 49.98,
            "current_l1": 3.778,
            "current_l2": 10.094,
            "current_l3": 2.878,
            "current_n": 6.897,
            "power": 3650,
            "reactive_power": -1180,
            "apparent_power": 3800,
            "power_factor": 0.951,
            "power_l1": 630,
            "power_l2": 2360,
            "power_l3": 620,
            "reactive_power_l1": -570,
            "reactive_power_l2": -360,
            "reactive_power_l3": -250,
            "apparent_power_l1": 850,
            "apparent_power_l2": 2390,
            "apparent_power_l3": 670,
            "power_factor_l1": 0.749,
            "power_factor_l2": 0.989,
            "power_factor_l3": 0.93,
            "energy_import": 74805.366,
            "energy_export": 0.0,
            "reactive_energy_import": 24,
            "reactive_energy_export": 36744,
            "active_tariff": 1,
            "energy_import_t1": 74805,
            "energy_import_t2": 0,
            "energy_export_t1": 0,
            "energy_import_l1": 20000,
            "energy_import_l2": 40000,
            "energy_import_l3": 14805,
        }
    )


@pytest.fixture
def mock_meter() -> Generator[AsyncMock]:
    """Mock the meter client used by the coordinator and config flow."""
    with (
        patch(
            "custom_components.hager_energy_meter.coordinator.HagerMeter",
            autospec=True,
        ) as client_class,
        patch(
            "custom_components.hager_energy_meter.config_flow.HagerMeter",
            new=client_class,
        ),
    ):
        client = client_class.return_value
        client.async_get_device_info.return_value = make_info()
        client.async_get_data.return_value = make_data()
        yield client


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a config entry for the meter."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Hager ECR380D",
        unique_id=SERIAL,
        data={CONF_HOST: "10.0.1.42", CONF_PORT: 502, CONF_DEVICE_ID: 111},
    )
