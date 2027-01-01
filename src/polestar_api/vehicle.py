"""Per-vehicle facade."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING

from .models.availability import Availability
from .naming import model_from_slug
from .models.battery import Battery
from .models.car_information import end_ownership_action_names
from .models.charge_location import ChargeLocation
from .models.chronos_errors import ChargeNowState, ChronosErrors
from .models.consent import PrivacySetting, PrivacySettingDetail, RemoteFunctionDataSharing
from .models.ota import CarSoftwareInfo, Scheduler
from .models.parking_climate_timer import ParkingClimateTimer, ParkingClimateTimerSettings
from .models.precleaning import PreCleaningInfo
from .models.charging import (
    AmpLimitResponse,
    BatteryChargeTimer,
    ChargeTargetLevelSettingType,
    ChargeTimerResponse,
    TargetSocResponse,
)
from .models.climate import ClimatizationInfo
from .models.climatization import ClimatizationResponse, HeatingIntensity
from .models.common import Location
from .models.connectivity import ConnectivityInfo
from .models.dashboard import DashboardStatus
from .models.exterior import ExteriorStatus
from .models.health import Health
from .models.honkflash import HonkFlashAction, HonkAndFlashResponse
from .models.locks import CarLockResponse, CarUnlockResponse, LockAlarmLevel, LockFeedback, UnlockFeedback, TrunkUnlockResponse
from .models.odometer import OdometerStatus
from .models.wakeup import WakeUpReason, WakeUpResponse
from .models.air_quality import AirQualityReport
from .models.weather import WeatherReport
from .models.tailgate import TailgateControlResponse, TailgateControlType
from .models.window import WindowControlType
from .services.amp_limit import AmpLimitServiceClient
from .services.availability import AvailabilityServiceClient
from .services.battery import BatteryServiceClient
from .services.car_information import CarInformationServiceClient
from .services.charge_location import ChargeLocationServiceClient
from .services.charge_now import ChargeNowServiceClient
from .services.errors import ErrorServiceClient
from .services.charge_timer import ChargeTimerServiceClient
from .services.climate import ClimateServiceClient
from .services.consent import ConsentServiceClient
from .services.dashboard import DashboardServiceClient
from .services.exterior import ExteriorServiceClient
from .services.health import HealthServiceClient
from .services.invocation import InvocationServiceClient
from .services.location import LocationServiceClient
from .services.odometer import OdometerServiceClient
from .services.ota import OtaServiceClient
from .services.parking_climate_timer import ParkingClimateTimerServiceClient
from .services.precleaning import PreCleaningServiceClient
from .services.target_soc import TargetSocServiceClient
from .services.air_quality import AirQualityServiceClient
from .services.weather import WeatherServiceClient

if TYPE_CHECKING:
    from .connection import GrpcConnection
    from .models.car_information import ParkingClimatizationCapabilities


_LOGGER = logging.getLogger(__name__)


# Identifiers left out of the generic capability dump, which ends up in sensor attributes and diagnostics.
# The PCID has its own attribute instead, which diagnostics redact.
_PRIVATE_FIELDS = frozenset({"vin", "plug_and_charge_pcid"})


def _non_default_fields(obj: object) -> dict:
    """Every field of a decoded message that differs from its empty value, as plain data (no VIN or PCID)."""
    from enum import IntEnum

    result: dict = {}
    for name, value in vars(obj).items():
        if name.startswith("_") or name in _PRIVATE_FIELDS:
            continue
        if hasattr(value, "__dict__") and not isinstance(value, IntEnum):
            nested = _non_default_fields(value)
            if nested:
                result[name] = nested
        elif isinstance(value, IntEnum):
            if int(value):
                result[name] = value.name.lower()
        elif name == "end_ownership_actions":
            if value:
                result[name] = [action.lower() for action in end_ownership_action_names(value)]
        elif value not in (None, "", 0, 0.0, False):
            result[name] = value
    return result


class Vehicle:
    """Represents a single Polestar vehicle."""

    def __init__(
        self,
        vin: str,
        connection: GrpcConnection,
        *,
        internal_id: str | None = None,
        registration_no: str | None = None,
        model_year: int | None = None,
        model_name: str | None = None,
        slug: str | None = None,
        pno34: str | None = None,
        structure_week: str | None = None,
        is_primary_driver: bool | None = None,
        is_bst_edition: bool | None = None,
    ) -> None:
        self.vin = vin
        self.internal_id = internal_id
        self.registration_no = registration_no
        self.model_year = model_year
        self.model_name = model_name or model_from_slug(slug)
        self.slug = slug
        self.pno34 = pno34
        self.structure_week = structure_week
        self.is_primary_driver = is_primary_driver
        self.is_bst_edition = is_bst_edition
        # From the app's own queries (None when unavailable)
        self.internet_activation: dict[str, str | None] | None = None
        self.order_specification: dict | None = None
        # The service plan from the app backend (discovery.get_service_plan), or None when there is none.
        self.service_plan: dict | None = None
        # The car's studio pictures by name (discovery.get_car_images), or None when Polestar has none.
        self.car_images: dict[str, str] | None = None
        # From the C3 car-information service
        self.battery_capacity_kwh: float | None = None
        self.engine_type: str | None = None
        # Installed software version from the car record; the OTA service can answer with nothing.
        self.installed_software_version: str | None = None
        self.fuel_tank_volume: int = 0
        self.drivetrain_type: str | None = None
        self.digital_key_type: str | None = None
        self.has_performance_software_upgrade: bool | None = None
        self.supports_engine_start: bool | None = None
        # What the car says it reports. None until the car information has loaded.
        self.reports_tyre_pressure_warning: bool | None = None
        self.reports_tyre_pressure: bool | None = None  # actual pressures (kPa)
        self.reports_service_warning: bool | None = None
        self.supports_air_purification: bool | None = None
        self.supports_honk: bool | None = None
        self.supports_flash: bool | None = None
        self.supports_honk_and_flash: bool | None = None
        self.reports_light_warnings: bool | None = None
        self.car_capabilities: dict = {}
        self.climate_max_runtime_minutes: int | None = None  # 30 on a Polestar 2 and an XC40
        self.supports_charge_locations: bool | None = None
        # The app shows its manual preconditioning button only when the car record says so.
        self.supports_manual_battery_preconditioning: bool | None = None
        # The highest minimum charge level a saved location takes, when the car record gives one.
        self.charge_location_min_soc_max: int | None = None
        self.supports_window_control: bool | None = None
        # Power tailgate open and close (car record, locks field 7); None until the record has been read.
        self.supports_tailgate_control: bool | None = None
        self.supports_sunroof_control: bool | None = None
        self.supports_reduced_alarm_lock: bool | None = None
        self.supports_target_soc_presets: bool | None = None
        # Whether the car is set up for Plug & Charge (it has a contract ID, or says it supports it).
        # None until the car record is read. Read-only: the on/off service answers NOT_FOUND for a Polestar 2.
        self.supports_plug_and_charge: bool | None = None
        # The Plug & Charge contract certificate ID (PCID), as the app shows it. None when the car has none.
        self.plug_and_charge_pcid: str | None = None
        # Charge current range the car accepts, in amps (6–32 in Australia; up to 48 in the US). None when unknown.
        self.amp_limit_min: int | None = None
        self.amp_limit_max: int | None = None
        # Lowest target charge level the car accepts (40 % on a Polestar 2); None when the car doesn't say.
        self.target_soc_min: int | None = None
        self.reports_avg_consumption: bool | None = None
        self.reports_avg_consumption_auto: bool | None = None
        self.reports_avg_consumption_since_charge: bool | None = None
        self.supports_rear_seat_heating: bool | None = None
        self.max_climate_timers: int | None = None
        # From the car record's timer capabilities; None until read (or when the record has none), so allowed.
        self.supports_repeated_climate_timers: bool | None = None
        self.supports_one_off_climate_timers: bool | None = None
        self.supports_climate_timer_settings: bool | None = None
        self.steering_wheel_heat_levels: int | None = None
        # The car's type code from the car record ("534" = Polestar 2, "536" = XC40 / EX40). None until it's read.
        self.vehicle_type_code: str | None = None
        # When the current software was installed (car record field 92, epoch seconds). None when the car doesn't say.
        self.software_installed_at: int | None = None
        # Volvo flags this car's software as reporting a wrong average electric consumption.
        self.avg_consumption_bug: bool = False
        # The whole car record as last read, for diagnostics (the integration redacts identifiers).
        self.car_record: object | None = None
        # The car record's parking climate block as received, for diagnostics.
        self.parking_climate_capabilities: ParkingClimatizationCapabilities | None = None

        self._amp_limit = AmpLimitServiceClient(connection, vin)
        self._availability = AvailabilityServiceClient(connection, vin)
        self._battery = BatteryServiceClient(connection, vin)
        self._car_information = CarInformationServiceClient(connection, vin)
        self._charge_location = ChargeLocationServiceClient(connection, vin)
        self._charge_now = ChargeNowServiceClient(connection, vin)
        self._errors = ErrorServiceClient(connection, vin)
        self._charge_timer = ChargeTimerServiceClient(connection, vin)
        self._climate = ClimateServiceClient(connection, vin)
        self._consent = ConsentServiceClient(connection, vin)
        self._dashboard = DashboardServiceClient(connection, vin)
        self._exterior = ExteriorServiceClient(connection, vin)
        self._health = HealthServiceClient(connection, vin)
        self._invocation = InvocationServiceClient(connection, vin)
        self._location = LocationServiceClient(connection, vin)
        self._odometer = OdometerServiceClient(connection, vin)
        self._ota = OtaServiceClient(connection, vin)
        self._parking_climate_timer = ParkingClimateTimerServiceClient(connection, vin)
        self._precleaning = PreCleaningServiceClient(connection, vin)
        self._target_soc = TargetSocServiceClient(connection, vin)
        self._weather = WeatherServiceClient(connection, vin)
        self._air_quality = AirQualityServiceClient(connection, vin)

    # -- Car information --

    async def async_load_car_information(self) -> None:
        """Fill in the model name, model year and registration when discovery did not provide them.

        The vehicle list can return only the VIN. The car information service still knows the
        model name (for example ``Polestar 4``). Values already set are kept, and a failure
        leaves the vehicle unchanged.
        """
        try:
            my_car = await self._car_information.get_my_car()
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not load car information for the vehicle")
            return
        if my_car is None:
            return
        self.car_record = my_car
        car = my_car.car
        if car is not None and car.charging is not None:
            self.supports_charge_locations = car.charging.max_number_of_locations > 0
            self.supports_manual_battery_preconditioning = bool(
                car.charging.supports_remote_manual_fast_charging_battery_preconditioning
            )
            self.charge_location_min_soc_max = car.charging.charge_locations_min_charge_level_max_limit or None
            self.supports_plug_and_charge = bool(
                car.charging.plug_and_charge_pcid or car.charging.supports_plug_and_charge
            )
            self.plug_and_charge_pcid = car.charging.plug_and_charge_pcid or None
            amps = car.charging.amperage_limit_settings
            if amps is not None and 0 < amps.min_limit < amps.max_limit:
                self.amp_limit_min, self.amp_limit_max = amps.min_limit, amps.max_limit
        if car is not None:
            self.reports_avg_consumption = bool(car.reports_avg_electric_consumption)
            self.reports_avg_consumption_auto = bool(car.reports_avg_electric_consumption_last_trip)
            self.reports_avg_consumption_since_charge = bool(car.reports_avg_electric_consumption_last_charge)
        if car is not None and car.charging is not None and car.charging.target_charge_level_settings is not None:
            settings = car.charging.target_charge_level_settings
            self.supports_target_soc_presets = bool(settings.supports_target_charge_level_presets)
            self.target_soc_min = settings.percentage_min_limit or None
        if car is not None and car.parking_climatization is not None:
            self.parking_climate_capabilities = car.parking_climatization
            self.supports_rear_seat_heating = bool(car.parking_climatization.supports_rear_seats_settings)
            timers = car.parking_climatization.timers
            self.max_climate_timers = timers.max_number if timers is not None else 0
            if timers is not None:
                self.supports_repeated_climate_timers = bool(timers.supports_repeated_weekday_timers)
                self.supports_one_off_climate_timers = bool(timers.supports_unrepeated_weekday_timers)
                self.supports_climate_timer_settings = bool(timers.supports_timer_settings)
            self.climate_max_runtime_minutes = car.parking_climatization.max_runtime or None
            self.steering_wheel_heat_levels = car.parking_climatization.steering_wheel_setting_levels or None
        if car is not None and car.locks is not None:
            self.supports_window_control = bool(car.locks.supports_window_control)
            self.supports_tailgate_control = bool(car.locks.supports_trunk_control)
            self.supports_sunroof_control = bool(car.locks.supports_sunroof_control)
            self.supports_reduced_alarm_lock = car.locks.supports_reduced_alarm_lock
        if car is not None:
            if car.propulsion is not None:
                if car.propulsion.battery_capacity_kwh > 0:
                    self.battery_capacity_kwh = round(car.propulsion.battery_capacity_kwh, 1)
                self.engine_type = car.propulsion.engine_type.name.lower()
                self.fuel_tank_volume = car.propulsion.fuel_tank_volume
                self.drivetrain_type = car.propulsion.drivetrain_type.name.lower()
            if car.digital_key is not None:
                self.digital_key_type = car.digital_key.type.name.lower()
            self.has_performance_software_upgrade = car.has_performance_software_upgrade
            self.supports_engine_start = car.supports_engine_start
            self.reports_tyre_pressure_warning = car.reports_tyre_pressure_warning
            self.reports_tyre_pressure = car.reports_tyre_pressure_in_kpa
            self.reports_service_warning = car.reports_service_warning
            self.supports_air_purification = car.air_purification is not None and car.air_purification.any_supported
            self.supports_honk = car.honk_flash_type.can_honk
            self.supports_flash = car.honk_flash_type.can_flash
            self.supports_honk_and_flash = car.honk_flash_type.can_honk_and_flash
            self.reports_light_warnings = bool(car.reports_light_warnings)
            self.car_capabilities = _non_default_fields(car)
            self.vehicle_type_code = car.vehicle_type_code or None
            installed = car.software_installed_at
            self.software_installed_at = installed.seconds if installed is not None and installed.seconds > 0 else None
            self.installed_software_version = car.consumer_software_version or None
            self.avg_consumption_bug = car.restricted is not None and car.restricted.has_reports_avg_electric_consumption_bug
            self.model_name = self.model_name or car.vehicle_type_name or model_from_slug(self.slug) or None
            if self.model_year is None and car.model_year.isdigit():
                self.model_year = int(car.model_year)
        self.registration_no = self.registration_no or my_car.registration_plate or None

    # -- Battery --

    async def get_battery(self) -> Battery | None:
        """Charge level, range, charging status, power, voltage, and temperatures, or ``None`` if unavailable."""
        return await self._battery.get_latest()

    async def stream_battery(self) -> AsyncIterator[Battery]:
        """Real-time battery status updates."""
        async for status in self._battery.stream():
            yield status

    # -- Exterior --

    async def get_exterior(self) -> ExteriorStatus | None:
        """Door, window, sunroof, hood, tailgate, and alarm status, or ``None`` if unavailable."""
        return await self._exterior.get_latest()

    async def stream_exterior(self) -> AsyncIterator[ExteriorStatus]:
        """Real-time exterior status updates (doors, locks, windows)."""
        async for status in self._exterior.stream():
            yield status

    # -- Location --

    async def get_location(self) -> Location:
        """Last known vehicle position."""
        return await self._location.get_last_known()

    async def get_parked_location(self) -> Location:
        """Last parked vehicle position."""
        return await self._location.get_last_parked()

    async def stream_location(self) -> AsyncIterator[Location]:
        """Live position updates."""
        async for loc in self._location.stream_last_known():
            yield loc

    async def stream_parked_location(self) -> AsyncIterator[Location]:
        """Live parked position updates."""
        async for loc in self._location.stream_last_parked():
            yield loc

    # -- Climate --

    async def get_climate(self) -> ClimatizationInfo | None:
        """Climatization running status, request type, and heat/cool action, or ``None`` if unavailable."""
        return await self._climate.get_latest()

    async def stream_climate(self) -> AsyncIterator[ClimatizationInfo]:
        """Live climatization status updates."""
        async for status in self._climate.stream():
            yield status

    async def start_climate(
        self,
        temperature: float = 0.0,
        front_left_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED,
        front_right_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED,
        rear_left_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED,
        rear_right_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED,
        steering_wheel: HeatingIntensity = HeatingIntensity.UNSPECIFIED,
    ) -> ClimatizationResponse:
        """Start climatization with target temperature and optional seat/steering wheel heating."""
        return await self._invocation.climatization_start(
            temperature=temperature,
            front_left_seat=front_left_seat,
            front_right_seat=front_right_seat,
            rear_left_seat=rear_left_seat,
            rear_right_seat=rear_right_seat,
            steering_wheel=steering_wheel,
        )

    async def stop_climate(self) -> ClimatizationResponse:
        """Stop climatization."""
        return await self._invocation.climatization_stop()

    # -- Locks --

    async def lock(
        self,
        feedback: LockFeedback = LockFeedback.NORMAL,
        alarm_level: LockAlarmLevel = LockAlarmLevel.NORMAL,
    ) -> CarLockResponse:
        """Lock the car."""
        return await self._invocation.lock(feedback=feedback, alarm_level=alarm_level)

    async def unlock(self, feedback: UnlockFeedback = UnlockFeedback.NORMAL) -> CarUnlockResponse:
        """Unlock the car."""
        return await self._invocation.unlock(feedback=feedback)

    async def unlock_trunk(self) -> TrunkUnlockResponse:
        """Unlock the trunk."""
        return await self._invocation.trunk_unlock()

    # -- Honk / Flash --

    async def honk_flash(self, action: HonkFlashAction = HonkFlashAction.FLASH) -> HonkAndFlashResponse:
        """Flash lights or honk and flash."""
        return await self._invocation.honk_flash(action=action)

    # -- Dashboard --

    async def get_dashboard(self) -> DashboardStatus | None:
        """Trip meters, odometer, and tyre pressure warnings, or ``None`` if unavailable.

        Note: This is a legacy C3 ``DashboardService`` endpoint.
        It is **UNIMPLEMENTED** on Digital Twin vehicles (Polestar 4+).
        Use :meth:`get_odometer` and :meth:`get_health` instead.
        """
        return await self._dashboard.get_latest()

    async def get_connectivity(self) -> ConnectivityInfo | None:
        """Network status, type, and signal strength, or ``None`` if unavailable.

        Note: Served by the legacy ``DashboardService``. **UNIMPLEMENTED**
        on Digital Twin vehicles (Polestar 4+).
        """
        return await self._dashboard.get_connectivity()

    # -- Odometer --

    async def get_odometer(self) -> OdometerStatus | None:
        """Odometer (meters, converted to km via property), trip meters, and timestamp, or ``None`` if unavailable."""
        return await self._odometer.get_latest()

    async def stream_odometer(self) -> AsyncIterator[OdometerStatus]:
        """Real-time odometer updates."""
        async for status in self._odometer.stream():
            yield status

    # -- Charging --

    async def get_target_soc(self) -> TargetSocResponse:
        """Get the charge target level."""
        return await self._target_soc.get()

    async def set_target_soc(
        self,
        level: int,
        setting_type: ChargeTargetLevelSettingType = ChargeTargetLevelSettingType.DAILY,
    ) -> TargetSocResponse:
        """Set the charge target level (0-100%)."""
        return await self._target_soc.set(level, setting_type)

    async def get_amp_limit(self) -> AmpLimitResponse:
        """Get the charging amperage limit."""
        return await self._amp_limit.get()

    async def set_amp_limit(self, amperage: int) -> AmpLimitResponse:
        """Set the charging amperage limit."""
        return await self._amp_limit.set(amperage)

    async def get_charge_timer(self) -> ChargeTimerResponse:
        """Get the scheduled charge timer."""
        return await self._charge_timer.get()

    async def set_charge_timer(self, timer: BatteryChargeTimer) -> ChargeTimerResponse:
        """Set a scheduled charge timer."""
        return await self._charge_timer.set(timer)

    # -- Wake-up --

    async def wakeup(self, reason: WakeUpReason = WakeUpReason.UNDEFINED) -> WakeUpResponse:
        """Wake the car from sleep."""
        return await self._invocation.wakeup(reason=reason)

    # -- Health --

    async def get_health(self) -> Health | None:
        """Service warnings, brake fluid, tyre pressures (kPa), and tyre pressure warnings, or ``None`` if unavailable.

        Note: On EVs (Polestar 4), engine coolant, oil level, washer fluid,
        low-voltage battery, and all exterior light warning fields are not
        reported by the backend and will be their default (UNSPECIFIED/0).
        """
        return await self._health.get_latest()

    # -- Availability --

    async def get_availability(self) -> Availability | None:
        """Vehicle online status and unavailable reason (power saving, OTA, in use, etc.), or ``None`` if unavailable."""
        return await self._availability.get_latest()

    async def stream_availability(self) -> AsyncIterator[Availability]:
        """Real-time usage mode and availability: shows the car going in use without polling."""
        async for availability in self._availability.stream():
            yield availability

    # -- Windows --

    async def open_windows(self) -> ClimatizationResponse:
        """Open all windows."""
        return await self._invocation.window_control(WindowControlType.OPEN_ALL)

    async def close_windows(self) -> ClimatizationResponse:
        """Close all windows."""
        return await self._invocation.window_control(WindowControlType.CLOSE_ALL)

    # -- Tailgate --

    async def open_tailgate(self) -> TailgateControlResponse:
        """Open a power tailgate."""
        return await self._invocation.tailgate_control(TailgateControlType.OPEN)

    async def close_tailgate(self) -> TailgateControlResponse:
        """Close a power tailgate."""
        return await self._invocation.tailgate_control(TailgateControlType.CLOSE)

    # -- Charge Now --

    async def read_raw(self, method: str, request: bytes, *, stream: bool = False, timeout: float = 10.0) -> bytes | None:
        """One raw reply from a read-only method, for diagnostics. Only Get, Stream and is methods are allowed.

        A server stream gives its first message. None when nothing arrives within ``timeout`` seconds.
        """
        name = method.rsplit("/", 1)[-1]
        if not name.startswith(("Get", "Stream", "is")):
            raise ValueError(f"{method} is not a read")
        from . import grpc as grpc_call  # noqa: PLC0415

        connection = self._car_information._connection
        metadata = await connection.get_metadata(self.vin)
        metadata["vin"] = self.vin
        try:
            async with asyncio.timeout(timeout):
                if not stream:
                    return await grpc_call.unary_unary(connection.channel, method, request, metadata=metadata, retries=0)
                async for data in grpc_call.unary_stream(connection.channel, method, request, metadata=metadata, retries=0):
                    return data
        except TimeoutError:
            return None
        return None

    async def get_charge_now_state(self) -> ChargeNowState | None:
        """Whether charge now is overriding the charge timer, and which charge-now button the app offers."""
        return await self._charge_now.get_state()

    async def stream_charging_errors(self) -> AsyncIterator[ChronosErrors]:
        """Charging and climate timer changes the car couldn't apply, as they happen (silent otherwise)."""
        async for errors in self._errors.stream():
            yield errors

    async def start_charging(self) -> int:
        """Start charging immediately."""
        return await self._charge_now.start()

    async def stop_charging(self) -> int:
        """Stop charging."""
        return await self._charge_now.stop()

    # -- Charge Locations --

    async def get_charge_locations(self) -> list[ChargeLocation]:
        """Saved charge locations with per-location settings (amp limit, min SOC, timers, departure times)."""
        return await self._charge_location.get_locations()

    async def is_at_charge_location(self) -> dict:
        """Check if parked at a saved charge location."""
        return await self._charge_location.is_at_location()

    async def create_charge_location(
        self,
        alias: str,
        amp_limit: int = 0,
        minimum_soc: int = 0,
        optimised_charging: bool = False,
    ) -> ChargeLocation | None:
        """Save the current position as a charge location."""
        return await self._charge_location.create_at_car_location(
            alias, amp_limit, minimum_soc, optimised_charging,
        )

    async def update_charge_location_alias(self, location_id: str, alias: str) -> int:
        """Rename a saved charge location."""
        return await self._charge_location.update_alias(location_id, alias)

    async def update_charge_location_amp_limit(self, location_id: str, amp_limit: int) -> int:
        """Set the amp limit for a saved charge location."""
        return await self._charge_location.update_amp_limit(location_id, amp_limit)

    async def update_charge_location_min_soc(self, location_id: str, minimum_soc: int) -> int:
        """Set the minimum SOC for a saved charge location."""
        return await self._charge_location.update_minimum_soc(location_id, minimum_soc)

    async def update_charge_location_optimised(self, location_id: str, enabled: bool) -> int:
        """Enable or disable smart charging at a saved location."""
        return await self._charge_location.update_optimised_charging(location_id, enabled)

    async def delete_charge_location(self, location_id: str) -> int:
        """Delete a saved charge location."""
        return await self._charge_location.delete_location(location_id)

    # -- Weather --

    async def get_weather(self) -> WeatherReport | None:
        """Temperature at the car's current location, or ``None`` if unavailable."""
        return await self._weather.get_report()

    async def get_air_quality(self) -> AirQualityReport | None:
        """Outside air quality and pollen at the car's location, or ``None`` if the reply holds neither."""
        return await self._air_quality.get_current()

    # -- OTA --

    async def get_software_info(self) -> CarSoftwareInfo | None:
        """Current software version and update state.

        Returns ``None`` when no software info is available from the backend
        (observed on Polestar 4 when no OTA update is pending).
        """
        return await self._ota.get_software_info()

    async def get_ota_schedule(self) -> Scheduler | None:
        """Scheduled OTA update info."""
        return await self._ota.get_schedule()

    async def schedule_ota(self, software_id: str, relative_time: int = 0) -> Scheduler | None:
        """Schedule an OTA update. relative_time is seconds from now."""
        return await self._ota.schedule(software_id, relative_time)

    async def install_ota_now(self, software_id: str) -> Scheduler | None:
        """Install an OTA update immediately."""
        return await self._ota.install_now(software_id)

    async def cancel_ota(self, software_id: str) -> Scheduler | None:
        """Cancel a scheduled OTA update."""
        return await self._ota.cancel_schedule(software_id)

    # -- Parking Climate Timers --

    async def get_climate_timers(self) -> list[ParkingClimateTimer]:
        """Get all scheduled parking climate timers."""
        return await self._parking_climate_timer.get_timers()

    async def set_climate_timer(self, timer: ParkingClimateTimer) -> int:
        """Create or update a scheduled parking climate timer."""
        return await self._parking_climate_timer.set_timer(timer)

    async def delete_climate_timer(self, timer_id: str) -> int:
        """Delete a scheduled parking climate timer."""
        return await self._parking_climate_timer.delete_timer(timer_id)

    async def get_climate_timer_settings(self) -> ParkingClimateTimerSettings:
        """Get the default climate settings applied when a parking climate timer fires."""
        return await self._parking_climate_timer.get_timer_settings()

    async def set_climate_timer_settings(self, settings: ParkingClimateTimerSettings) -> int:
        """Set the default climate settings for parking climate timers."""
        return await self._parking_climate_timer.set_timer_settings(settings)

    # -- Pre-cleaning --

    async def get_precleaning(self) -> PreCleaningInfo | None:
        """Air quality status, PM2.5 levels, running state, and runtime remaining.

        Returns ``None`` when the backend sends an empty pre-cleaning payload.
        """
        return await self._precleaning.get_latest()

    async def stream_precleaning(self) -> AsyncIterator[PreCleaningInfo]:
        """Real-time pre-cleaning status updates."""
        async for status in self._precleaning.stream():
            yield status

    def add_invocation_listener(self, listener) -> Callable[[], None]:
        """Be told the final outcome of each remote command (lock, climate, honk, ...).

        *listener(method, response)* receives the last ``InvocationResponse`` the
        server sent for the command. Returns a function that removes the listener.
        """
        return self._invocation.add_listener(listener)

    async def cancel_invocation_follow_ups(self) -> None:
        """Stop following in-flight command streams (call on shutdown)."""
        await self._invocation.cancel_follow_ups()

    async def start_precleaning(self) -> None:
        """Start cabin air quality pre-cleaning."""
        await self._invocation.precleaning_start()

    async def stop_precleaning(self) -> None:
        """Stop cabin air quality pre-cleaning."""
        await self._invocation.precleaning_stop()

    async def start_battery_preconditioning(self) -> None:
        await self._invocation.battery_preconditioning_start()

    async def stop_battery_preconditioning(self) -> None:
        await self._invocation.battery_preconditioning_stop()

    # -- Air Purification --
    #
    # The official app shows "Air Purification" and "Pre-cleaning" as
    # separate-looking controls in different parts of the UI, but on C3
    # they are the exact same backend feature: both drive
    # ``invocation.InvocationService/PreCleaning`` (request field ``start``)
    # and read from ``services.vehiclestates.precleaning.PreCleaningService``.
    # These are plain aliases — no separate wire protocol exists.

    async def get_air_purification(self) -> PreCleaningInfo | None:
        """Air purification status. Alias of :meth:`get_precleaning`."""
        return await self.get_precleaning()

    async def stream_air_purification(self) -> AsyncIterator[PreCleaningInfo]:
        """Real-time air purification updates. Alias of :meth:`stream_precleaning`."""
        async for status in self.stream_precleaning():
            yield status

    async def start_air_purification(self) -> None:
        """Start air purification. Alias of :meth:`start_precleaning`."""
        await self.start_precleaning()

    async def stop_air_purification(self) -> None:
        """Stop air purification. Alias of :meth:`stop_precleaning`."""
        await self.stop_precleaning()

    # -- Data sharing / privacy consent --

    async def get_remote_function_data_sharing(self) -> RemoteFunctionDataSharing | None:
        """Overall "share remote function data" consent toggle for this car.

        Reads ``userServices.PrivacySettings/GetRemoteFunctionDataSharing``.
        """
        return await self._consent.get_remote_function_data_sharing()

    async def get_privacy_settings(self) -> AsyncIterator[PrivacySetting]:
        """Stream the per-category privacy/data-sharing settings for this car.

        Reads ``userServices.PrivacySettings/GetPrivacySettingsV2Stream``.
        This is a genuine subscription-style RPC (it may stay open for live
        updates), so this yields settings as they arrive rather than
        returning a finished list — collect what you need and stop
        iterating, or iterate indefinitely for live updates.
        """
        async for setting in self._consent.stream_privacy_settings():
            yield setting

    async def get_privacy_setting(self, service_id: str, locale: str = "en") -> PrivacySettingDetail | None:
        """A single named privacy setting's current state, with display text.

        Reads ``userServices.PrivacySettings/GetPrivacySettingStateEx``.
        """
        return await self._consent.get_privacy_setting(service_id, locale)

    async def set_privacy_setting(self, service_id: str, enabled: bool) -> None:
        """Set a single named privacy setting's enabled state.

        .. warning::
           **Best-effort / unverified.** The request message fields were
           recovered from the official app's protobuf schema
           (``SetPrivacySettingStateRequest``), but no call site invoking
           this RPC was found in the decompiled app to confirm the exact
           gRPC method path or response handling. Test carefully (e.g.
           against a setting you can also check/revert in the app) before
           relying on this in automations.
        """
        await self._consent.set_privacy_setting(service_id, enabled)

    def __repr__(self) -> str:
        parts = [f"Vehicle(vin={self.vin!r}"]
        if self.model_name:
            parts.append(f", model={self.model_name!r}")
        if self.model_year:
            parts.append(f", year={self.model_year}")
        parts.append(")")
        return "".join(parts)
