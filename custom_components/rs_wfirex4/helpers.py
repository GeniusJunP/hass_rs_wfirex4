"""Helpers shared by the setup and the config flow."""

from homeassistant.helpers.device_registry import DeviceInfo, format_mac

from .const import DEFAULT_NAME, DOMAIN, MANUFACTURER, MODEL


def default_name(mac: str) -> str:
    """Return the default device name, which ends in the last 3 bytes of the MAC."""
    return f"{DEFAULT_NAME} ({format_mac(mac)[-8:].replace(':', '')})"


def build_device_info(mac: str, name: str) -> DeviceInfo:
    """Return the device info of the RS-WFIREX4 with this MAC."""
    return DeviceInfo(
        identifiers={(DOMAIN, mac)},
        manufacturer=MANUFACTURER,
        model=MODEL,
        name=name,
    )
