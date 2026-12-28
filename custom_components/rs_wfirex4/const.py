"""Constants for the rs_wfirex4 integration."""

from homeassistant.const import CONF_SCAN_INTERVAL

DOMAIN = "rs_wfirex4"

PORT = 60001

MANUFACTURER = "RATOC Systems"
MODEL = "RS-WFIREX4"
DEFAULT_NAME = "RS-WFIREX4"

CONF_TEMP_OFFSET = "temp_offset"
CONF_HUMI_OFFSET = "humi_offset"

# The options of a config entry, with their defaults.
DEFAULT_OPTIONS = {
    CONF_SCAN_INTERVAL: 60,
    CONF_TEMP_OFFSET: 0.0,
    CONF_HUMI_OFFSET: 0.0,
}
