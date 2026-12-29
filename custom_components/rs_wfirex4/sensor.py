"""Sensors of the RS-WFIREX4 and RS-WFIREXU, by model."""

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    LIGHT_LUX,
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import Wfirex4ConfigEntry, Wfirex4Data
from .coordinator import Wfirex4Coordinator
from .entity import Wfirex4Entity
from .protocol import SensorReading


@dataclass(frozen=True, kw_only=True)
class Wfirex4SensorEntityDescription(SensorEntityDescription):
    """Description of a sensor; the key is part of its unique id."""

    label: str
    value: Callable[[SensorReading], float]


SENSORS = {
    description.key: description
    for description in (
        Wfirex4SensorEntityDescription(
            key="temperature",
            label="Temperature",
            value=lambda reading: reading.temperature,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        Wfirex4SensorEntityDescription(
            key="humidity",
            label="Humidity",
            value=lambda reading: reading.humidity,
            native_unit_of_measurement=PERCENTAGE,
            device_class=SensorDeviceClass.HUMIDITY,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        Wfirex4SensorEntityDescription(
            key="light",
            label="Light",
            value=lambda reading: reading.light,
            native_unit_of_measurement=LIGHT_LUX,
            device_class=SensorDeviceClass.ILLUMINANCE,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        # The stability of the readings, kept under the earlier key and name.
        Wfirex4SensorEntityDescription(
            key="reliability",
            label="Reliability",
            value=lambda reading: reading.stability,
            native_unit_of_measurement=PERCENTAGE,
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
    )
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Wfirex4ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of the model."""
    data = entry.runtime_data
    async_add_entities(Wfirex4Sensor(data, SENSORS[key]) for key in data.sensors)


class Wfirex4Sensor(
    Wfirex4Entity, CoordinatorEntity[Wfirex4Coordinator], SensorEntity
):
    """A sensor of the device."""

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
        return self.entity_description.value(self.coordinator.data)
