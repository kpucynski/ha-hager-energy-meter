"""Tests for the Hager energy meter sensors."""

from unittest.mock import AsyncMock

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.sensor import ATTR_STATE_CLASS, SensorStateClass
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.hager_energy_meter.api import HagerError
from custom_components.hager_energy_meter.const import DEFAULT_INTERVAL, DOMAIN

from .conftest import SERIAL


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant, mock_meter: AsyncMock, mock_config_entry: MockConfigEntry
) -> None:
    """Set up the integration with the mocked meter."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("setup_integration")
@pytest.mark.parametrize(
    ("entity_id", "state", "unit"),
    [
        ("sensor.hager_ecr380d_voltage_l1", "239.58", "V"),
        ("sensor.hager_ecr380d_frequency", "49.98", "Hz"),
        ("sensor.hager_ecr380d_current_l2", "10.094", "A"),
        ("sensor.hager_ecr380d_current_neutral", "6.897", "A"),
        ("sensor.hager_ecr380d_power", "3650", "W"),
        ("sensor.hager_ecr380d_power_l3", "620", "W"),
        ("sensor.hager_ecr380d_power_factor", "0.951", None),
        ("sensor.hager_ecr380d_energy_import", "74805.366", "kWh"),
        ("sensor.hager_ecr380d_energy_export", "0.0", "kWh"),
        ("sensor.hager_ecr380d_active_tariff", "1", None),
    ],
)
async def test_states(
    hass: HomeAssistant, entity_id: str, state: str, unit: str | None
) -> None:
    """Test states and units of sensors enabled by default."""
    assert (entity := hass.states.get(entity_id))
    assert entity.state == state
    assert entity.attributes.get(ATTR_UNIT_OF_MEASUREMENT) == unit


@pytest.mark.usefixtures("setup_integration")
async def test_energy_is_total_increasing(hass: HomeAssistant) -> None:
    """Test that energy sensors can be used in the energy dashboard."""
    entity = hass.states.get("sensor.hager_ecr380d_energy_import")
    assert entity.attributes[ATTR_STATE_CLASS] is SensorStateClass.TOTAL_INCREASING


@pytest.mark.usefixtures("setup_integration")
async def test_device(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the device created for the meter."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, SERIAL), mock_config_entry.entry_id
    )
    assert device.name == "Hager ECR380D"
    assert device.manufacturer == "Hager"
    assert device.model == "3P Meter 80A 4M"
    assert device.model_id == "ECR380D"
    assert device.serial_number == SERIAL
    assert device.sw_version == "1.2"


@pytest.mark.usefixtures("setup_integration")
async def test_unmeasured_values_have_no_entity(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that values the meter reports as unavailable get no entity."""
    assert (
        entity_registry.async_get_entity_id("sensor", DOMAIN, f"{SERIAL}.voltage_l1_l2")
        is None
    )
    assert (
        entity_registry.async_get_entity_id(
            "sensor", DOMAIN, f"{SERIAL}.energy_export_t8"
        )
        is None
    )


@pytest.mark.usefixtures("setup_integration")
async def test_disabled_by_default(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test that secondary sensors are registered but disabled."""
    for entity_id in (
        "sensor.hager_ecr380d_reactive_power",
        "sensor.hager_ecr380d_power_factor_l1",
        "sensor.hager_ecr380d_reactive_energy_import",
        "sensor.hager_ecr380d_energy_import_l1",
        "sensor.hager_ecr380d_energy_import_tariff_1",
    ):
        assert (entry := entity_registry.async_get(entity_id))
        assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
        assert hass.states.get(entity_id) is None


async def test_disabled_sensor_values(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_meter: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test values of sensors that are disabled by default once enabled."""
    expected = {
        "sensor.hager_ecr380d_reactive_power": ("-1180", "var"),
        "sensor.hager_ecr380d_apparent_power_l2": ("2390", "VA"),
        "sensor.hager_ecr380d_reactive_energy_export": ("36744", "kvarh"),
        "sensor.hager_ecr380d_energy_import_l2": ("40000", "kWh"),
        "sensor.hager_ecr380d_energy_import_tariff_1": ("74805", "kWh"),
    }
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    for entity_id in expected:
        entity_registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for entity_id, (state, unit) in expected.items():
        entity = hass.states.get(entity_id)
        assert entity.state == state
        assert entity.attributes[ATTR_UNIT_OF_MEASUREMENT] == unit


@pytest.mark.usefixtures("setup_integration")
async def test_unavailable_on_error(
    hass: HomeAssistant, mock_meter: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    """Test that sensors become unavailable when the meter stops answering."""
    mock_meter.async_get_data.side_effect = HagerError("timeout")
    freezer.tick(DEFAULT_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.hager_ecr380d_power").state == STATE_UNAVAILABLE


@pytest.mark.parametrize("method", ["async_get_device_info", "async_get_data"])
async def test_setup_retry(
    hass: HomeAssistant,
    mock_meter: AsyncMock,
    mock_config_entry: MockConfigEntry,
    method: str,
) -> None:
    """Test that setup is retried while the meter cannot be read."""
    getattr(mock_meter, method).side_effect = HagerError("timeout")
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.usefixtures("setup_integration")
async def test_unload(
    hass: HomeAssistant, mock_meter: AsyncMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test unloading closes the connection."""
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    mock_meter.close.assert_awaited()
