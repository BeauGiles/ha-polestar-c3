"""GetTargetSoc: a new target the car hasn't confirmed yet comes beside the car's own."""

from polestar_api.codec import encode_int32, encode_message, encode_string
from polestar_api.models.charging import ChargeTargetLevelSettingType
from polestar_api.services.target_soc import TargetSocServiceClient


def _target(level, setting_type=3):
    return encode_int32(1, level) + encode_int32(2, setting_type) + encode_string(4, "mapp")


def _parse(*fields):
    head = encode_string(1, "id") + encode_string(2, "TESTVIN")
    return TargetSocServiceClient._parse(head + b"".join(encode_message(n, body) for n, body in fields))


def test_pending_target_beside_the_cars_own():
    target = _parse((3, _target(90)), (4, _target(80)))
    assert (target.target_level, target.pending_level) == (90, 80)
    assert target.setting_type == ChargeTargetLevelSettingType.CUSTOM
    assert target.source == "mapp"


def test_no_pending_target():
    target = _parse((3, _target(90)))
    assert (target.target_level, target.pending_level) == (90, None)


def test_empty_pending_message_is_not_a_target():
    assert _parse((3, _target(90)), (4, b"")).pending_level is None


def test_pending_target_only():
    target = _parse((4, _target(80)))
    assert (target.target_level, target.pending_level) == (0, 80)
