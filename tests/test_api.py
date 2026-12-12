"""Tests for the Hager Modbus client."""

from unittest.mock import AsyncMock, MagicMock

from pymodbus.exceptions import ModbusIOException
from pymodbus.pdu import ExceptionResponse
import pytest

from custom_components.hager_energy_meter.api import (
    DataType,
    HagerError,
    HagerMeter,
    HagerUnsupportedError,
    Register,
    decode_text,
    decode_value,
    decode_version,
)


def _text(value: str, length: int = 16) -> list[int]:
    raw = value.encode().ljust(length * 2, b"\x00")
    return [int.from_bytes(raw[i : i + 2], "big") for i in range(0, len(raw), 2)]


def _info_block() -> list[int]:
    words = [0] * 120
    words[0x00:0x10] = _text("Hager")
    words[0x10:0x20] = _text("ECR380D")
    words[0x20:0x22] = [0x0000, 0x0102]
    words[0x22:0x32] = _text("http://www.hager.com")
    words[0x32:0x42] = _text("3P Meter 80A 4M")
    words[0x42:0x52] = _text("MODBUS Screw MID")
    words[0x52:0x62] = _text("APL")
    words[0x62:0x64] = [0x0000, 0x0100]
    words[0x64:0x74] = _text("3472310279")
    return words


def _response(registers: list[int]) -> MagicMock:
    response = MagicMock(registers=registers)
    response.isError.return_value = False
    return response


def _exception(code: int) -> ExceptionResponse:
    return ExceptionResponse(3, code)


@pytest.fixture
def blocks() -> dict[int, list[int]]:
    """Return register blocks of an ECR380D.

    Everything but the per-phase energies is a capture from a real meter.
    """
    return {
        0x1000: _info_block(),
        0xB000: [
            *(23958, 24257, 24423, 41626, 42012, 42148, 4998, 65535, 65535),
            *(0, 3778, 0, 10094, 0, 2878, 0, 6897),
            *(0, 365, 65535, 65418, 0, 380, 951, 951),
            *(0, 63, 0, 236, 0, 62),
            *(65535, 65479, 65535, 65500, 65535, 65511),
            *(0, 85, 0, 239, 0, 67),
            *(749, 989, 930, 749, 989, 930),
        ],
        0xB060: [1, 9269, 0, 24, 0, 0, 0, 36744],
        0xB06C: [1141, 28790, 0, 0],
        0xB0B1: [1],
        0xB0C0: [1, 9269, *([0] * 30)],
        0xB180: [0, 20000, 0, 40000, 0, 14805, *([0] * 6)],
    }


@pytest.fixture
async def client(blocks: dict[int, list[int]]) -> tuple[HagerMeter, MagicMock]:
    """Return a client backed by a fake Modbus connection."""
    api = HagerMeter("10.0.1.42", device_id=111)
    modbus = MagicMock(connected=True)

    async def read_holding_registers(address, *, count, device_id):
        assert device_id == 111
        block = blocks[address]
        if isinstance(block, ExceptionResponse):
            return block
        return _response(block[:count])

    modbus.read_holding_registers = AsyncMock(side_effect=read_holding_registers)
    api._client = modbus
    return api, modbus


def test_decode_text() -> None:
    """Test text decoding stops at the first null."""
    assert decode_text(_text("ECR380D")) == "ECR380D"
    assert decode_text([0x4920, 0]) == "I"


def test_decode_version() -> None:
    """Test both version codings."""
    assert decode_version([0x0000, 0x0102]) == "1.2"
    assert decode_version([0x0203, 0x0000]) == "2.3.0"


@pytest.mark.parametrize(
    ("words", "data_type", "scale", "expected"),
    [
        ([0xFFFF], DataType.U16, 0.01, None),
        ([0x7FFF], DataType.S16, 0.001, None),
        ([0xFC18], DataType.S16, 0.001, -1.0),
        ([0xFFFF, 0xFFFF], DataType.U32, 1, None),
        ([0x7FFF, 0xFFFF], DataType.S32, 10, None),
        ([0xFFFF, 0xFF8A], DataType.S32, 10, -1180),
        ([0x0001, 0x2435], DataType.U32, 1, 74805),
    ],
)
def test_decode_value(
    words: list[int], data_type: DataType, scale: float, expected: float | None
) -> None:
    """Test unavailable codes, signs and word order."""
    assert decode_value(words, Register("x", 0, data_type, scale)) == expected


async def test_get_device_info(client: tuple[HagerMeter, MagicMock]) -> None:
    """Test reading the identification block."""
    api, _ = client
    info = await api.async_get_device_info()
    assert info.vendor == "Hager"
    assert info.product_code == "ECR380D"
    assert info.product_name == "3P Meter 80A 4M"
    assert info.model_name == "MODBUS Screw MID"
    assert info.serial_number == "3472310279"
    assert info.sw_version == "1.2"
    assert info.hw_version == "1.0"


async def test_get_data(client: tuple[HagerMeter, MagicMock]) -> None:
    """Test decoding a full poll."""
    api, modbus = client
    values = (await api.async_get_data()).values

    assert values["voltage_l1"] == 239.58
    assert values["voltage_l1_l2"] == 416.26
    assert values["frequency"] == 49.98
    assert values["current_l2"] == 10.094
    assert values["current_n"] == 6.897
    assert values["power"] == 3650
    assert values["reactive_power"] == -1180
    assert values["apparent_power"] == 3800
    assert values["power_factor"] == 0.951
    assert values["power_l2"] == 2360
    assert values["reactive_power_l1"] == -570
    assert values["apparent_power_l3"] == 670
    assert values["power_factor_l1"] == 0.749
    assert values["energy_import"] == 74805.366
    assert values["energy_export"] == 0
    assert values["reactive_energy_export"] == 36744
    assert values["active_tariff"] == 1
    assert values["energy_import_t1"] == 74805
    assert values["energy_export_t8"] == 0
    assert values["energy_import_l3"] == 14805
    assert [call.args[0] for call in modbus.read_holding_registers.await_args_list] == [
        0xB000,
        0xB060,
        0xB06C,
        0xB0B1,
        0xB0C0,
        0xB180,
    ]


async def test_old_firmware_falls_back_to_kwh(
    client: tuple[HagerMeter, MagicMock], blocks: dict[int, list[int]]
) -> None:
    """Test that a rejected optional block is skipped from then on."""
    api, modbus = client
    blocks[0xB06C] = _exception(2)

    assert (await api.async_get_data()).values["energy_import"] == 74805
    modbus.read_holding_registers.reset_mock()
    assert (await api.async_get_data()).values["energy_import"] == 74805
    addresses = [call.args[0] for call in modbus.read_holding_registers.await_args_list]
    assert 0xB06C not in addresses


async def test_required_block_unsupported(
    client: tuple[HagerMeter, MagicMock], blocks: dict[int, list[int]]
) -> None:
    """Test that a rejected required block fails the poll."""
    api, _ = client
    blocks[0xB000] = _exception(2)
    with pytest.raises(HagerUnsupportedError):
        await api.async_get_data()


async def test_errors(
    client: tuple[HagerMeter, MagicMock], blocks: dict[int, list[int]]
) -> None:
    """Test exception responses, transport errors and short answers."""
    api, modbus = client
    blocks[0xB000] = _exception(4)
    with pytest.raises(HagerError):
        await api.async_get_data()

    blocks[0xB000] = [0] * 10
    with pytest.raises(HagerError, match="returned 10 of 49"):
        await api.async_get_data()

    modbus.read_holding_registers.side_effect = ModbusIOException("timeout")
    with pytest.raises(HagerError):
        await api.async_get_device_info()


async def test_connect_failure() -> None:
    """Test that a refused connection raises HagerError."""
    api = HagerMeter("10.0.1.42")
    api._client = MagicMock(connected=False, connect=AsyncMock(return_value=False))
    with pytest.raises(HagerError, match="Unable to connect"):
        await api.async_get_data()
    await api.close()
    api._client.close.assert_called_once()
