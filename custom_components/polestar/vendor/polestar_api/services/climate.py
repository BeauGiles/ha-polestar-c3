"""Parking climatization service — climate status."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from .. import grpc as grpc_call
from ..codec import decode, decode_packed_varints
from ..models.climate import (
    ClimatizationInfo,
    ClimatizationRequestType,
    ClimatizationRunningStatus,
    HeatOrCoolAction,
)
from ..models.climatization import HeatingIntensity
from ..models.common import VehicleRequest

if TYPE_CHECKING:
    from ..connection import GrpcConnection

_LOGGER = logging.getLogger(__name__)

_RESPONSE_SCHEMA = {3: ("climate", "message")}

# ParkingClimatization field 6, Ventilation: what the running climate is doing.
# NEUTRAL is neither heating nor cooling, so the climate only moves air.
_VENTILATION = {
    1: HeatOrCoolAction.COOLING,
    2: HeatOrCoolAction.HEATING,
    3: HeatOrCoolAction.VENTILATION_ONLY,
}

# ParkingClimatization fields 4 and 5: ErrorType and WarningType (repeated).
_ERRORS = {
    1: "fuel_low",
    2: "battery_low",
    3: "not_connected_to_power",
    4: "no_start_needed",
    5: "service_required",
    6: "temporarily_not_available",
    7: "persistent_error_detected",
    8: "reached_max_runtime",
}
_WARNINGS = {
    1: "battery_low",
    2: "run_time_nearing_limit",
}


class ClimateServiceClient:
    """Parking climatization status service."""

    def __init__(self, connection: GrpcConnection, vin: str) -> None:
        self._connection = connection
        self._vin = vin

    @property
    def _svc(self) -> str:
        return self._connection.backend.climate_svc

    @staticmethod
    def _map_running_status(value: int | None) -> ClimatizationRunningStatus:
        mapping = {
            1: ClimatizationRunningStatus.ACTIVE,
            2: ClimatizationRunningStatus.IDLE,
            3: ClimatizationRunningStatus.START_ATTEMPT,
        }
        return mapping.get(value, ClimatizationRunningStatus.UNDEFINED)

    @staticmethod
    def _map_request_type(value: int | None) -> ClimatizationRequestType:
        mapping = {
            1: ClimatizationRequestType.NOW_FROM_HMI,
            2: ClimatizationRequestType.NOW_FROM_REMOTE,
            3: ClimatizationRequestType.TIMER,
            4: ClimatizationRequestType.KEEP_CLIMATE,
        }
        return mapping.get(value, ClimatizationRequestType.UNDEFINED)

    @staticmethod
    def _map_seat_heating(value: int | None) -> HeatingIntensity | None:
        if value is None:
            return None
        try:
            return HeatingIntensity(value)
        except ValueError:
            return None

    @staticmethod
    def _timestamp_seconds(value) -> int | None:
        """Seconds since the epoch from a Timestamp message, or ``None`` when it is absent."""
        if not isinstance(value, bytes):
            return None
        seconds = decode(value).get(1)
        return int(seconds) if isinstance(seconds, int) and seconds > 0 else None

    @staticmethod
    def _enum_list(value, names: dict[int, str], kind: str) -> tuple[str, ...]:
        """Names for a repeated enum field (packed bytes, one number or several), skipping UNSPECIFIED."""
        if isinstance(value, bytes):
            numbers = decode_packed_varints(value)
        elif isinstance(value, list):
            numbers = [n for item in value for n in (decode_packed_varints(item) if isinstance(item, bytes) else [item])]
        elif isinstance(value, int):
            numbers = [value]
        else:
            return ()
        result = []
        for number in numbers:
            if not number:
                continue
            name = names.get(number)
            if name is None:
                _LOGGER.debug("Unrecognised climate %s %s", kind, number)
                name = f"{kind}_{number}"
            if name not in result:
                result.append(name)
        return tuple(result)

    @staticmethod
    def _infer_heat_or_cool_action(raw: dict) -> HeatOrCoolAction:
        """From the car's ventilation field (6); without it, compare the cabin and target temperatures."""
        ventilation = raw.get(6)
        if isinstance(ventilation, int) and ventilation in _VENTILATION:
            return _VENTILATION[ventilation]
        if ventilation:
            _LOGGER.debug("Unrecognised climate ventilation %s", ventilation)

        current_temp = raw.get(7)
        requested_temp = raw.get(8)
        if not isinstance(current_temp, (int, float)) or not isinstance(requested_temp, (int, float)):
            return HeatOrCoolAction.UNDEFINED
        if requested_temp > current_temp:
            return HeatOrCoolAction.HEATING
        if requested_temp < current_temp:
            return HeatOrCoolAction.COOLING
        return HeatOrCoolAction.NOT_REQUIRED

    @classmethod
    def _parse_digital_twin(cls, climate_bytes: bytes) -> ClimatizationInfo:
        raw = decode(climate_bytes)
        current_temp = raw.get(7)
        target_temp = raw.get(8)
        return ClimatizationInfo(
            running_status=cls._map_running_status(raw.get(2)),
            request_type=cls._map_request_type(raw.get(15)),
            time_remaining=int(raw.get(3, 0) or 0),
            heat_or_cool_action=cls._infer_heat_or_cool_action(raw),
            current_temperature_celsius=float(current_temp) if isinstance(current_temp, (int, float)) else None,
            target_temperature_celsius=float(target_temp) if isinstance(target_temp, (int, float)) else None,
            front_left_seat=cls._map_seat_heating(raw.get(9)),
            front_right_seat=cls._map_seat_heating(raw.get(10)),
            # Wire order is front-left, front-right, rear-left, rear-right (not
            # rear-right-then-rear-left) -- verified against a real car's
            # per-seat heating state by ericyew/unofficial-polestar-api.
            rear_left_seat=cls._map_seat_heating(raw.get(11)),
            rear_right_seat=cls._map_seat_heating(raw.get(12)),
            steering_wheel=cls._map_seat_heating(raw.get(13)),
            started_at=cls._timestamp_seconds(raw.get(14)),
            ending_at=cls._timestamp_seconds(raw.get(16)),
            errors=cls._enum_list(raw.get(4), _ERRORS, "error"),
            warnings=cls._enum_list(raw.get(5), _WARNINGS, "warning"),
        )

    @classmethod
    def _parse(cls, data: bytes) -> ClimatizationInfo | None:
        raw = decode(data, _RESPONSE_SCHEMA)
        if raw.get("climate"):
            climate_bytes = raw["climate"]
            payload = decode(climate_bytes)
            if isinstance(payload.get(1), bytes):
                return cls._parse_digital_twin(climate_bytes)
            return ClimatizationInfo.from_bytes(climate_bytes)
        return None

    async def get_latest(self) -> ClimatizationInfo | None:
        request = VehicleRequest(vin=self._vin)
        metadata = await self._connection.get_metadata(self._vin)
        data = await grpc_call.unary_unary(
            self._connection.channel,
            f"{self._svc}/GetLatestParkingClimatization",
            request.to_bytes(),
            metadata=metadata,
        )
        return self._parse(data)

    async def stream(self) -> AsyncIterator[ClimatizationInfo]:
        """Stream parking climatization status updates."""
        request = VehicleRequest(vin=self._vin)
        metadata = await self._connection.get_metadata(self._vin)
        async for data in grpc_call.unary_stream(
            self._connection.channel,
            f"{self._svc}/GetParkingClimatization",
            request.to_bytes(),
            metadata=metadata,
        ):
            status = self._parse(data)
            if status is not None:
                yield status
