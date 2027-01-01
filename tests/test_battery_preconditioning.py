"""Manual battery preconditioning: the Battery field, the two commands and the car record flag."""

from __future__ import annotations

from polestar_api.codec import encode_int32, encode_message
from polestar_api.models.battery import (
    Battery,
    ManualPreconditioningStatus,
    ManualPreconditioningUnavailableReason,
)
from polestar_api.models.invocation import (
    InvocationRequest,
    ManualBatteryPreconditioningStartRequest,
    ManualBatteryPreconditioningStopRequest,
)


def test_battery_reads_manual_preconditioning():
    body = encode_int32(1, 3) + encode_message(3, encode_int32(1, 1_800_000_000))
    info = Battery.from_bytes(encode_message(29, body)).manual_preconditioning
    assert info.status == ManualPreconditioningStatus.ON
    assert info.ending_at.seconds == 1_800_000_000


def test_battery_reads_why_preconditioning_is_unavailable():
    body = encode_int32(1, 5) + encode_int32(2, 3)
    info = Battery.from_bytes(encode_message(29, body)).manual_preconditioning
    assert info.status == ManualPreconditioningStatus.UNAVAILABLE
    assert info.unavailable_reason == ManualPreconditioningUnavailableReason.LOW_ENERGY


def test_battery_without_the_field():
    assert Battery.from_bytes(b"").manual_preconditioning is None


def test_command_requests():
    request = InvocationRequest(vin="TESTVIN")
    envelope = encode_message(1, request.to_bytes())
    assert ManualBatteryPreconditioningStartRequest(request=request, start=True).to_bytes() == envelope + encode_int32(2, 1)
    assert ManualBatteryPreconditioningStopRequest(request=request).to_bytes() == envelope
