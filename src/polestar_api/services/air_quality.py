"""Outside air quality and pollen at the car's location (REST, not gRPC).

The Polestar app's ``C3WeatherController`` reads ``GET {c3.url}/air-quality/current-conditions/{vin}`` with the
same bearer token as the gRPC calls; ``c3.url`` comes from the C3 discovery reply.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from ..discovery import _SSL_CONTEXT
from ..grpc import CALL_COUNTS
from ..exceptions import ApiError, FeatureNotAvailableError, NetworkError
from ..models.air_quality import AirQualityReport, parse_air_quality

if TYPE_CHECKING:
    from ..connection import GrpcConnection

AIR_QUALITY_PATH = "/air-quality/current-conditions/{vin}"
# The name this REST read is counted under alongside the gRPC methods (diagnostics: api_calls). Volvo C3 uses it too.
AIR_QUALITY_CALL = "air-quality/current-conditions"


class AirQualityServiceClient:
    def __init__(self, connection: GrpcConnection, vin: str) -> None:
        self._connection = connection
        self._vin = vin

    async def get_current(self) -> AirQualityReport | None:
        """Current outside air quality and pollen, or None when the reply holds neither."""
        metadata = await self._connection.get_metadata(self._vin)
        headers = {
            "Authorization": metadata["authorization"],
            "vin": self._vin,
            "Accept": "application/json",
            "Accept-Language": "en",  # pollen and pollutant names are the entity keys
        }
        url = self._connection.rest_url.rstrip("/") + AIR_QUALITY_PATH.format(vin=self._vin)
        CALL_COUNTS[AIR_QUALITY_CALL] += 1
        try:
            async with httpx.AsyncClient(verify=_SSL_CONTEXT, timeout=15) as client:
                r = await client.get(url, headers=headers)
        except httpx.HTTPError as err:
            raise NetworkError(f"Air quality request failed: {type(err).__name__}") from err
        if r.status_code in (403, 404, 501):
            raise FeatureNotAvailableError(f"Air quality not offered here: HTTP {r.status_code}", r.status_code)
        if r.status_code == 204:
            return None
        if r.status_code != 200:
            raise ApiError(f"Air quality request failed: HTTP {r.status_code}", r.status_code)
        try:
            body = r.json()
        except ValueError as err:
            raise ApiError("Air quality reply was not JSON") from err
        return parse_air_quality(body)
