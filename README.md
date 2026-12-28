# RS-WFIREX4 Integration for Home Assistant

RS-WFIREX4 is a custom Home Assistant integration for controlling **RS-WFIREX4 devices**.

This integration now supports configuration via the **Home Assistant UI**, eliminating the need to edit `configuration.yaml`.

## Features

* Control RS-WFIREX4 infrared learning remote devices
* Monitor temperature, humidity, and illuminance sensors
* UI-based configuration for easy setup
* Automatic state updates
* Configurable scan interval
* A button for each learned command
* Infrared emitter entity for the Home Assistant `infrared` platform

## Installation

Requires Home Assistant 2026.11 or later.

### HACS (Recommended)

1. Open HACS in Home Assistant.
2. Go to **Integrations → Explore & Download Repositories**.
3. Search for `RS-WFIREX4` and install it.
4. Restart Home Assistant.

### Manual Installation

1. Download the repository.
2. Copy the contents of the `custom_components/rs_wfirex4` folder into your Home Assistant `custom_components/rs_wfirex4` directory.
3. **Restart Home Assistant** to load the new integration.

> **Note:** Restarting Home Assistant is required after manually adding files to `custom_components`.

## Configuration

### UI Setup

1. Go to **Settings → Devices & Services → Add Integration**.

2. Search for `RS-WFIREX4` and click **Configure**.

3. Fill in the following fields:

   * **Host**: IP address of your RS-WFIREX4 device
   * **MAC Address**: MAC address of the device
   * **Name**: Friendly name for this device
   * **Scan Interval**: Polling interval in seconds (optional)

4. Click **Submit** to complete the setup. The device must answer at the host.

> **Note:** `configuration.yaml` is no longer read. Devices imported from it by earlier versions keep working.

### Options

Once the integration is added, you can adjust the scan interval and the sensor offsets via the **Integration Options** in Home Assistant UI. Saving them reloads the device.

## Learned commands

Learn a command with `remote.learn_command`, then press the button of the remote you learned it from when the notification appears:

```yaml
action: remote.learn_command
target:
  entity_id: remote.living_remote
data:
  device: TV
  command: Power
```

* `alternative: true` learns each command from two presses and makes it a toggle command: its two codes are sent in turn. All toggle commands of one `device` share the turn.
* Each learned command gets a `button` entity, under a device named after `device` and connected via the RS-WFIREX4. Pressing it sends the command, the same as `remote.send_command` with that `device` and `command`, also while the remote entity is off.
* `remote.delete_command` removes the command and its button, and the device once its last command is gone.
* `remote.send_command` also takes codes as commands: the hex digits of a waveform (at least 32, lower case), the form the codes are stored in, or `b64:` and its base64.
* The actions raise an error when a command is not learned, a code is invalid, or the device does not answer, so an automation stops at the failed step. `remote.send_command` checks all commands before it sends the first. `remote.learn_command` skips a command that nothing was learned for and reports it after the others.
* While the remote entity is off, `remote.send_command` and `remote.learn_command` do nothing.
* Codes are stored per RS-WFIREX4 (`.storage/rs_wfirex4_<mac>_codes`). Codes from earlier versions, which all devices shared in `.storage/rs_wfirex4_codes`, are copied to each RS-WFIREX4 on its first start. With several devices, remove the copies a device does not send with `remote.delete_command`.

## Infrared emitter

Each device also provides an `infrared` emitter entity (e.g. `infrared.living_infrared`).
Integrations that build IR commands on the [infrared entity platform](https://contributors.home-assistant.io/blog/2026/03/30/infrared-entity-platform/), such as air-conditioner climate integrations, can select it as their emitter.

* The carrier of the device is fixed at 38 kHz. Commands that ask for another carrier (e.g. 36 or 40 kHz) are sent with 38 kHz, which most receivers accept.
* Intervals are sent in units of 0.1 ms. Intervals longer than 25.5 ms are sent as a chain of `0xFF` bytes, the same way the device stores long gaps it has learned.
* The sensor polling, the remote and the emitter share one connection lock per device, so they never talk to the device at the same time.

## Troubleshooting

* Make sure your RS-WFIREX4 device is reachable on your network.
* If devices do not appear, try restarting Home Assistant.
* For network issues, check your firewall and router settings.

## Contributing

Feel free to open issues or pull requests in this repository.

The wire format in `protocol.py` has unit tests that do not need Home Assistant:

```bash
pip install -r tests/requirements.txt
pytest tests
```

