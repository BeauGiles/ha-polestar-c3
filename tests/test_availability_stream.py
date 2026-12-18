"""The usage mode stream: AvailabilityService/GetAvailability, parsed like the one-off read."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from polestar_api.codec import encode, encode_message
from polestar_api.models.availability import UsageMode
from polestar_api.services import availability as module
from polestar_api.services.availability import AvailabilityServiceClient


class FakeConnection:
    channel = object()
    backend = SimpleNamespace(availability_svc="/services.vehiclestates.availability.AvailabilityService")

    async def get_metadata(self, vin=None):
        return {}


def _response(usage_mode: int) -> bytes:
    return encode_message(3, encode({"usage_mode": (5, "enum")}, {"usage_mode": int(usage_mode)}))


@pytest.mark.asyncio
async def test_stream_yields_each_usage_mode(monkeypatch):
    methods: list[str] = []

    async def fake_unary_stream(channel, method, request, **kwargs):
        methods.append(method.rsplit("/", 1)[-1])
        yield _response(UsageMode.ABANDONED)
        yield b""  # a message without availability is skipped
        yield _response(UsageMode.DRIVING)

    monkeypatch.setattr(module.grpc_call, "unary_stream", fake_unary_stream)
    got = [a.usage_mode async for a in AvailabilityServiceClient(FakeConnection(), "TESTVIN").stream()]
    assert methods == ["GetAvailability"]
    assert got == [UsageMode.ABANDONED, UsageMode.DRIVING]
