"""Sensors for a Hager energy meter."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfReactiveEnergy,
    UnitOfReactivePower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import TARIFF_COUNT
from .const import DOMAIN, MANUFACTURER
from .coordinator import HagerConfigEntry, HagerCoordinator

PARALLEL_UPDATES = 0

PHASES = ("l1", "l2", "l3")

_MEASUREMENTS: dict[str, tuple[SensorDeviceClass, str, int]] = {
    "voltage": (SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT, 1),
    "current": (SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE, 2),
    "power": (SensorDeviceClass.POWER, UnitOfPower.WATT, 0),
    "reactive_power": (
        SensorDeviceClass.REACTIVE_POWER,
        UnitOfReactivePower.VOLT_AMPERE_REACTIVE,
        0,
    ),
    "apparent_power": (
        SensorDeviceClass.APPARENT_POWER,
        UnitOfApparentPower.VOLT_AMPERE,
        0,
    ),
    "frequency": (SensorDeviceClass.FREQUENCY, UnitOfFrequency.HERTZ, 2),
}


def _measurement(key: str, kind: str, enabled: bool) -> SensorEntityDescription:
    device_class, unit, precision = _MEASUREMENTS[kind]
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=device_class,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=unit,
        suggested_display_precision=precision,
        entity_registry_enabled_default=enabled,
    )


def _power_factor(key: str, enabled: bool) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_registry_enabled_default=enabled,
    )


def _energy(key: str, enabled: bool, reactive: bool = False) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=(
            SensorDeviceClass.REACTIVE_ENERGY if reactive else SensorDeviceClass.ENERGY
        ),
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=(
            UnitOfReactiveEnergy.KILO_VOLT_AMPERE_REACTIVE_HOUR
            if reactive
            else UnitOfEnergy.KILO_WATT_HOUR
        ),
        suggested_display_precision=None if reactive else 2,
        entity_registry_enabled_default=enabled,
    )


SENSORS: tuple[SensorEntityDescription, ...] = (
    *(_measurement(f"voltage_{phase}", "voltage", True) for phase in PHASES),
    *(
        _measurement(f"voltage_{pair}", "voltage", False)
        for pair in ("l1_l2", "l2_l3", "l3_l1")
    ),
    _measurement("frequency", "frequency", True),
    *(_measurement(f"current_{phase}", "current", True) for phase in PHASES),
    _measurement("current_n", "current", True),
    _measurement("power", "power", True),
    *(_measurement(f"power_{phase}", "power", True) for phase in PHASES),
    _measurement("reactive_power", "reactive_power", False),
    *(
        _measurement(f"reactive_power_{phase}", "reactive_power", False)
        for phase in PHASES
    ),
    _measurement("apparent_power", "apparent_power", False),
    *(
        _measurement(f"apparent_power_{phase}", "apparent_power", False)
        for phase in PHASES
    ),
    _power_factor("power_factor", True),
    *(_power_factor(f"power_factor_{phase}", False) for phase in PHASES),
    _energy("energy_import", True),
    _energy("energy_export", True),
    _energy("reactive_energy_import", False, reactive=True),
    _energy("reactive_energy_export", False, reactive=True),
    *(
        _energy(f"energy_{direction}_{phase}", False)
        for direction in ("import", "export")
        for phase in PHASES
    ),
    *(
        _energy(f"energy_{direction}_t{n}", False)
        for direction in ("import", "export")
        for n in range(1, TARIFF_COUNT + 1)
    ),
    SensorEntityDescription(key="active_tariff", translation_key="active_tariff"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors for the values the meter model measures."""
    coordinator = config_entry.runtime_data
    values = coordinator.data.values
    async_add_entities(
        HagerSensor(coordinator, description)
        for description in SENSORS
        if values.get(description.key) is not None
    )


class HagerSensor(CoordinatorEntity[HagerCoordinator], SensorEntity):
    """A measurement of a Hager energy meter."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: HagerCoordinator, description: SensorEntityDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        info = coordinator.device_info
        self._attr_unique_id = f"{info.serial_number}.{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, info.serial_number)},
            name=f"{MANUFACTURER} {info.product_code}",
            manufacturer=MANUFACTURER,
            model=info.product_name or None,
            model_id=info.product_code,
            serial_number=info.serial_number,
            sw_version=info.sw_version,
            hw_version=info.hw_version,
        )

    @property
    def native_value(self) -> float | None:
        """Return the sensor value."""
        return self.coordinator.data.values.get(self.entity_description.key)
