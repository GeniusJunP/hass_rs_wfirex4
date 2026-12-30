# RS-WFIREX Integration for Home Assistant

A custom Home Assistant integration for the RATOC Systems **RS-WFIREX4** and **RS-WFIREXU** infrared remote controllers. It provides:

* the built-in sensors of the model,
* an `infrared` emitter, through which other integrations send IR commands,
* an `infrared` receiver and a switch that makes the device listen, through which integrations such as [HAIR](https://github.com/DAB-LABS/HAIR) learn IR codes.

Learning, naming and storing remote buttons is left to such integrations.

## Installation

Requires Home Assistant 2026.11 or later.

### HACS (Recommended)

The integration is not in the HACS default list, so add this repository to HACS first:

1. Open HACS in Home Assistant.
2. Open the menu (⋮) at the top right and choose **Custom repositories**.
3. Enter `https://github.com/GeniusJunP/hass_rs_wfirex4`, choose the type **Integration**, and click **Add**.
4. Search for `RS-WFIREX4` in HACS and download it.
5. Restart Home Assistant.

### Manual Installation

1. Download the repository.
2. Copy the contents of the `custom_components/rs_wfirex4` folder into your Home Assistant `custom_components/rs_wfirex4` directory.
3. **Restart Home Assistant** to load the new integration.

## Configuration

### UI Setup

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for `RS-WFIREX4` and click **Configure**. A device found on the network by DHCP is offered too.
3. Fill in the following fields:
   * **Host**: IP address of the device
   * **MAC Address**: MAC address of the device
   * **Name**: Friendly name for this device
   * **Model**: RS-WFIREX4 or RS-WFIREXU. It is filled in for a device found by DHCP under the host name of an RS-WFIREXU (`WFIREXU`).
4. Click **Submit** to complete the setup. The device must answer at the host.

The model can be chosen again with **Reconfigure** on the integration entry. A device configured by an earlier version has no model until then: a repair issue asks for it, and meanwhile only the sensors every model has are set up. A DHCP discovery under the RS-WFIREXU host name fills in the model of such a device; it does not change a model that was chosen. DHCP discoveries also update the host of a configured device.

> **Note:** `configuration.yaml` is no longer read. Devices imported from it by earlier versions keep working.

### Options

A device starts with a scan interval of 60 seconds and no sensor offsets. Adjust them via the **Integration Options** in Home Assistant UI: the scan interval, the temperature offset, and the humidity offset for a model with a humidity sensor. Saving them reloads the device.

## Sensors

| Sensor | RS-WFIREX4 | RS-WFIREXU |
|---|---|---|
| Temperature | ✓ | ✓ |
| Humidity | ✓ | |
| Light | ✓ | |
| Reliability (diagnostic) | ✓ | ✓ |

The sensors of each model follow RATOC's specifications ([RS-WFIREX4](https://iot.ratocsystems.com/support/rs-wfirex4/spec/), [RS-WFIREXU](https://iot.ratocsystems.com/support/rs-wfirexu/spec/)). Changing the model removes the sensors it does not have.

"Reliability" is the stability the device reports with each reading: 0 after it powers on, rising to 100 % over time.

## Infrared emitter

Each device provides an `infrared` emitter entity (e.g. `infrared.living_infrared`).
Integrations that build IR commands on the [infrared entity platform](https://contributors.home-assistant.io/blog/2026/03/30/infrared-entity-platform/), such as air-conditioner climate integrations or HAIR, can select it as their emitter.

* The device sends on a fixed 38 kHz carrier. Commands for 36-40 kHz are sent on it, since receivers for those carriers usually accept 38 kHz. Commands for other carriers, such as 56 kHz, are refused with an error.
* Intervals are sent in units of 0.1 ms. Intervals longer than 25.5 ms are sent as a chain of `0xFF` bytes, the same way the device stores long gaps it has learned.
* The sensor polling, the emitter and the receiver share one connection lock per device, so they never talk to the device at the same time.

## Infrared receiver

Each device also provides an `infrared` receiver entity (e.g. `infrared.living_infrared_receiver`) and a `switch` that makes the device listen (e.g. `switch.living_listen`).

* The device hears a signal only while it listens: turning the switch on makes it listen until it hears one signal or about 30 seconds pass, and the switch turns off again. Turning it off stops listening.
* While the device listens, an IR command sent through the emitter waits until the window closes, up to about 30 seconds, and so does the sensor polling.
* Turning the switch on fails with an error when the device cannot be reached. A failure after the device started listening is logged as an error, and the switch turns off.
* What the device hears is passed to the receiver entity, without a carrier frequency, which the device does not report.
* The receiver entity has the attributes `capturing`, `capture_switch`, `window_ends_at` and `capture_mode: single`, so that integrations such as HAIR can open the window with the switch.

## When the device does not answer

All entities of the device, the emitter and the listen switch included, are unavailable while it does not answer the sensor polling, and come back with the next answer.

## Upgrading from versions with learned commands

Versions up to 2026.12.1 learned commands with `remote.learn_command` and made a button for each. This version removes the remote entity, the buttons and the devices of the learned remotes. The learned codes stay in `.storage/rs_wfirex4_<mac>_codes`, which this version neither reads nor deletes; move them to an integration such as HAIR before upgrading.

## Troubleshooting

* Make sure your device is reachable on your network.
* If devices do not appear, try restarting Home Assistant.
* For network issues, check your firewall and router settings.

## Contributing

Feel free to open issues or pull requests in this repository.

The tests run Home Assistant with a simulated device on `127.0.0.1:60001`, the port the device uses:

```bash
pip install -r tests/requirements.txt
pytest
```

Install the `pytest-homeassistant` release that matches the Home Assistant version to test.
