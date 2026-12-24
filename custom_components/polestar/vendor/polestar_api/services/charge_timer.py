"""Charge timer service — get/set global battery charge timer."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from .. import grpc as grpc_call
from ..codec import decode, encode, encode_bool, encode_message
from ..exceptions import NetworkError
from ..models.charging import BatteryChargeTimer, ChargeTimerResponse
from ..models.common import (
    CHRONOS_SUCCESS_STATES,
    ChronosStatus,
    ResponseStatus,
    ResponseStatusCode,
)
from .chronos import wrap_chronos

if TYPE_CHECKING:
    from ..connection import GrpcConnection

_STREAM_TIMEOUT = 10.0


class ChargeTimerServiceClient:
    def __init__(self, connection: GrpcConnection, vin: str) -> None:
        self._connection = connection
        self._vin = vin

    @property
    def _svc(self) -> str:
        return self._connection.backend.charge_timer_svc

    @staticmethod
    def _parse(data: bytes) -> ChargeTimerResponse:
        """Parse GetGlobalChargeTimerResponse — timer is at field 1 (not enveloped).

        A change the car hasn't confirmed yet waits at field 2 (pendingGlobalChargeTimer, sync status SYNCING) and
        wins, as in the app. Reading only field 1 showed the old time until the car woke (3.5 minutes on a parked
        XC40, 6 December), and changing the other end of the window then sent the old time back.
        """
        raw = decode(data)
        payload = raw.get(2)  # pendingGlobalChargeTimer
        if not isinstance(payload, bytes) or not payload:
            payload = raw.get(1)  # globalChargeTimer
        if isinstance(payload, bytes):
            return ChargeTimerResponse(timer=BatteryChargeTimer.from_bytes(payload))
        return ChargeTimerResponse()

    @staticmethod
    def _parse_set(data: bytes) -> ChargeTimerResponse:
        """Parse the flat SetGlobalChargeTimerResponse {1: id, 2: status, ...}.

        status (field 2) is the chronos delivery lifecycle enum (same as SetTargetSoc).
        """
        raw = decode(data)
        status_code = raw.get(2, 0)
        try:
            chronos_status = ChronosStatus(status_code)
        except ValueError:
            chronos_status = ChronosStatus.UNKNOWN_ERROR
        succeeded = chronos_status in CHRONOS_SUCCESS_STATES
        return ChargeTimerResponse(
            response_status=ResponseStatus(
                status=ResponseStatusCode.SUCCESS if succeeded else ResponseStatusCode.ERROR,
                status_code=status_code,
            ),
        )

    async def get(self) -> ChargeTimerResponse:
        metadata = await self._connection.get_metadata(self._vin)
        metadata["vin"] = self._vin
        data = None
        try:
            async with asyncio.timeout(_STREAM_TIMEOUT):
                async for data in grpc_call.unary_stream(
                    self._connection.channel,
                    f"{self._svc}/GetGlobalChargeTimerStream",
                    wrap_chronos(self._vin),
                    metadata=metadata,
                ):
                    break
        except TimeoutError:
            pass
        if data is None:
            raise NetworkError("no reply to the charging schedule read")
        return self._parse(data)

    async def set(self, timer: BatteryChargeTimer) -> ChargeTimerResponse:
        # APK: REQUEST=1 (ChronosRequest), CHARGE_TIMER=2, TIME_IS_UTC0=3
        payload = encode_message(2, timer.to_bytes()) + encode_bool(3, False)
        metadata = await self._connection.get_metadata(self._vin)
        metadata["vin"] = self._vin
        data = await grpc_call.unary_unary(
            self._connection.channel,
            f"{self._svc}/SetGlobalChargeTimer",
            wrap_chronos(self._vin, payload),
            metadata=metadata,
        )
        return self._parse_set(data)
