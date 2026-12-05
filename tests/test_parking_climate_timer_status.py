"""SetTimers and DeleteTimer replies: {1 id, 2 vin, 3 status, 4 message} (the app's protos)."""

import pytest

from polestar_api.codec import encode
from polestar_api.exceptions import ApiError
from polestar_api.services.parking_climate_timer import _decode_timer_status

_REPLY = {"id": (1, "string"), "vin": (2, "string"), "status": (3, "int32"), "message": (4, "string")}


def _reply(status: int, message: str | None = None) -> bytes:
    return encode(_REPLY, {"id": "4f1c-request", "vin": "LPSVSEDEEML000000", "status": status, "message": message})


def test_status_is_read_from_field_3_not_the_request_id():
    assert _decode_timer_status(_reply(1)) == 1


def test_a_refused_delete_raises_with_the_server_message():
    with pytest.raises(ApiError, match="car offline"):
        _decode_timer_status(_reply(6, "car offline"), "Parking climate timer delete failed")
    with pytest.raises(ApiError, match="delete failed"):
        _decode_timer_status(_reply(0), "Parking climate timer delete failed")


def test_chronos_requests_carry_the_provided_time_zone():
    from polestar_api.codec import decode
    from polestar_api.services import chronos

    try:
        chronos.set_utc_offset_provider(lambda: 660)
        request = decode(chronos.build_chronos_request("LPSVSEDEEML000000"), {4: ("time_zone", "message")})
        assert decode(request["time_zone"], {1: ("offset", "int32")}) == {"offset": 660}
        chronos.set_utc_offset_provider(lambda: -300)
        request = decode(chronos.build_chronos_request("LPSVSEDEEML000000"), {4: ("time_zone", "message")})
        assert decode(request["time_zone"], {1: ("offset", "int32")}) == {"offset": -300}
    finally:
        chronos.set_utc_offset_provider(None)


def test_a_pending_change_is_marked_until_the_car_has_it():
    from polestar_api.codec import encode_message
    from polestar_api.services.parking_climate_timer import _encode_timer, _merge_timers_response
    from polestar_api.models.common import Weekday
    from polestar_api.models.parking_climate_timer import ParkingClimateTimer

    synced = ParkingClimateTimer(timer_id="a", index=0, ready_at_hour=22, activated=True, repeat=True,
                                 weekdays=(Weekday.THURSDAY, Weekday.FRIDAY))
    changed = ParkingClimateTimer(timer_id="a", index=0, ready_at_hour=6, activated=True, repeat=True,
                                  weekdays=(Weekday.THURSDAY,))
    other = ParkingClimateTimer(timer_id="b", index=1, ready_at_hour=5, ready_at_minute=25, weekdays=(Weekday.THURSDAY,))
    reply = encode_message(3, _encode_timer(synced)) + encode_message(3, _encode_timer(other)) + encode_message(
        4, _encode_timer(changed)
    )

    timers = _merge_timers_response(reply)

    assert [(t.timer_id, t.ready_at_hour, t.sync_status) for t in timers] == [("a", 6, "pending"), ("b", 5, "synced")]
