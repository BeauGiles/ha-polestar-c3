"""Car information — model name, model year, market and registration from the MyCars service."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Annotated

from ..wire import Float32, ProtoMessage
from .common import Duration, Timestamp


class EngineType(IntEnum):
    """C3 EngineType (what the car is powered by)."""
    UNSPECIFIED = 0
    ELECTRIC = 1
    DIESEL = 2
    PETROL = 3
    PETROL_HYBRID = 4
    DIESEL_HYBRID = 5


class DrivetrainType(IntEnum):
    UNSPECIFIED = 0
    AWD = 1
    RWD = 2
    FWD = 3


class RemoteHonkFlashType(IntEnum):
    """What the car can do with the horn and lights from the app."""
    UNSPECIFIED = 0
    NONE = 1
    HONK_AND_FLASH = 2
    HONK_AND_OR_FLASH = 3
    FLASH = 4
    HONK = 5

    @property
    def can_honk(self) -> bool | None:
        """True or False when the car says; None when it does not say."""
        if self is RemoteHonkFlashType.UNSPECIFIED:
            return None
        return self in (self.HONK_AND_FLASH, self.HONK_AND_OR_FLASH, self.HONK)

    @property
    def can_flash(self) -> bool | None:
        if self is RemoteHonkFlashType.UNSPECIFIED:
            return None
        return self in (self.HONK_AND_FLASH, self.HONK_AND_OR_FLASH, self.FLASH)

    @property
    def can_honk_and_flash(self) -> bool | None:
        if self is RemoteHonkFlashType.UNSPECIFIED:
            return None
        return self in (self.HONK_AND_FLASH, self.HONK_AND_OR_FLASH)


class RemoteLockType(IntEnum):
    """The strongest remote lock the car offers."""
    UNSPECIFIED = 0
    NONE = 1
    LOCK = 2
    LOCK_REDUCED_GUARD = 3


class DigitalKeyType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    POLESTAR_1 = 2
    POLESTAR_2 = 3
    CCC = 4


class ElectricInletDcLocation(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    LEFT = 2
    RIGHT = 3


class ElectricInletType(IntEnum):
    """The car's charging inlet (named in the Volvo Cars iOS app 7.7.0). A Polestar 2 and an XC40 in Australia send
    CCS_TYPE_2 (Nov 2026)."""

    UNSPECIFIED = 0
    NONE = 1
    CCS_TYPE_1 = 2
    CCS_TYPE_2 = 3
    GB_T_AC_AND_DC = 4
    CHADEMO_AND_TYPE_1 = 5
    NACS = 6
    TYPE_1 = 7
    TYPE_2 = 8
    GB_T_AC = 9


class EndOwnershipAction(IntEnum):
    """What the app offers to do when the car changes hands (car record field 55), as the Volvo Cars app names them."""

    UNSPECIFIED = 0
    REMOVE_APP_ACCESS = 1
    REMOTE_FACTORY_RESET = 2
    REVOKE_INTERNET_AGREEMENT = 3
    RETAIN_SUBSCRIPTION_SERVICES = 4
    DELETE_ACCOUNT_LINKS = 5
    REVOKES_DIGITAL_KEYS = 6
    TERMINATE_PLUG_AND_CHARGE_CONTRACTS = 7


def end_ownership_action_names(packed: bytes) -> list[str]:
    """The packed numbers as names; one the app doesn't name either stays a number."""
    known = {int(action): action.name for action in EndOwnershipAction}
    return [known.get(number, str(number)) for number in packed]


class DriverSide(IntEnum):
    UNSPECIFIED = 0
    LEFT = 1
    RIGHT = 2


class ParkingClimatizationType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    HEATING = 2
    HEATING_AND_COOLING = 3


class ParkingHeatingType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    FUEL = 2
    ELECTRICAL = 3


class InfotainmentType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    MCA_SENSUS = 2
    SPA_CMA_SENSUS = 3
    ANDROID = 4
    GEELY_ANDROID = 5


class InCarAccountLinkingType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    MCA_SENSUS_QR = 2
    SPA_CMA_SENSUS_QR = 3
    SPA_CMA_ANDROID_QR = 4
    SPA2_ANDROID_LOGIN = 5
    SPA2_ANDROID_QR = 6
    GEELY_ANDROID_QR = 7
    ZEEKR_ANDROID_QR = 8
    SPA3_ANDROID_QR = 9


class Brand(IntEnum):
    UNSPECIFIED = 0
    VOLVO = 1
    POLESTAR = 2


class RemoteParkingAssistanceType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    FULL = 2
    STRAIGHT_PARKING_ASSISTANCE_WITH_AUTO_BRAKE = 3


class ExteriorNfcReaderLocation(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    DOOR_HANDLE = 2
    B_PILLAR = 3


class ChargeTimerType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    GLOBAL = 2
    LOCATION_BASED = 3


class RemoteUnlockType(IntEnum):
    UNSPECIFIED = 0
    NONE = 1
    TRUNK = 2
    DIRECT = 3


@dataclass(frozen=True)
class Propulsion(ProtoMessage, schema={
    1: "drivetrain_type",
    4: "fuel_tank_volume",
    5: "battery_capacity_kwh",
    6: "engine_type",
}):
    """Powertrain of the car. A car with no fuel tank volume has no tank."""

    drivetrain_type: DrivetrainType = DrivetrainType.UNSPECIFIED
    fuel_tank_volume: int = 0
    battery_capacity_kwh: Annotated[float, Float32] = 0.0
    engine_type: EngineType = EngineType.UNSPECIFIED


@dataclass(frozen=True)
class DigitalKey(ProtoMessage, schema={1: "type"}):
    type: DigitalKeyType = DigitalKeyType.UNSPECIFIED


@dataclass(frozen=True)
class BidirectionalChargingTransferLimitSettings(ProtoMessage, schema={
    1: "supports_transfer_limit_settings",
    2: "percentage_min_limit",
    3: "percentage_max_limit",
}):
    supports_transfer_limit_settings: bool = False
    percentage_min_limit: int = 0
    percentage_max_limit: int = 0


@dataclass(frozen=True)
class BidirectionalCharging(ProtoMessage, schema={
    1: "supports_ac",
    2: "supports_dc",
    3: "grid_operator_inverter_number",
    4: "transfer_limit_settings",
}):
    supports_ac: bool = False
    supports_dc: bool = False
    grid_operator_inverter_number: str = ""
    transfer_limit_settings: BidirectionalChargingTransferLimitSettings | None = None


@dataclass(frozen=True)
class ParkingClimatizationCompartmentTemperatureSettings(ProtoMessage, schema={
    1: "supports_compartment_temperature_settings",
    2: "max_limit",
    3: "min_limit",
}):
    supports_compartment_temperature_settings: bool = False
    max_limit: int = 0
    min_limit: int = 0


@dataclass(frozen=True)
class Infotainment(ProtoMessage, schema={
    6: "type",
    9: "supports_safety_coach",
}):
    type: InfotainmentType = InfotainmentType.UNSPECIFIED
    supports_safety_coach: bool = False


@dataclass(frozen=True)
class AccountLinking(ProtoMessage, schema={
    1: "supports_account_linking",
    2: "in_car_account_linking_type",
}):
    supports_account_linking: bool = False
    in_car_account_linking_type: InCarAccountLinkingType = InCarAccountLinkingType.UNSPECIFIED


@dataclass(frozen=True)
class Notification(ProtoMessage, schema={
    1: "supports_unlocked_reminder",
    2: "supports_windows_left_open_reminder",
    3: "supports_charging_completed",
    4: "supports_charging_interrupted",
    5: "supports_charging_plug_in_reminder",
    6: "supports_climate_interrupted",
    7: "supports_climate_warning",
    8: "supports_engine_remote_start_interrupted",
    9: "supports_theft_notification",
    10: "supports_occupant_presence_reminder",
    11: "supports_climate_error_not_started",
    12: "supports_battery_thermal_event_warning",
    13: "supports_cold_battery_while_parked_warning",
    14: "supports_critical_low_charge_level_warning",
}):
    supports_unlocked_reminder: bool = False
    supports_windows_left_open_reminder: bool = False
    supports_charging_completed: bool = False
    supports_charging_interrupted: bool = False
    supports_charging_plug_in_reminder: bool = False
    supports_climate_interrupted: bool = False
    supports_climate_warning: bool = False
    supports_engine_remote_start_interrupted: bool = False
    supports_theft_notification: bool = False
    supports_occupant_presence_reminder: bool = False
    supports_climate_error_not_started: bool = False
    supports_battery_thermal_event_warning: bool = False
    supports_cold_battery_while_parked_warning: bool = False
    supports_critical_low_charge_level_warning: bool = False


@dataclass(frozen=True)
class Trips(ProtoMessage, schema={
    1: "reports_electric_consumption",
    2: "reports_electric_regeneration",
    3: "reports_fuel_consumption",
}):
    reports_electric_consumption: bool = False
    reports_electric_regeneration: bool = False
    reports_fuel_consumption: bool = False


@dataclass(frozen=True)
class Restricted(ProtoMessage, schema={
    5: "has_tyre_pressure_id_bug",
    6: "consumer_software_version",
    12: "has_reports_avg_electric_consumption_bug",
}):
    """Known faults of the car's software version. Volvo sets them per car."""

    has_tyre_pressure_id_bug: bool = False
    consumer_software_version: str = ""
    # Average electric consumption is wrong on this software (Volvo Cars iOS app 7.7.0 shows it as unavailable).
    has_reports_avg_electric_consumption_bug: bool = False


@dataclass(frozen=True)
class TargetChargeLevelSettings(ProtoMessage, schema={
    2: "percentage_min_limit",
    3: "supports_target_charge_level_presets",
    1: "supports_target_charge_level_settings",
    4: "supports_target_charge_level_preset_longdrive",
    5: "target_charge_level_preset_daily_level",
    6: "supports_target_charge_level_preset_daily",
}):
    """The lowest target charge level the car accepts, and whether the app offers the daily / long drive presets."""

    percentage_min_limit: int = 0
    supports_target_charge_level_presets: bool = False
    supports_target_charge_level_settings: bool = False
    supports_target_charge_level_preset_longdrive: bool = False
    target_charge_level_preset_daily_level: int = 0
    supports_target_charge_level_preset_daily: bool = False


@dataclass(frozen=True)
class AmperageLimitSettings(ProtoMessage, schema={3: "min_limit", 4: "max_limit"}):
    """The charge current range the car accepts (6–32 A on an Australian Polestar 2; higher in North America)."""

    min_limit: int = 0
    max_limit: int = 0


@dataclass(frozen=True)
class ChargingCapabilities(ProtoMessage, schema={
    2: "electric_inlet_dc_location",
    8: "target_charge_level_settings",
    9: "amperage_limit_settings",
    16: "max_number_of_locations",
    20: "plug_and_charge_pcid",
    29: "supports_plug_and_charge",
    36: "supports_automatic_fast_charging_battery_preconditioning",
    37: "supports_remote_manual_fast_charging_battery_preconditioning",
    41: "remote_manual_fast_charging_battery_preconditioning_duration",
    1: "supports_charging_functions",
    3: "battery_pack_serial_number",
    4: "supports_battery_optimised_charging",
    5: "reports_charge_level_while_charging",
    7: "reports_electric_range",
    10: "charge_timer_type",
    11: "supports_global_charge_timer",
    12: "supports_charge_locations_charge_timer",
    13: "max_number_of_timers_per_location",
    14: "supports_charge_locations_charge_timer_weekdays_selection",
    15: "supports_charge_now",
    17: "supports_charge_locations_departure_time",
    18: "charging_max_number_of_departure_times_per_location",
    22: "supports_battery_passport",
    23: "supports_charge_locations_departure_time_weekdays_selection",
    25: "charge_locations_min_charge_level_max_limit",
    27: "supports_charge_locations_departure_time_min_charge_level_setting",
    28: "supports_charge_locations_charge_timer_min_charge_level_setting",
    30: "supports_plug_and_charge_remote_toggle",
    31: "supports_vector_based_charging",
    32: "vector_based_charging_max_number_of_elements",
    40: "bidirectional_charging",
    43: "electric_inlet_type",
    44: "supports_ac_charging",
    45: "supports_dc_charging",
}):
    """What the car supports for charging.

    A car that returns no location limit, or 0, has no saved charge locations (Polestar
    answers those requests with "Validation failed").
    """

    # Which side the DC (fast charging) inlet is on: left on a Polestar 2 and an XC40.
    electric_inlet_dc_location: ElectricInletDcLocation = ElectricInletDcLocation.UNSPECIFIED
    target_charge_level_settings: TargetChargeLevelSettings | None = None
    amperage_limit_settings: AmperageLimitSettings | None = None
    max_number_of_locations: int = 0
    # Plug & Charge contract certificate ID: only a car set up for Plug & Charge has one.
    plug_and_charge_pcid: str = ""
    supports_plug_and_charge: bool = False
    # Battery preconditioning for fast charging. Automatic is the climate timer's setting; the app shows its
    # manual Start button only when the remote flag is set (the car record decides, not the model).
    supports_automatic_fast_charging_battery_preconditioning: bool = False
    supports_remote_manual_fast_charging_battery_preconditioning: bool = False
    remote_manual_fast_charging_battery_preconditioning_duration: Duration | None = None
    supports_charging_functions: bool = False
    battery_pack_serial_number: str = ""
    supports_battery_optimised_charging: bool = False
    reports_charge_level_while_charging: bool = False
    reports_electric_range: bool = False
    charge_timer_type: ChargeTimerType = ChargeTimerType.UNSPECIFIED
    supports_global_charge_timer: bool = False
    supports_charge_locations_charge_timer: bool = False
    max_number_of_timers_per_location: int = 0
    supports_charge_locations_charge_timer_weekdays_selection: bool = False
    supports_charge_now: bool = False
    supports_charge_locations_departure_time: bool = False
    charging_max_number_of_departure_times_per_location: int = 0
    supports_battery_passport: bool = False
    supports_charge_locations_departure_time_weekdays_selection: bool = False
    charge_locations_min_charge_level_max_limit: int = 0
    supports_charge_locations_departure_time_min_charge_level_setting: bool = False
    supports_charge_locations_charge_timer_min_charge_level_setting: bool = False
    supports_plug_and_charge_remote_toggle: bool = False
    supports_vector_based_charging: bool = False
    vector_based_charging_max_number_of_elements: int = 0
    bidirectional_charging: BidirectionalCharging | None = None
    # Named in the Volvo Cars iOS app 7.7.0. A Polestar 2 and an XC40 send CCS Type 2, AC and DC (Nov 2026).
    electric_inlet_type: ElectricInletType = ElectricInletType.UNSPECIFIED
    supports_ac_charging: bool = False
    supports_dc_charging: bool = False


@dataclass(frozen=True)
class ParkingClimatizationTimers(ProtoMessage, schema={
    1: "supports_date_timers",
    2: "supports_repeated_weekday_timers",
    3: "supports_24h_timers",
    5: "supports_timer_settings",
    7: "max_number",
    8: "supports_unrepeated_weekday_timers",
}):
    """Which parking climate timers the car takes (mdapi ParkingClimatizationTimers, from the Volvo app's proto).

    A Polestar 2 and an XC40 (Dec 2026): 8 timers, repeated and one-off weekday timers, no date or 24 h timers and
    no timer settings (temperature, seat heating), matching the Volvo car record's camelCase flags.
    """

    supports_date_timers: bool = False
    supports_repeated_weekday_timers: bool = False
    supports_24h_timers: bool = False
    supports_timer_settings: bool = False
    max_number: int = 0
    supports_unrepeated_weekday_timers: bool = False


@dataclass(frozen=True)
class ParkingClimatizationCapabilities(ProtoMessage, schema={
    1: "type",
    2: "heating_type",
    3: "max_runtime",
    8: "supports_front_seats_settings",
    9: "supports_rear_seats_settings",
    10: "supports_steering_wheel_settings",
    11: "front_seats_setting_levels",
    13: "timers",
    15: "rear_seats_setting_levels",
    16: "steering_wheel_setting_levels",
    4: "has_limited_cooling_on_direct_start_when_unplugged",
    6: "compartment_temperature_settings",
    7: "supports_direct_start_settings",
    12: "supports_front_seats_and_steering_wheel_automatic",
    14: "supports_front_seats_ventilation_settings",
}):
    """What the car lets the app set for parking climate (mdapi ParkingClimatization).

    The supports_* flags say whether each setting can be changed remotely; the *_levels fields
    give the number of heat levels besides off (0 when the car does not send it). Field 16 was
    found by ericyew; the rest come from the Volvo app's proto.
    """

    type: ParkingClimatizationType = ParkingClimatizationType.UNSPECIFIED
    heating_type: ParkingHeatingType = ParkingHeatingType.UNSPECIFIED
    # Longest climate run in minutes: 30 on a Polestar 2 and an XC40 (28 Nov 2026). 0 when the car doesn't say.
    max_runtime: int = 0
    supports_front_seats_settings: bool = False
    supports_rear_seats_settings: bool = False
    supports_steering_wheel_settings: bool = False
    front_seats_setting_levels: int = 0
    timers: ParkingClimatizationTimers | None = None
    rear_seats_setting_levels: int = 0
    steering_wheel_setting_levels: int = 0
    has_limited_cooling_on_direct_start_when_unplugged: bool = False
    compartment_temperature_settings: ParkingClimatizationCompartmentTemperatureSettings | None = None
    supports_direct_start_settings: bool = False
    supports_front_seats_and_steering_wheel_automatic: bool = False
    supports_front_seats_ventilation_settings: bool = False


@dataclass(frozen=True)
class LocksCapabilities(ProtoMessage, schema={
    1: "lock_type",
    5: "supports_window_control",
    6: "supports_sunroof_control",
    7: "supports_trunk_control",
    8: "reports_key_fob_battery_level",
    9: "remote_lock_unlock_requires_wakeup",
    10: "supports_trunk_unlock",
    2: "unlock_type",
    3: "unlock_duration_seconds",
}):
    """What the car supports for locks, windows and roof. A feature the car does not send is not supported."""

    lock_type: RemoteLockType = RemoteLockType.UNSPECIFIED
    supports_window_control: bool = False
    supports_sunroof_control: bool = False
    supports_trunk_control: bool = False
    reports_key_fob_battery_level: bool = False
    remote_lock_unlock_requires_wakeup: bool = False
    supports_trunk_unlock: bool = False
    unlock_type: RemoteUnlockType = RemoteUnlockType.UNSPECIFIED
    unlock_duration_seconds: int = 0

    @property
    def supports_reduced_alarm_lock(self) -> bool | None:
        """True or False when the car says which lock it offers; None when it does not say."""
        if self.lock_type is RemoteLockType.UNSPECIFIED:
            return None
        return self.lock_type is RemoteLockType.LOCK_REDUCED_GUARD


@dataclass(frozen=True)
class AirPurificationCapabilities(ProtoMessage, schema={
    1: "supports_remote_start",
    2: "supports_internal_measurement",
    3: "supports_external_measurement",
    7: "supports_fixed_runtime",
    8: "fixed_runtime_minutes",
}):
    """What the car can do for air purification. Cars without the feature (a Polestar 2 without the
    Plus pack) do not send this message at all."""

    supports_remote_start: bool = False
    supports_internal_measurement: bool = False
    supports_external_measurement: bool = False
    supports_fixed_runtime: bool = False
    fixed_runtime_minutes: int = 0

    @property
    def any_supported(self) -> bool:
        return self.supports_remote_start or self.supports_internal_measurement or self.supports_external_measurement


@dataclass(frozen=True)
class CarDetails(ProtoMessage, schema={
    1: "vin",
    5: "vehicle_type_code",
    6: "vehicle_type_name",
    7: "model_year",
    9: "consumer_software_version",
    10: "market",
    16: "honk_flash_type",
    20: "reports_avg_electric_consumption",
    23: "reports_tyre_pressure_warning",
    26: "supports_driving_journal",
    27: "supports_engine_start",
    29: "supports_stolen_vehicle_tracking",
    32: "supports_update_status",
    33: "supports_remote_ota_install_schedule",
    57: "supports_full_ota_updates",
    73: "reports_light_warnings",
    34: "air_purification",
    35: "charging",
    36: "locks",
    37: "parking_climatization",
    39: "digital_key",
    40: "propulsion",
    43: "num_doors",
    70: "has_performance_software_upgrade",
    48: "reports_avg_electric_consumption_last_trip",
    49: "reports_avg_electric_consumption_last_charge",
    50: "reports_tyre_pressure_in_kpa",
    87: "reports_service_warning",
    44: "gross_vehicle_weight_rating",
    46: "driver_side",
    86: "supports_pilot_assist",
    92: "software_installed_at",
    2: "brand",
    17: "parking_assistance_type",
    21: "reports_avg_fuel_consumption",
    22: "reports_avg_speed",
    24: "reports_fuel_range",
    38: "account_linking",
    42: "infotainment",
    45: "is_co_dev",
    47: "visual_id",
    51: "notification",
    52: "reports_avg_fuel_consumption_last_trip",
    53: "reports_avg_speed_last_trip",
    55: "end_ownership_actions",
    60: "supports_send_navigation_destination",
    61: "supports_navigated_pilot_assist",
    62: "supports_cloud_based_ota_download_consent",
    63: "trips",
    66: "supports_remote_internet_activation",
    68: "exterior_nfc_reader_location",
    74: "restricted",
    78: "has_hugin_core_electrical_architecture",
    79: "supports_device_pairing",
}):
    """Identity of a car. ``vehicle_type_name`` is the model name, e.g. ``Polestar 4``."""

    vin: str = ""
    vehicle_type_code: str = ""
    vehicle_type_name: str = ""
    model_year: str = ""
    consumer_software_version: str = ""
    market: str = ""
    reports_avg_electric_consumption: bool = False
    reports_avg_electric_consumption_last_trip: bool = False
    reports_avg_electric_consumption_last_charge: bool = False
    air_purification: AirPurificationCapabilities | None = None
    charging: ChargingCapabilities | None = None
    locks: LocksCapabilities | None = None
    parking_climatization: ParkingClimatizationCapabilities | None = None
    supports_engine_start: bool = False
    digital_key: DigitalKey | None = None
    propulsion: Propulsion | None = None
    num_doors: int = 0
    has_performance_software_upgrade: bool = False
    reports_tyre_pressure_warning: bool = False
    reports_tyre_pressure_in_kpa: bool = False
    reports_service_warning: bool = False
    honk_flash_type: RemoteHonkFlashType = RemoteHonkFlashType.UNSPECIFIED
    supports_driving_journal: bool = False
    supports_stolen_vehicle_tracking: bool = False
    supports_update_status: bool = False
    supports_remote_ota_install_schedule: bool = False
    supports_full_ota_updates: bool = False
    # The light types the car can warn about, packed as C3 enum numbers. Only "is it empty" matters here.
    reports_light_warnings: bytes = b""
    # car_software_updated_at, named in the Volvo Cars iOS app 7.7.0. An XC40 sends it about 47 s after its last OTA
    # install finished (28 Nov 2026). A Polestar 2 that has never had an OTA doesn't send it.
    software_installed_at: Timestamp | None = None
    gross_vehicle_weight_rating: Annotated[float, Float32] = 0.0  # kg: 2600 on a Polestar 2, 2650 on an XC40
    driver_side: DriverSide = DriverSide.UNSPECIFIED
    supports_pilot_assist: bool = False
    brand: Brand = Brand.UNSPECIFIED
    parking_assistance_type: RemoteParkingAssistanceType = RemoteParkingAssistanceType.UNSPECIFIED
    reports_avg_fuel_consumption: bool = False
    reports_avg_speed: bool = False
    reports_fuel_range: bool = False
    account_linking: AccountLinking | None = None
    infotainment: Infotainment | None = None
    is_co_dev: bool = False
    visual_id: str = ""
    notification: Notification | None = None
    reports_avg_fuel_consumption_last_trip: bool = False
    reports_avg_speed_last_trip: bool = False
    end_ownership_actions: bytes = b""  # packed EndOwnershipAction numbers
    supports_send_navigation_destination: bool = False
    supports_navigated_pilot_assist: bool = False
    supports_cloud_based_ota_download_consent: bool = False
    trips: Trips | None = None
    supports_remote_internet_activation: bool = False
    exterior_nfc_reader_location: ExteriorNfcReaderLocation = ExteriorNfcReaderLocation.UNSPECIFIED
    restricted: Restricted | None = None
    has_hugin_core_electrical_architecture: bool = False
    supports_device_pairing: bool = False


@dataclass(frozen=True)
class MyCar(ProtoMessage, schema={
    1: "car",
    2: "user_is_linked",
    3: "user_is_owner",
    4: "registration_plate",
}):
    """One car on the account, as returned by ``car_information.CarInformation/GetMyCars``."""

    car: CarDetails | None = None
    user_is_linked: bool = False
    user_is_owner: bool = False
    registration_plate: str = ""
