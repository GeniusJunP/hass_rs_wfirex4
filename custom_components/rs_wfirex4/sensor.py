"""Sensors of the RS-WFIREX4: temperature, humidity, illuminance and reliability."""

from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import LIGHT_LUX, PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import Wfirex4ConfigEntry, Wfirex4Data
from .coordinator import Wfirex4Coordinator
from .entity import Wfirex4Entity


@dataclass(frozen=True, kw_only=True)
class Wfirex4SensorEntityDescription(SensorEntityDescription):
    """Description of a sensor, whose key is a field of SensorReading."""

    label: str


SENSORS = (
    Wfirex4SensorEntityDescription(
        key="temperature",
        label="Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    Wfirex4SensorEntityDescription(
        key="humidity",
        label="Humidity",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    Wfirex4SensorEntityDescription(
        key="light",
        label="Light",
        native_unit_of_measurement=LIGHT_LUX,
        device_class=SensorDeviceClass.ILLUMINANCE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    Wfirex4SensorEntityDescription(
        key="reliability",
        label="Reliability",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.POWER_FACTOR,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_entities(
        Wfirex4Sensor(entry.runtime_data, description) for description in SENSORS
    )


class Wfirex4Sensor(
    Wfirex4Entity, CoordinatorEntity[Wfirex4Coordinator], SensorEntity
):
    """A sensor of the RS-WFIREX4."""

    entity_description: Wfirex4SensorEntityDescription

    def __init__(
        self, data: Wfirex4Data, description: Wfirex4SensorEntityDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(data, description.key, description.label)
        CoordinatorEntity.__init__(self, data.coordinator)
        self.entity_description = description

    @property
    def native_value(self) -> float:
        """Return the reading of this sensor."""
        return getattr(self.coordinator.data, self.entity_description.key)
