"""Checks on a VIN typed in setup, or moved to another account."""

from __future__ import annotations

import asyncio
import logging
import re

from grpclib.const import Status
from grpclib.exceptions import GRPCError

_LOGGER = logging.getLogger(__name__)

# 17 letters and digits; a VIN never uses I, O or Q.
_VIN = re.compile(r"[A-HJ-NPR-Z0-9]{17}")
_TIMEOUT = 20


def is_valid_vin(vin: str) -> bool:
    return _VIN.fullmatch(vin) is not None


async def car_is_refused(vehicle) -> bool:
    """Return True only if the backend says this account may not read the car.

    Reads the battery once. A car that is offline, a timeout or any other error is not a refusal,
    so setup is never blocked by a car that just can't answer.
    """
    try:
        await asyncio.wait_for(vehicle.get_battery(), _TIMEOUT)
    except GRPCError as err:
        if err.status == Status.PERMISSION_DENIED:
            return True
        _LOGGER.warning("Could not check access to the car (%s); carrying on", err.status.name)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not check access to the car (%s); carrying on", type(err).__name__)
    return False
