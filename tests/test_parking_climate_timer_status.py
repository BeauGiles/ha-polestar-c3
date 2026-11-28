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
