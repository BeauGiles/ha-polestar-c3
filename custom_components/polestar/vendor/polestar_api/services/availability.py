"""Availability service — check if car is reachable."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from .. import grpc as grpc_call
from ..codec import decode
from ..models.availability import Availability
from ..models.common import VehicleRequest

if TYPE_CHECKING:
    from ..connection import GrpcConnection

class AvailabilityServiceClient:
    def __init__(self, connection: GrpcConnection, vin: str) -> None:
        self._connection = connection
        self._vin = vin

    @property
    def _svc(self) -> str:
        return self._connection.backend.availability_svc

    async def get_latest(self) -> Availability | None:
        request = VehicleRequest(vin=self._vin)
        metadata = await self._connection.get_metadata(self._vin)
        data = await grpc_call.unary_unary(
            self._connection.channel,
            f"{self._svc}/GetLatestAvailability",
            request.to_bytes(),
            metadata=metadata,
        )
        return _parse(data)

    async def stream(self) -> AsyncIterator[Availability]:
        """Stream usage mode and availability (server-push). The first message is the current state."""
        request = VehicleRequest(vin=self._vin)
        metadata = await self._connection.get_metadata(self._vin)
        async for data in grpc_call.unary_stream(
            self._connection.channel,
            f"{self._svc}/GetAvailability",
            request.to_bytes(),
            metadata=metadata,
        ):
            availability = _parse(data)
            if availability is not None:
                yield availability


def _parse(data: bytes) -> Availability | None:
    raw = decode(data, {3: ("availability", "message")})
    if raw.get("availability"):
        return Availability.from_bytes(raw["availability"])
    return None
