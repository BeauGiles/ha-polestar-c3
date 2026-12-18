"""The checks on a VIN typed in setup, or moved to another account."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import pytest
from grpclib.const import Status
from grpclib.exceptions import GRPCError

_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "polestar" / "vin_access.py"
_SPEC = importlib.util.spec_from_file_location("polestar_vin_access", _PATH)
vin_access = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(vin_access)


class FakeCar:
    def __init__(self, error: Exception | None = None, delay: float = 0) -> None:
        self.error = error
        self.delay = delay

    async def get_battery(self):
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return None


@pytest.mark.parametrize(
    ("vin", "valid"),
    [
        ("LPSVSEDEEML000001", True),
        ("LPSVSEDEEML00001", False),
        ("LPSVSEDEEML0000012", False),
        ("LPSVSEDEEMLOOOOO1", False),
        ("LPSVSEDEE L000001", False),
        ("", False),
    ],
)
def test_vin_shape(vin, valid):
    assert vin_access.is_valid_vin(vin) is valid


async def test_permission_denied_is_a_refusal():
    assert await vin_access.car_is_refused(FakeCar(GRPCError(Status.PERMISSION_DENIED))) is True


@pytest.mark.parametrize(
    "error",
    [None, GRPCError(Status.UNAVAILABLE), GRPCError(Status.NOT_FOUND), OSError("offline")],
)
async def test_anything_else_is_not_a_refusal(error):
    assert await vin_access.car_is_refused(FakeCar(error)) is False


async def test_a_car_that_never_answers_is_not_a_refusal(monkeypatch):
    monkeypatch.setattr(vin_access, "_TIMEOUT", 0.01)
    assert await vin_access.car_is_refused(FakeCar(delay=1)) is False
