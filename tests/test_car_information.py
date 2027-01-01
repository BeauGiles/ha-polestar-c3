"""Tests for the MyCars car information service and the vehicle details it fills in."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from polestar_api.codec import encode, encode_int32, encode_message, encode_packed_varints
from polestar_api.models.car_information import MyCar
from polestar_api.services import car_information as service_module
from polestar_api.services.car_information import CarInformationServiceClient
from polestar_api.vehicle import Vehicle

CAR_SCHEMA = {
    "vin": (1, "string"),
    "code": (5, "string"),
    "name": (6, "string"),
    "year": (7, "string"),
    "software": (9, "string"),
    "market": (10, "string"),
}
MY_CAR_SCHEMA = {"linked": (2, "bool"), "owner": (3, "bool"), "plate": (4, "string")}


def _my_car(
    vin: str, name: str, *, plate: str | None = None, year: str = "2025", charging: bytes | None = None,
    extra: bytes = b"",
) -> bytes:
    car = encode(
        CAR_SCHEMA,
        {"vin": vin, "code": "814", "name": name, "year": year, "software": "4.2.11", "market": "AU"},
    )
    if charging is not None:
        car += encode_message(35, charging)
    car += extra
    values = {"linked": True, "owner": True}
    if plate is not None:
        values["plate"] = plate
    return encode_message(1, car) + encode(MY_CAR_SCHEMA, values)


def _response(*my_cars: bytes) -> bytes:
    return b"".join(encode_message(1, my_car) for my_car in my_cars)


class FakeConnection:
    channel = object()
    backend = SimpleNamespace(car_information_svc="/car_information.CarInformation")

    async def get_metadata(self, vin=None):
        return {}


def _client(monkeypatch, response: bytes, calls: list | None = None) -> CarInformationServiceClient:
    async def fake_unary_unary(channel, method, request, **kwargs):
        if calls is not None:
            calls.append((method, request))
        return response

    monkeypatch.setattr(service_module.grpc_call, "unary_unary", fake_unary_unary)
    return CarInformationServiceClient(FakeConnection(), "VIN0000000000001")


@pytest.mark.asyncio
async def test_decodes_a_single_car(monkeypatch):
    calls: list = []
    client = _client(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 4", plate="ABC123")), calls)

    cars = await client.get_my_cars()

    assert calls == [("/car_information.CarInformation/GetMyCars", b"")]
    assert len(cars) == 1
    assert isinstance(cars[0], MyCar)
    assert cars[0].car.vin == "VIN0000000000001"
    assert cars[0].car.vehicle_type_name == "Polestar 4"
    assert cars[0].car.vehicle_type_code == "814"
    assert cars[0].car.model_year == "2025"
    assert cars[0].car.market == "AU"
    assert cars[0].car.consumer_software_version == "4.2.11"
    assert cars[0].registration_plate == "ABC123"
    assert cars[0].user_is_owner


@pytest.mark.asyncio
async def test_decodes_several_cars_and_picks_ours_by_vin(monkeypatch):
    client = _client(
        monkeypatch,
        _response(_my_car("OTHERVIN000000001", "Polestar 2"), _my_car("VIN0000000000001", "Polestar 4")),
    )

    assert len(await client.get_my_cars()) == 2
    assert (await client.get_my_car()).car.vehicle_type_name == "Polestar 4"


@pytest.mark.asyncio
async def test_returns_none_when_the_vin_is_not_on_the_account(monkeypatch):
    client = _client(monkeypatch, _response(_my_car("OTHERVIN000000001", "Polestar 2")))

    assert await client.get_my_car() is None


@pytest.mark.asyncio
async def test_empty_response_means_no_cars(monkeypatch):
    client = _client(monkeypatch, b"")

    assert await client.get_my_cars() == []


def _vehicle(monkeypatch, response: bytes, **details) -> Vehicle:
    monkeypatch.setattr(service_module.grpc_call, "unary_unary", _fixed(response))
    return Vehicle(vin="VIN0000000000001", connection=FakeConnection(), **details)


def _fixed(response: bytes):
    async def fake_unary_unary(channel, method, request, **kwargs):
        return response

    return fake_unary_unary


@pytest.mark.asyncio
async def test_vehicle_without_details_gets_them_from_car_information(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 4", plate="ABC123")))

    await vehicle.async_load_car_information()

    assert vehicle.model_name == "Polestar 4"
    assert vehicle.model_year == 2025
    assert vehicle.registration_no == "ABC123"


@pytest.mark.asyncio
async def test_details_from_discovery_are_kept(monkeypatch):
    vehicle = _vehicle(
        monkeypatch,
        _response(_my_car("VIN0000000000001", "Polestar 4", plate="ABC123")),
        model_name="Discovery name",
        model_year=2024,
        registration_no="XYZ789",
    )

    await vehicle.async_load_car_information()

    assert vehicle.model_name == "Discovery name"
    assert vehicle.model_year == 2024
    assert vehicle.registration_no == "XYZ789"


@pytest.mark.asyncio
async def test_a_missing_registration_stays_none(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 4")))

    await vehicle.async_load_car_information()

    assert vehicle.model_name == "Polestar 4"
    assert vehicle.registration_no is None


@pytest.mark.asyncio
async def test_failure_leaves_the_vehicle_unchanged(monkeypatch):
    async def failing(channel, method, request, **kwargs):
        raise ConnectionError("unreachable")

    monkeypatch.setattr(service_module.grpc_call, "unary_unary", failing)
    vehicle = Vehicle(vin="VIN0000000000001", connection=FakeConnection())

    await vehicle.async_load_car_information()

    assert vehicle.model_name is None
    assert vehicle.model_year is None
    assert vehicle.registration_no is None


# What the car reports under "charging": a global charge timer (field 11) but no per-location limit (field 16).
GLOBAL_TIMER_ONLY = encode({"global_timer": (11, "bool"), "type": (10, "int32")}, {"global_timer": True, "type": 2})
WITH_LOCATIONS = encode({"max_locations": (16, "int32")}, {"max_locations": 5})


@pytest.mark.asyncio
async def test_car_without_a_location_limit_has_no_charge_locations(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 4", charging=GLOBAL_TIMER_ONLY)))

    await vehicle.async_load_car_information()

    assert vehicle.supports_charge_locations is False


@pytest.mark.asyncio
async def test_car_with_a_location_limit_supports_charge_locations(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 2", charging=WITH_LOCATIONS)))

    await vehicle.async_load_car_information()

    assert vehicle.supports_charge_locations is True


@pytest.mark.asyncio
async def test_unknown_when_the_car_reports_no_charging_block(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 4")))

    await vehicle.async_load_car_information()

    assert vehicle.supports_charge_locations is None


# The "locks" block of a Polestar 4: lock type, unlock type and trunk unlock, but no window or sunroof control.
LOCKS_WITHOUT_WINDOWS = encode({"lock_type": (1, "int32"), "unlock_type": (2, "int32"), "trunk": (10, "bool")}, {"lock_type": 2, "unlock_type": 3, "trunk": True})
LOCKS_WITH_WINDOWS = encode({"windows": (5, "bool"), "sunroof": (6, "bool")}, {"windows": True, "sunroof": True})


def _my_car_with_locks(locks: bytes) -> bytes:
    car = encode(CAR_SCHEMA, {"vin": "VIN0000000000001", "name": "Polestar 4"}) + encode_message(36, locks)
    return encode_message(1, car) + encode(MY_CAR_SCHEMA, {"owner": True})


@pytest.mark.asyncio
async def test_car_without_window_and_sunroof_control_is_detected(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car_with_locks(LOCKS_WITHOUT_WINDOWS)))

    await vehicle.async_load_car_information()

    assert vehicle.supports_window_control is False
    assert vehicle.supports_sunroof_control is False


@pytest.mark.asyncio
async def test_car_with_window_and_sunroof_control_is_detected(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car_with_locks(LOCKS_WITH_WINDOWS)))

    await vehicle.async_load_car_information()

    assert vehicle.supports_window_control is True
    assert vehicle.supports_sunroof_control is True


@pytest.mark.asyncio
async def test_window_and_sunroof_support_is_unknown_without_a_locks_block(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 4")))

    await vehicle.async_load_car_information()

    assert vehicle.supports_window_control is None
    assert vehicle.supports_sunroof_control is None
    assert vehicle.supports_tailgate_control is None


# What a Polestar 4 reports: consumption since the last trip but not overall or since charge, no target
# charge level presets, one parking climate timer and no rear seat settings.
CHARGING_NO_PRESETS = encode_message(8, encode({"settings": (1, "bool"), "min": (2, "int32")}, {"settings": True, "min": 50}))
CLIMATE_ONE_TIMER = encode({"front": (8, "bool")}, {"front": True}) + encode_message(
    13, encode({"repeated": (2, "bool"), "max": (7, "int32")}, {"repeated": True, "max": 1})
)
LAST_TRIP_ONLY = encode({"last_trip": (48, "bool")}, {"last_trip": True})


def _capable_car(*, flat: bytes = b"", charging: bytes | None = None, climate: bytes | None = None) -> bytes:
    car = encode(CAR_SCHEMA, {"vin": "VIN0000000000001", "name": "Polestar 4"}) + flat
    if charging is not None:
        car += encode_message(35, charging)
    if climate is not None:
        car += encode_message(37, climate)
    return encode_message(1, car) + encode(MY_CAR_SCHEMA, {"owner": True})


@pytest.mark.asyncio
async def test_capabilities_of_a_polestar_4_are_read(monkeypatch):
    response = _response(_capable_car(flat=LAST_TRIP_ONLY, charging=CHARGING_NO_PRESETS, climate=CLIMATE_ONE_TIMER))
    vehicle = _vehicle(monkeypatch, response)

    await vehicle.async_load_car_information()

    assert vehicle.reports_avg_consumption is False
    assert vehicle.reports_avg_consumption_auto is True
    assert vehicle.reports_avg_consumption_since_charge is False
    assert vehicle.supports_target_soc_presets is False
    assert vehicle.supports_rear_seat_heating is False
    assert vehicle.max_climate_timers == 1


@pytest.mark.asyncio
async def test_a_car_that_supports_everything_is_detected(monkeypatch):
    everything = encode({"a": (20, "bool"), "b": (48, "bool"), "c": (49, "bool")}, {"a": True, "b": True, "c": True})
    charging = encode_message(8, encode({"presets": (3, "bool")}, {"presets": True}))
    climate = encode({"rear": (9, "bool")}, {"rear": True}) + encode_message(13, encode({"max": (7, "int32")}, {"max": 3}))
    vehicle = _vehicle(monkeypatch, _response(_capable_car(flat=everything, charging=charging, climate=climate)))

    await vehicle.async_load_car_information()

    assert vehicle.reports_avg_consumption is True
    assert vehicle.reports_avg_consumption_since_charge is True
    assert vehicle.supports_target_soc_presets is True
    assert vehicle.supports_rear_seat_heating is True
    assert vehicle.max_climate_timers == 3


@pytest.mark.asyncio
async def test_climate_timer_limit_is_zero_when_the_car_reports_no_timers(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_capable_car(climate=encode({"front": (8, "bool")}, {"front": True}))))

    await vehicle.async_load_car_information()

    assert vehicle.max_climate_timers == 0
    assert vehicle.supports_rear_seat_heating is False


@pytest.mark.asyncio
async def test_target_charge_presets_unknown_without_a_settings_block(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=encode({"max": (16, "int32")}, {"max": 4}))))

    await vehicle.async_load_car_information()

    assert vehicle.supports_target_soc_presets is None
    assert vehicle.target_soc_min is None


@pytest.mark.asyncio
async def test_the_cars_lowest_target_charge_level_is_read(monkeypatch):
    # A Polestar 2 reports 40 % in its car record (28 Nov 2026 dump).
    charging = encode_message(8, encode({"min": (2, "int32"), "presets": (3, "bool")}, {"min": 40, "presets": True}))
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=charging)))

    await vehicle.async_load_car_information()

    assert vehicle.target_soc_min == 40
    assert vehicle.supports_target_soc_presets is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("charging", "expected"),
    [
        # A Polestar 2 with a Plug & Charge contract: its record carries a PCID (28 Nov 2026 dump).
        (encode({"pcid": (20, "string")}, {"pcid": "DEMOPCID0000000000"}), True),
        (encode({"flag": (29, "bool")}, {"flag": True}), True),
        # An XC40 has neither.
        (encode({"max": (16, "int32")}, {"max": 20}), False),
    ],
)
async def test_plug_and_charge_is_read_from_the_car_record(monkeypatch, charging, expected):
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=charging)))

    await vehicle.async_load_car_information()

    assert vehicle.supports_plug_and_charge is expected
    assert "DEMOPCID" not in repr(vehicle.car_capabilities)  # only in its own attribute, not the generic dump
    assert vehicle.plug_and_charge_pcid == ("DEMOPCID0000000000" if b"DEMOPCID" in charging else None)


@pytest.mark.asyncio
async def test_plug_and_charge_unknown_without_a_charging_block(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_capable_car()))

    await vehicle.async_load_car_information()

    assert vehicle.supports_plug_and_charge is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("low", "high", "expected"),
    [
        (6, 32, (6, 32)),  # Polestar 2 and XC40 in Australia (28 Nov 2026 dumps)
        (6, 48, (6, 48)),  # a North American car
        (0, 0, (None, None)),  # not reported
        (32, 6, (None, None)),  # nonsense: keep the defaults
    ],
)
async def test_charge_current_range_is_read_from_the_car_record(monkeypatch, low, high, expected):
    amps = encode({"min": (3, "int32"), "max": (4, "int32")}, {"min": low, "max": high})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=encode_message(9, amps))))

    await vehicle.async_load_car_information()

    assert (vehicle.amp_limit_min, vehicle.amp_limit_max) == expected


@pytest.mark.asyncio
async def test_no_lowest_target_charge_level_when_the_car_reports_zero(monkeypatch):
    charging = encode_message(8, encode({"presets": (3, "bool")}, {"presets": True}))
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=charging)))

    await vehicle.async_load_car_information()

    assert vehicle.target_soc_min is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("honk_type", "honk", "flash", "both"),
    [(3, True, True, True), (2, True, True, True), (4, False, True, False), (5, True, False, False), (1, False, False, False)],
)
async def test_honk_and_flash_support_comes_from_the_car(monkeypatch, honk_type, honk, flash, both):
    extra = encode_int32(16, honk_type)
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 2", extra=extra)))

    await vehicle.async_load_car_information()

    assert (vehicle.supports_honk, vehicle.supports_flash, vehicle.supports_honk_and_flash) == (honk, flash, both)


@pytest.mark.asyncio
async def test_honk_type_not_sent_means_unknown_not_unsupported(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 2")))

    await vehicle.async_load_car_information()

    assert vehicle.supports_honk is None and vehicle.supports_flash is None and vehicle.supports_honk_and_flash is None


@pytest.mark.asyncio
async def test_light_warnings_flag_follows_the_packed_list(monkeypatch):
    with_lights = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "P", extra=encode_packed_varints(73, [1, 2, 3]))))
    await with_lights.async_load_car_information()
    without = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "P")))
    await without.async_load_car_information()

    assert with_lights.reports_light_warnings is True
    assert without.reports_light_warnings is False


@pytest.mark.asyncio
async def test_other_capability_flags_are_kept_for_diagnostics(monkeypatch):
    extra = encode_int32(26, 1) + encode_int32(33, 1) + encode_int32(57, 1)
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "P", extra=extra)))

    await vehicle.async_load_car_information()

    caps = vehicle.car_capabilities
    assert caps["supports_driving_journal"] and caps["supports_remote_ota_install_schedule"] and caps["supports_full_ota_updates"]
    assert "supports_update_status" not in caps


@pytest.mark.asyncio
@pytest.mark.parametrize(("lock_type", "expected"), [(3, True), (2, False), (1, False), (None, None)])
async def test_reduced_alarm_lock_support_comes_from_the_car(monkeypatch, lock_type, expected):
    extra = encode_message(36, encode_int32(1, lock_type) + encode_int32(5, 1)) if lock_type is not None else b""
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 2", extra=extra)))

    await vehicle.async_load_car_information()

    assert vehicle.supports_reduced_alarm_lock is expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("locks", "expected"), [(encode_int32(7, 1), True), (encode_int32(5, 1), False)])
async def test_tailgate_control_support_comes_from_the_car(monkeypatch, locks, expected):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 2", extra=encode_message(36, locks))))

    await vehicle.async_load_car_information()

    assert vehicle.supports_tailgate_control is expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("sent", "expected"), [(1, 1), (3, 3), (0, None)])
async def test_steering_wheel_heat_levels_are_read(monkeypatch, sent, expected):
    climate = encode({"front": (8, "bool"), "levels": (16, "int32")}, {"front": True, "levels": sent})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(climate=climate)))

    await vehicle.async_load_car_information()

    assert vehicle.steering_wheel_heat_levels == expected


@pytest.mark.asyncio
async def test_parking_climate_capabilities_are_kept_for_diagnostics(monkeypatch):
    # Polestar 2-like: no settings flags; a car that allows them sends 8 and 10 as true
    climate = encode(
        {"front": (8, "bool"), "wheel": (10, "bool"), "front_levels": (11, "int32"), "levels": (16, "int32")},
        {"front": True, "wheel": True, "front_levels": 3, "levels": 1},
    )
    vehicle = _vehicle(monkeypatch, _response(_capable_car(climate=climate)))

    await vehicle.async_load_car_information()

    caps = vehicle.parking_climate_capabilities
    assert caps.supports_front_seats_settings is True
    assert caps.supports_steering_wheel_settings is True
    assert caps.supports_rear_seats_settings is False
    assert caps.front_seats_setting_levels == 3
    assert caps.steering_wheel_setting_levels == 1


@pytest.mark.asyncio
async def test_type_code_and_software_install_time_are_read(monkeypatch):
    # An XC40's car record (28 Nov 2026): type code 536, field 92 = {1: seconds} about 47 s after its last OTA.
    flat = encode(
        {"code": (5, "string")}, {"code": "536"}
    ) + encode_message(92, encode_int32(1, 1791102281))
    vehicle = _vehicle(monkeypatch, _response(_capable_car(flat=flat)))

    await vehicle.async_load_car_information()

    assert vehicle.vehicle_type_code == "536"
    assert vehicle.software_installed_at == 1791102281
    assert vehicle.car_record is not None


@pytest.mark.asyncio
async def test_charging_inlet_is_read_and_shown_with_the_capabilities(monkeypatch):
    # A Polestar 2 and an XC40 (Nov 2026): charging 43 = 3 (CCS Type 2), 44 = AC, 45 = DC.
    charging = encode({"inlet": (43, "int32"), "ac": (44, "bool"), "dc": (45, "bool")}, {"inlet": 3, "ac": True, "dc": True})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=charging)))

    await vehicle.async_load_car_information()

    caps = vehicle.car_capabilities["charging"]
    assert caps["electric_inlet_type"] == "ccs_type_2"
    assert caps["supports_ac_charging"] is True and caps["supports_dc_charging"] is True


@pytest.mark.asyncio
async def test_an_unknown_inlet_type_is_left_out(monkeypatch):
    charging = encode({"inlet": (43, "int32")}, {"inlet": 42})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=charging)))

    await vehicle.async_load_car_information()

    assert "electric_inlet_type" not in vehicle.car_capabilities.get("charging", {})


@pytest.mark.asyncio
async def test_average_consumption_bug_flag_is_read(monkeypatch):
    restricted = encode({"version": (6, "string"), "bug": (12, "bool")}, {"version": "5.1.9", "bug": True})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(flat=encode_message(74, restricted))))

    await vehicle.async_load_car_information()

    assert vehicle.avg_consumption_bug is True


@pytest.mark.asyncio
async def test_average_consumption_is_not_flagged_by_default(monkeypatch):
    # The Polestar 2's restricted message on 5.1.9 (Nov 2026) holds only the software version.
    restricted = encode({"version": (6, "string")}, {"version": "5.1.9"})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(flat=encode_message(74, restricted))))

    await vehicle.async_load_car_information()

    assert vehicle.avg_consumption_bug is False


@pytest.mark.asyncio
async def test_no_install_time_before_a_cars_first_ota(monkeypatch):
    vehicle = _vehicle(monkeypatch, _response(_capable_car()))

    await vehicle.async_load_car_information()

    assert vehicle.software_installed_at is None


@pytest.mark.asyncio
async def test_fields_nothing_names_are_kept_for_diagnostics(monkeypatch):
    from polestar_api.wire import unknown_fields

    # 43 and 44 were unnamed until the Volvo Cars iOS app 7.7.0; 46 and 47 still are.
    charging = encode({"a": (46, "int32"), "b": (47, "int32"), "max": (16, "int32")}, {"a": 3, "b": 1, "max": 20})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(charging=charging)))

    await vehicle.async_load_car_information()

    assert unknown_fields(vehicle.car_record.car.charging) == {"unknown_46": 3, "unknown_47": 1}
    assert "unknown_46" not in repr(vehicle.car_capabilities)  # the Vehicle info attributes stay as they were


@pytest.mark.asyncio
async def test_climate_timer_capabilities_are_read(monkeypatch):
    # A Polestar 2 (Dec 2026): 8 timers, repeated (2) and one-off (8) weekday timers, timer settings (5) unset.
    timers = encode({"repeated": (2, "bool"), "max": (7, "int32"), "one_off": (8, "bool")},
                    {"repeated": True, "max": 8, "one_off": True})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(climate=encode_message(13, timers))))

    await vehicle.async_load_car_information()

    assert vehicle.max_climate_timers == 8
    assert vehicle.supports_repeated_climate_timers is True
    assert vehicle.supports_one_off_climate_timers is True
    assert vehicle.supports_climate_timer_settings is False

    settings = encode({"settings": (5, "bool"), "max": (7, "int32")}, {"settings": True, "max": 2})
    vehicle = _vehicle(monkeypatch, _response(_capable_car(climate=encode_message(13, settings))))
    await vehicle.async_load_car_information()
    assert vehicle.supports_climate_timer_settings is True
    assert vehicle.supports_repeated_climate_timers is False


def test_charging_capabilities_name_the_battery_preconditioning_fields():
    from polestar_api.models.car_information import ChargingCapabilities

    def varint(n: int) -> bytes:
        out = bytearray()
        while True:
            byte = n & 0x7F
            n >>= 7
            out.append(byte | (0x80 if n else 0))
            if not n:
                return bytes(out)

    duration = bytes([0x08]) + varint(1800)  # Duration{seconds: 1800}
    data = (
        varint(36 << 3) + varint(1)  # supports_automatic_fast_charging_battery_preconditioning
        + varint(37 << 3) + varint(1)  # supports_remote_manual_fast_charging_battery_preconditioning
        + varint(41 << 3 | 2) + varint(len(duration)) + duration
    )
    charging = ChargingCapabilities.from_bytes(data)

    assert charging.supports_automatic_fast_charging_battery_preconditioning is True
    assert charging.supports_remote_manual_fast_charging_battery_preconditioning is True
    assert charging.remote_manual_fast_charging_battery_preconditioning_duration.seconds == 1800
    assert ChargingCapabilities().supports_remote_manual_fast_charging_battery_preconditioning is False


def test_car_record_names_the_capability_flags_the_volvo_gateway_shows():
    from polestar_api.models.car_information import CarDetails, Brand, ChargeTimerType, ChargingCapabilities

    charging = ChargingCapabilities.from_bytes(bytes([15 << 3, 1, 10 << 3, 3]))  # supports_charge_now, charge_timer_type 3
    assert charging.supports_charge_now is True
    assert charging.charge_timer_type == ChargeTimerType.LOCATION_BASED

    inner = bytes([1 << 3, 1])  # Notification.supports_unlocked_reminder
    details = CarDetails.from_bytes(bytes([2 << 3, 2, (51 << 3 | 2) & 0x7F | 0x80, (51 << 3 | 2) >> 7, len(inner)]) + inner)
    assert details.brand == Brand.POLESTAR
    assert details.notification.supports_unlocked_reminder is True
    assert CarDetails().notification is None


def test_the_diagnostics_hide_the_identifying_car_record_fields():
    import importlib.util, pathlib, re

    source = (pathlib.Path(__file__).parents[1] / "custom_components/polestar/diagnostics.py").read_text()
    for name in ("battery_pack_serial_number", "grid_operator_inverter_number"):
        assert re.search(rf'^\s+"{name}",$', source, re.M)
    assert '"visual_id"' not in source  # the car's build, kept on purpose


@pytest.mark.asyncio
async def test_end_ownership_actions_are_named(monkeypatch):
    # A 2026 Polestar 2 (21 Dec 2026): field 55 = 01 03 02 06. A number the app doesn't name is kept.
    from polestar_api.models.car_information import CarDetails, end_ownership_action_names

    packed = bytes([(55 << 3 | 2) & 0x7F | 0x80, (55 << 3 | 2) >> 7, 5, 1, 3, 2, 6, 42])
    assert end_ownership_action_names(CarDetails.from_bytes(packed).end_ownership_actions) == [
        "REMOVE_APP_ACCESS", "REVOKE_INTERNET_AGREEMENT", "REMOTE_FACTORY_RESET", "REVOKES_DIGITAL_KEYS", "42",
    ]
    vehicle = _vehicle(monkeypatch, _response(_capable_car(flat=packed)))
    await vehicle.async_load_car_information()
    assert vehicle.car_capabilities["end_ownership_actions"] == [
        "remove_app_access", "revoke_internet_agreement", "remote_factory_reset", "revokes_digital_keys", "42",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(("charging", "expected"), [(encode({"remote": (37, "bool")}, {"remote": True}), True), (b"", False)])
async def test_manual_battery_preconditioning_follows_the_car_record(monkeypatch, charging, expected):
    vehicle = _vehicle(monkeypatch, _response(_my_car("VIN0000000000001", "Polestar 3", charging=charging)))

    await vehicle.async_load_car_information()

    assert vehicle.supports_manual_battery_preconditioning is expected
