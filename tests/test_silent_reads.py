"""A settings read that gets no reply keeps the last value, rather than replacing it with an empty one."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from polestar_api.exceptions import AuthError, AuthUnavailableError, NetworkError
from polestar_api.services import amp_limit, charge_timer, parking_climate_timer, target_soc

from .test_unsupported_entities import FakeRegistry, FakeVehicle, _coordinator, _load

READS = [
    ("target_soc", target_soc, "TargetSocServiceClient", "get"),
    ("amp_limit", amp_limit, "AmpLimitServiceClient", "get"),
    ("charge_timer", charge_timer, "ChargeTimerServiceClient", "get"),
    ("climate_timers", parking_climate_timer, "ParkingClimateTimerServiceClient", "get_timers"),
    ("climate_timer_settings", parking_climate_timer, "ParkingClimateTimerServiceClient", "get_timer_settings"),
]


class FakeConnection:
    channel = object()

    def __getattr__(self, name):
        return SimpleNamespace(**{f"{n}_svc": "/svc" for n in
                                  ("target_soc", "amp_limit", "charge_timer", "parking_climate_timer")})

    async def get_metadata(self, vin):
        return {}


async def _silent(*args, **kwargs):
    await asyncio.sleep(10)
    yield b""


async def _closed(*args, **kwargs):
    return
    yield


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [_silent, _closed])
@pytest.mark.parametrize(("attr", "service", "client", "method"), READS)
async def test_no_reply_keeps_the_last_value(monkeypatch, attr, service, client, method, stream):
    monkeypatch.setattr(service, "_STREAM_TIMEOUT", 0.01)
    monkeypatch.setattr(service, "grpc_call", SimpleNamespace(unary_stream=stream))
    read = getattr(getattr(service, client)(FakeConnection(), "VIN"), method)
    with pytest.raises(NetworkError):
        await read()

    module, _ = _load(monkeypatch, FakeRegistry())
    vehicle = FakeVehicle({})
    setattr(vehicle, module._FETCH_ATTR_LOOKUP[attr], read)
    coordinator = _coordinator(module, vehicle)
    values, successful = await coordinator._async_fetch_values(
        (attr,), module.PolestarVehicleData(**{attr: "last good"})
    )
    assert values == {attr: "last good"} and successful == 0
    assert not coordinator.has_read(attr)


@pytest.mark.asyncio
async def test_a_reply_without_timers_still_means_none(monkeypatch):
    async def empty(*args, **kwargs):
        yield b""

    monkeypatch.setattr(parking_climate_timer, "grpc_call", SimpleNamespace(unary_stream=empty))
    client = parking_climate_timer.ParkingClimateTimerServiceClient(FakeConnection(), "VIN")
    assert await client.get_timers() == []


@pytest.mark.asyncio
async def test_only_a_refused_sign_in_asks_for_a_new_one(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    refused = type("ConfigEntryAuthFailed", (Exception,), {})
    monkeypatch.setattr(module, "ConfigEntryAuthFailed", refused)
    previous = module.PolestarVehicleData(amp_limit="last good")

    coordinator = _coordinator(module, FakeVehicle({"amp_limit": AuthUnavailableError("503")}))
    values, _ = await coordinator._async_fetch_values(("amp_limit",), previous)
    assert values == {"amp_limit": "last good"}

    coordinator = _coordinator(module, FakeVehicle({"amp_limit": AuthError("wrong password")}))
    with pytest.raises(refused):
        await coordinator._async_fetch_values(("amp_limit",), previous)
