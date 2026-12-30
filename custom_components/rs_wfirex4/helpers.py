"""Helpers shared by the setup, the config flow and the entities."""

import logging
from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo, format_mac

from .client import Wfirex4ConnectionError
from .const import DOMAIN, MANUFACTURER, MODEL_SENSORS, Model
from .protocol import Wfirex4Error, Wfirex4RefusedError
from .receiver import Wfirex4StoppedError

_LOGGER = logging.getLogger(__name__)

# The message a user sees for each error, most specific first.
_ERROR_MESSAGES = (
    (Wfirex4StoppedError, "listen_stopped"),
    (Wfirex4ConnectionError, "not_responding"),
    (Wfirex4RefusedError, "command_refused"),
    (Wfirex4Error, "invalid_response"),
)

# The sensor keys of any model.
ALL_SENSORS = tuple(dict.fromkeys(k for s in MODEL_SENSORS.values() for k in s))


def default_name(mac: str, prefix: str) -> str:
    """Return a device name of the prefix and the last 3 bytes of the MAC."""
    return f"{prefix} ({format_mac(mac)[-8:].replace(':', '')})"


def build_device_info(mac: str, name: str, model: Model | None) -> DeviceInfo:
    """Return the device info of the device with this MAC."""
    return DeviceInfo(
        identifiers={(DOMAIN, mac)},
        manufacturer=MANUFACTURER,
        model=model,
        name=name,
    )


def unique_id(mac: str, key: str) -> str:
    """Return the unique id of an entity of the device with this MAC."""
    return f"wfirex4_{mac}_{key}"


def model_sensors(model: Model | None) -> tuple[str, ...]:
    """Return the sensor keys of a model, or of every model if it is not chosen."""
    if model is not None:
        return MODEL_SENSORS[model]
    return tuple(
        key for key in ALL_SENSORS if all(key in s for s in MODEL_SENSORS.values())
    )


def error_message(err: Wfirex4Error, host: str) -> dict[str, Any]:
    """Return the translation of an error for its user, and log the error itself."""
    _LOGGER.debug("Request to %s failed: %s", host, err)
    return {
        "translation_domain": DOMAIN,
        "translation_key": next(k for c, k in _ERROR_MESSAGES if isinstance(err, c)),
        "translation_placeholders": {"host": host},
    }
