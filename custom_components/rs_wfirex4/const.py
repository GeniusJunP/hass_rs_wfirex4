"""Constants for the rs_wfirex4 integration."""

from enum import StrEnum

from homeassistant.const import CONF_SCAN_INTERVAL

DOMAIN = "rs_wfirex4"

PORT = 60001

MANUFACTURER = "RATOC Systems"

CONF_MODEL = "model"
CONF_TEMP_OFFSET = "temp_offset"
CONF_HUMI_OFFSET = "humi_offset"

# The options of a config entry, with their defaults.
DEFAULT_OPTIONS = {
    CONF_SCAN_INTERVAL: 60,
    CONF_TEMP_OFFSET: 0.0,
    CONF_HUMI_OFFSET: 0.0,
}


class Model(StrEnum):
    """The models this integration knows."""

    RS_WFIREX4 = "RS-WFIREX4"
    RS_WFIREXU = "RS-WFIREXU"


# The sensors of each model, by the sensor keys of sensor.py, from RATOC's
# specifications: https://iot.ratocsystems.com/support/rs-wfirex4/spec/ and
# https://iot.ratocsystems.com/support/rs-wfirexu/spec/. The stability
# ("reliability") is a value of the sensor response, not a sensor.
MODEL_SENSORS = {
    Model.RS_WFIREX4: ("temperature", "humidity", "light", "reliability"),
    Model.RS_WFIREXU: ("temperature", "reliability"),
}

# The host names models are seen with in DHCP, in lower case as Home Assistant
# passes them. Only the RS-WFIREXU one has been seen.
DHCP_HOSTNAMES = {"wfirexu": Model.RS_WFIREXU}
