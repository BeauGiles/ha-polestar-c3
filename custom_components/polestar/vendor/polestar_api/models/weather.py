"""Weather report at car's location."""

from __future__ import annotations

from dataclasses import dataclass

from ..wire import ProtoMessage


@dataclass(frozen=True)
class WeatherReport(ProtoMessage, schema={
    1: "timestamp_epoch_millis",
    2: "temperature_celsius",
    3: "condition_code",
}):
    timestamp_epoch_millis: int = 0
    temperature_celsius: float = 0.0
    # WeatherCondition in the Volvo app: 1 cloudy, 2 partly cloudy, 3 sunny, 4 rainy, 5 snowy (0 = not sent).
    condition_code: int = 0
