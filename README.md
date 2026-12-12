# Hager Modbus Energy Meter for Home Assistant

Home Assistant integration for **Hager Modbus energy meters** (ECR/ECA series) connected to Home Assistant through a Modbus TCP to RTU gateway. It reads the meter's voltages, currents, power, power factor and energy counters and exposes them as native Home Assistant sensors, ready for the Energy dashboard.

The integration was developed and tested with a **Hager ECR380D** (three-phase, 80 A direct, firmware 1.2) behind a Waveshare RS485 to POE ETH (B) gateway in "Modbus TCP to RTU" mode, polled by Home Assistant next to another Modbus master on the same bus. Other Hager meters that share the same register layout ("Modbus Tables Summary": ECR380D/381D/382D, ECA380D/381D/382D, ECR310D/311D/312D, ECR300C/301C/302C and the single-phase models) should work the same way.

## Support

If this integration helps you monitor your Hager meter from Home Assistant, you can support further development and maintenance:

[![Buy Me A Coffee](https://buymeacoffee.com/assets/img/custom_images/orange_img.png)](https://buymeacoffee.com/kpucynski)

Every coffee helps cover the time spent reading register tables, checking values against the meter display, and keeping the integration up to date. Thank you!

## Features

- One device per meter, identified by its serial number, with model, firmware and hardware version read from the meter.
- Sensors enabled by default:
  - voltage L1, L2, L3 and frequency
  - current L1, L2, L3 and neutral
  - active power total and per phase (W, negative when exporting)
  - total power factor
  - imported and exported active energy (kWh, `total_increasing`, Wh resolution on firmware 1.2 and newer)
  - active tariff
- Sensors disabled by default: phase-to-phase voltages, reactive and apparent power (total and per phase), power factor per phase, imported and exported reactive energy, imported and exported energy per phase and per tariff (T1–T8).
- Values the meter model does not measure (the meter reports them with its "unavailable" code, for example L2/L3 on a single-phase meter) get no entity.
- Diagnostics download.

The meter is polled every 10 seconds with six read requests (holding registers, function code 03); a poll takes about 0.4 s at 19200 baud.

## Requirements

- Home Assistant 2026.11.0 or newer.
- A Hager Modbus energy meter wired to a Modbus TCP to RTU gateway reachable from Home Assistant (port 502 by default).
- The meter's Modbus address and the gateway's serial settings must match the meter (set on the meter display under Configuration).

## Installation

### HACS

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kpucynski&repository=ha-hager-energy-meter&category=integration)

1. In HACS, open the menu in the top right and select **Custom repositories**.
2. Add `https://github.com/kpucynski/ha-hager-energy-meter` with type **Integration**.
3. Search for **Hager Modbus Energy Meter**, download it, and restart Home Assistant.

### Manual

Copy `custom_components/hager_energy_meter` into the `custom_components` folder of your Home Assistant configuration directory and restart Home Assistant.

## Configuration

[![Open your Home Assistant instance and start setting up the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=hager_energy_meter)

Go to **Settings → Devices & services → Add integration**, search for **Hager Modbus Energy Meter**, and enter:

| Field | Default | Description |
| --- | --- | --- |
| Host | | IP address or hostname of the Modbus TCP gateway |
| Port | 502 | Modbus TCP port of the gateway |
| Modbus device ID | 1 | Modbus address of the meter (1–247) |

Setup reads the meter's identification block and refuses devices that do not report "Hager" as vendor. Adding the same meter again (same serial number) updates its host, port and address instead of creating a duplicate.

To use the meter in the Energy dashboard, add **Energy import** as grid consumption and, with solar or a battery, **Energy export** as return to grid.

## Known limitations

- Read only: the integration never writes to the meter (no tariff selection, no partial counter reset, no address or baud rate changes).
- Running next to another Modbus master (a PLC, a home automation controller) on the same RS485 bus works only if the gateway keeps the TCP clients' answers apart. Some gateways pass every serial answer to every connected client, which mixes up the two masters' readings.
- Energy registers in kWh saturate at 9 999 999 kWh; the Wh registers (firmware 1.2+) restart at 4 294 967 kWh. Home Assistant's `total_increasing` handles the restart as a meter reset.
- On ECR380D/381D the three phases add up by magnitude: import and export can both rise at the same time when phases flow in opposite directions. ECR382D adds them vectorially.
- MID certification covers the total active energy only; the other values are for monitoring.

## Protocol

Based on the Hager [Modbus Tables Summary](https://assets.hager.com/step-content/P/HA_46515737/Document/std.lang.all/Modbus_table_Summary_V1_14.pdf) rev. 1.14. Register addresses are the 0-based numbers printed in the table (45056 = 0xB000), all holding registers. 32-bit values are sent high word first (not stated in the table; confirmed on an ECR380D, where the kWh and Wh energy registers agree only in that order). The software version register reads `0x00000102` on firmware 1.2 instead of the documented `0x01020000` coding; both are decoded.

## Removal

Remove the integration under **Settings → Devices & services**, then remove the repository in HACS.
