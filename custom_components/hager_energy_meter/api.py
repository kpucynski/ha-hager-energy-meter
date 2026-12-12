"""Async Modbus TCP client for Hager energy meters.

Register map: Hager "Modbus Tables Summary" rev. 1.14. Addresses are the 0-based
PDU addresses printed in the table (45056 = 0xB000), all holding registers.
"""

import asyncio
from dataclasses import dataclass, field
from enum import StrEnum
import logging

from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

_LOGGER = logging.getLogger(__name__)

ILLEGAL_DATA_ADDRESS = 2

INFO_ADDRESS = 0x1000
INFO_COUNT = 120
INFO_VENDOR = 0x00
INFO_PRODUCT_CODE = 0x10
INFO_SW_VERSION = 0x20
INFO_PRODUCT_NAME = 0x32
INFO_MODEL_NAME = 0x42
INFO_HW_VERSION = 0x62
INFO_SERIAL = 0x64
TEXT_LENGTH = 16

# Unavailable codes: the meter returns these for values its model does not measure.
UNAVAILABLE_U16 = 0xFFFF
UNAVAILABLE_S16 = 0x7FFF
UNAVAILABLE_U32 = 0xFFFFFFFF
UNAVAILABLE_S32 = 0x7FFFFFFF

TARIFF_COUNT = 8


class DataType(StrEnum):
    """Register data types used by the meter."""

    U16 = "u16"
    S16 = "s16"
    U32 = "u32"
    S32 = "s32"


@dataclass(frozen=True)
class Register:
    """A value at an offset inside a register block."""

    key: str
    offset: int
    data_type: DataType
    scale: float = 1


@dataclass(frozen=True)
class Block:
    """Registers read with one request."""

    address: int
    count: int
    registers: tuple[Register, ...]
    optional: bool = False


def _phases(
    key: str, offset: int, data_type: DataType, scale: float, step: int
) -> tuple[Register, ...]:
    return tuple(
        Register(f"{key}_l{n + 1}", offset + n * step, data_type, scale)
        for n in range(3)
    )


INSTANTANEOUS = Block(
    0xB000,
    49,
    (
        *_phases("voltage", 0, DataType.U16, 0.01, 1),
        Register("voltage_l1_l2", 3, DataType.U16, 0.01),
        Register("voltage_l2_l3", 4, DataType.U16, 0.01),
        Register("voltage_l3_l1", 5, DataType.U16, 0.01),
        Register("frequency", 6, DataType.U16, 0.01),
        *_phases("current", 9, DataType.U32, 0.001, 2),
        Register("current_n", 15, DataType.U32, 0.001),
        Register("power", 17, DataType.S32, 10),
        Register("reactive_power", 19, DataType.S32, 10),
        Register("apparent_power", 21, DataType.U32, 10),
        Register("power_factor", 23, DataType.S16, 0.001),
        *_phases("power", 25, DataType.S32, 10, 2),
        *_phases("reactive_power", 31, DataType.S32, 10, 2),
        *_phases("apparent_power", 37, DataType.U32, 10, 2),
        *_phases("power_factor", 43, DataType.S16, 0.001, 1),
    ),
)

ENERGY = Block(
    0xB060,
    8,
    (
        Register("energy_import", 0, DataType.U32),
        Register("reactive_energy_import", 2, DataType.U32),
        Register("energy_export", 4, DataType.U32),
        Register("reactive_energy_export", 6, DataType.U32),
    ),
)

# Firmware 1.2 and newer; older firmware answers with an illegal data address.
# Optional blocks the meter rejects that way are skipped from then on.
ENERGY_WH = Block(
    0xB06C,
    4,
    (
        Register("energy_import", 0, DataType.U32, 0.001),
        Register("energy_export", 2, DataType.U32, 0.001),
    ),
    optional=True,
)

TARIFF = Block(0xB0B1, 1, (Register("active_tariff", 0, DataType.U16),), optional=True)

TARIFF_ENERGY = Block(
    0xB0C0,
    32,
    tuple(
        Register(f"energy_{direction}_t{n + 1}", base + n * 2, DataType.U32)
        for direction, base in (("import", 0), ("export", 16))
        for n in range(TARIFF_COUNT)
    ),
    optional=True,
)

PHASE_ENERGY = Block(
    0xB180,
    12,
    (
        *_phases("energy_import", 0, DataType.U32, 1, 2),
        *_phases("energy_export", 6, DataType.U32, 1, 2),
    ),
    optional=True,
)

BLOCKS: tuple[Block, ...] = (
    INSTANTANEOUS,
    ENERGY,
    ENERGY_WH,
    TARIFF,
    TARIFF_ENERGY,
    PHASE_ENERGY,
)


class HagerError(Exception):
    """Raised when the meter cannot be reached or rejects a request."""


class HagerUnsupportedError(HagerError):
    """Raised when the meter does not have the requested registers."""


@dataclass
class HagerDeviceInfo:
    """Identification of a meter."""

    vendor: str
    product_code: str
    product_name: str
    model_name: str
    serial_number: str
    sw_version: str
    hw_version: str


@dataclass
class HagerData:
    """Values read from a meter; None marks a value the model does not measure."""

    values: dict[str, float | None] = field(default_factory=dict)


def decode_text(words: list[int]) -> str:
    """Decode a text field, first character in the high byte."""
    raw = b"".join(word.to_bytes(2, "big") for word in words)
    return raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()


def decode_version(words: list[int]) -> str:
    """Decode a two-register version field."""
    value = words[0] << 16 | words[1]
    if value >> 16 == 0:
        # The table documents 0xAABBCC00, but an ECR380D on firmware 1.2 reports 0x00000102.
        return f"{value >> 8 & 0xFF}.{value & 0xFF}"
    return f"{value >> 24}.{value >> 16 & 0xFF}.{value >> 8 & 0xFF}"


def decode_value(words: list[int], register: Register) -> float | None:
    """Decode a register, returning None for the unavailable codes."""
    match register.data_type:
        case DataType.U16:
            raw = words[register.offset]
            if raw == UNAVAILABLE_U16:
                return None
        case DataType.S16:
            raw = words[register.offset]
            if raw == UNAVAILABLE_S16:
                return None
            if raw >= 0x8000:
                raw -= 0x10000
        case DataType.U32 | DataType.S32:
            # High word first: on an ECR380D the kWh and Wh energy registers agree only so.
            raw = words[register.offset] << 16 | words[register.offset + 1]
            if register.data_type is DataType.U32:
                if raw == UNAVAILABLE_U32:
                    return None
            else:
                if raw == UNAVAILABLE_S32:
                    return None
                if raw >= 0x80000000:
                    raw -= 0x100000000
    value = raw * register.scale
    return round(value, 3) if isinstance(register.scale, float) else value


class HagerMeter:
    """Client for a Hager energy meter behind a Modbus TCP gateway."""

    def __init__(
        self, host: str, port: int = 502, device_id: int = 1, timeout: float = 3
    ) -> None:
        """Initialize the client."""
        self.host = host
        self._device_id = device_id
        self._client = AsyncModbusTcpClient(host, port=port, timeout=timeout, retries=1)
        self._lock = asyncio.Lock()
        self._unsupported: set[int] = set()

    async def close(self) -> None:
        """Close the connection."""
        self._client.close()

    async def _ensure_connected(self) -> None:
        if not self._client.connected and not await self._client.connect():
            raise HagerError(f"Unable to connect to {self.host}")

    async def _read(self, address: int, count: int) -> list[int]:
        try:
            response = await self._client.read_holding_registers(
                address, count=count, device_id=self._device_id
            )
        except ModbusException as err:
            raise HagerError(f"Reading registers at {address} failed") from err
        if response.isError():
            if getattr(response, "exception_code", None) == ILLEGAL_DATA_ADDRESS:
                raise HagerUnsupportedError(f"Registers at {address} not supported")
            raise HagerError(f"Reading registers at {address} failed: {response}")
        if len(response.registers) != count:
            raise HagerError(
                f"Reading registers at {address} returned {len(response.registers)}"
                f" of {count} registers"
            )
        return response.registers

    async def async_get_device_info(self) -> HagerDeviceInfo:
        """Read the identification block."""
        async with self._lock:
            await self._ensure_connected()
            words = await self._read(INFO_ADDRESS, INFO_COUNT)

        def text(offset: int) -> str:
            return decode_text(words[offset : offset + TEXT_LENGTH])

        return HagerDeviceInfo(
            vendor=text(INFO_VENDOR),
            product_code=text(INFO_PRODUCT_CODE),
            product_name=text(INFO_PRODUCT_NAME),
            model_name=text(INFO_MODEL_NAME),
            serial_number=text(INFO_SERIAL),
            sw_version=decode_version(words[INFO_SW_VERSION : INFO_SW_VERSION + 2]),
            hw_version=decode_version(words[INFO_HW_VERSION : INFO_HW_VERSION + 2]),
        )

    async def async_get_data(self) -> HagerData:
        """Read every measurement block."""
        values: dict[str, float | None] = {}
        async with self._lock:
            await self._ensure_connected()
            for block in BLOCKS:
                if block.address in self._unsupported:
                    continue
                try:
                    words = await self._read(block.address, block.count)
                except HagerUnsupportedError:
                    if not block.optional:
                        raise
                    _LOGGER.debug("Meter has no registers at %#x", block.address)
                    self._unsupported.add(block.address)
                    continue
                for register in block.registers:
                    value = decode_value(words, register)
                    if value is not None or register.key not in values:
                        values[register.key] = value
        return HagerData(values=values)
