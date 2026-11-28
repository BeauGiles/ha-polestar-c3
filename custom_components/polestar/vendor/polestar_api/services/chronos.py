"""ChronosRequest envelope used by all chronos gRPC services.

APK structure:
    ChronosRequest {
        field 1: string id           — random UUID
        field 2: string vin
        field 3: string source       — always "RCS"
        field 4: TimeZone {
            field 1: int32 offset_minutes
        }
    }

Every chronos service request wraps this at field 1.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from ..codec import encode, encode_message

_offset_provider: Callable[[], int] | None = None


def set_utc_offset_provider(provider: Callable[[], int] | None) -> None:
    """Use *provider* for the time zone every chronos request carries.

    The server stores the offset with each time it is sent (charge timer, climate timers), so it must be the car
    owner's. Home Assistant sets this to its own time zone; the operating system's can be UTC (a Docker install
    without ``TZ``), which would put timers hours out. With no provider, the system time zone is used.
    """
    global _offset_provider
    _offset_provider = provider


def _utc_offset_minutes() -> int:
    """Return the UTC offset in minutes: the provider's, else the system time zone's."""
    if _offset_provider is not None:
        return int(_offset_provider())
    now = datetime.now(timezone.utc).astimezone()
    return int(now.utcoffset().total_seconds()) // 60


def build_chronos_request(vin: str) -> bytes:
    """Build a serialized ChronosRequest for the given VIN."""
    tz_bytes = encode({"offset": (1, "int32")}, {"offset": _utc_offset_minutes()})
    return encode(
        {
            "id": (1, "string"),
            "vin": (2, "string"),
            "source": (3, "string"),
            "time_zone": (4, "message"),
        },
        {
            "id": str(uuid.uuid4()),
            "vin": vin,
            "source": "RCS",
            "time_zone": tz_bytes,
        },
    )


def wrap_chronos(vin: str, payload: bytes = b"") -> bytes:
    """Wrap a chronos service request with ChronosRequest at field 1.

    If *payload* contains additional fields (starting at field 2+),
    they are appended after the ChronosRequest.
    """
    return encode_message(1, build_chronos_request(vin)) + payload
