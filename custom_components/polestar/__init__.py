"""Polestar integration for Home Assistant."""

from __future__ import annotations

import sys
from pathlib import Path
from time import time as wall_clock  # not `import time`: the time platform takes that name

# The polestar_api library is vendored under vendor/ rather than installed
# from PyPI, so this integration's fixes don't depend on a release of the
# separate unofficial-polestar-api project. Must run before any import
# (direct or transitive, e.g. via .coordinator) resolves "polestar_api".
_VENDOR_DIR = Path(__file__).parent / "vendor"
if str(_VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(_VENDOR_DIR))

import logging  # noqa: E402
from typing import Any  # noqa: E402

from homeassistant.components.http import StaticPathConfig  # noqa: E402
from homeassistant.config_entries import ConfigEntry  # noqa: E402
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady  # noqa: E402
from homeassistant.helpers import config_validation as cv  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from homeassistant.helpers.typing import ConfigType  # noqa: E402

from .const import CONF_CLIMATE_TIMERS, CONF_DEMO, CONF_VIN, DOMAIN, PLATFORMS  # noqa: E402
from .coordinator import PolestarCoordinator  # noqa: E402
from .demo import DemoVehicle  # noqa: E402
from polestar_api import PolestarApi, Vehicle  # noqa: E402
from polestar_api import grpc as grpc_call  # noqa: E402
from polestar_api.exceptions import ApiError, AuthError  # noqa: E402
from polestar_api.services.chronos import set_utc_offset_provider  # noqa: E402
from .services import async_register_services  # noqa: E402
from .unsupported_store import UnsupportedStore
from .token_store import HassTokenStore  # noqa: E402
from .utils import entry_title, local_utc_offset_minutes, vin_tail  # noqa: E402

_LOGGER = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register Polestar services once, independently of any config entry."""
    async_register_services(hass)
    return True


def _update_default_title(hass: HomeAssistant, entry: ConfigEntry, vehicle: Any) -> None:
    """Give an entry still titled by VIN (set up by entering the VIN) the "Model Year" title, like the car picker.

    Only the automatic VIN titles are replaced: a title the user chose is kept.
    """
    vin = vehicle.vin
    if getattr(entry, "title", None) not in {f"Polestar ({vin})", f"Polestar {vin}", entry_title(None, None, vin)}:
        return
    if not getattr(vehicle, "model_year", None):
        return
    title = entry_title(getattr(vehicle, "model_name", None), vehicle.model_year, vin)
    if title != entry.title:
        hass.config_entries.async_update_entry(entry, title=title)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Polestar from a config entry."""
    # Chronos requests carry the owner's time zone; take Home Assistant's, not the operating system's.
    set_utc_offset_provider(local_utc_offset_minutes)
    _migrate_climate_timers_option(hass, entry)
    if entry.data.get(CONF_DEMO):
        return await _async_setup_demo(hass, entry)

    api_calls_baseline = (grpc_call.CALL_COUNTS.copy(), wall_clock())  # so diagnostics count from here
    email = entry.data[CONF_EMAIL]
    password = entry.data[CONF_PASSWORD]
    configured_vin = entry.data[CONF_VIN]

    token_store = HassTokenStore(hass, entry.entry_id)
    api = PolestarApi(email, password, token_store=token_store)

    try:
        await api.async_init()
        try:
            vehicles = await api.get_vehicles()
        except ApiError as err:
            failure = (
                f"HTTP {err.status_code}"
                if err.status_code is not None
                else "GraphQL/API error"
            )
            _LOGGER.warning("Vehicle list lookup failed (%s); using configured VIN", failure)
            vehicles = []
    except AuthError as err:
        await api.close()
        raise ConfigEntryAuthFailed(str(err)) from err
    except Exception as err:
        await api.close()
        raise ConfigEntryNotReady(str(err)) from err

    coordinator: PolestarCoordinator | None = None
    try:
        vehicle = next((v for v in vehicles if v.vin == configured_vin), None)

        if vehicle is None:
            # Guest / linked accounts don't appear in the VDMS vehicle list.
            # Create a Vehicle directly — gRPC access is validated at runtime.
            _LOGGER.info(
                "Car %s not in VDMS vehicle list (guest/linked account), "
                "creating vehicle directly",
                vin_tail(configured_vin),
            )
            vehicle = Vehicle(vin=configured_vin, connection=api._connection)
            # The list lookup skipped this car, so fetch the plate, build week and activation here.
            await api.async_enrich_vehicle(vehicle)

        await vehicle.async_load_car_information()

        coordinator = PolestarCoordinator(hass, vehicle, entry)
        unsupported = UnsupportedStore(hass, entry.entry_id)
        coordinator.restore_unsupported(await unsupported.load())
        await coordinator.async_config_entry_first_refresh()
        await coordinator.async_start_streams()
        _update_default_title(hass, entry, vehicle)
        await unsupported.save_if_changed(coordinator.learned_unsupported())
        entry.async_on_unload(
            coordinator.async_add_listener(
                lambda: hass.async_create_task(unsupported.save_if_changed(coordinator.learned_unsupported()))
            )
        )
        coordinators: dict[str, PolestarCoordinator] = {vehicle.vin: coordinator}

        hass.data.setdefault(DOMAIN, {})
        hass.data[DOMAIN][entry.entry_id] = {
            "api": api,
            "coordinators": coordinators,
            "api_calls_baseline": api_calls_baseline,
        }

        _async_remove_replaced_entities(hass, vehicle.vin)
        await _async_register_static_path(hass)
        entry.async_on_unload(entry.add_update_listener(_async_options_updated))
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        return True
    except BaseException:
        # Home Assistant tries again with a new connection, so don't leave this one (or its streams) behind.
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        try:
            if coordinator is not None:
                await coordinator.async_shutdown()
        finally:
            await api.close()
        raise


# Entities replaced by binary problem sensors (and the Lock entity): their unique ID suffixes.
_REPLACED_ENTITY_SUFFIXES = (
    "service_warning",
    "brake_fluid_warning",
    "washer_fluid_warning",
    "low_voltage_battery_warning",
    "is_locked",
    "sunroof",  # no Polestar has a sunroof
    "precleaning",  # the switch duplicated Air Purification
    "charging_time_domestic_power",
    "charging_time_low_power",
    "charging_time_fast_power",
    "charging_time_ultrafast_power",
)


def _async_remove_replaced_entities(hass: HomeAssistant, vin: str) -> None:
    """Remove the old enum warning sensors and the Locked binary sensor from the registry."""
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    for domain in ("sensor", "binary_sensor", "switch"):
        for suffix in _REPLACED_ENTITY_SUFFIXES:
            entity_id = registry.async_get_entity_id(domain, DOMAIN, f"{vin}_{suffix}")
            if entity_id:
                registry.async_remove(entity_id)
                _LOGGER.info("Removed replaced entity %s", entity_id)


def _migrate_climate_timers_option(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Climate timers became an option (off by default) in 0.6.11b6. Keep them on for anyone using a timer calendar."""
    if CONF_CLIMATE_TIMERS in entry.options:
        return
    in_use = any(
        "_parking_climate_timer_" in e.unique_id and e.disabled_by is None
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    )
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_CLIMATE_TIMERS: in_use})
    if in_use:
        _LOGGER.info("Climate timers are now an option; left on because a timer calendar is in use")


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload integration when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_setup_demo(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a demo vehicle with fake data."""
    vehicle = DemoVehicle()
    coordinator = PolestarCoordinator(hass, vehicle, entry)
    await coordinator.async_config_entry_first_refresh()
    await coordinator.async_start_streams()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "api": None,
        "coordinators": {vehicle.vin: coordinator},
    }

    await _async_register_static_path(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_register_static_path(hass: HomeAssistant) -> None:
    """Register the integration's static/ directory once."""
    key = f"{DOMAIN}_static_registered"
    if hass.data.get(key) or not STATIC_DIR.is_dir():
        return
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"/{DOMAIN}/static", str(STATIC_DIR), cache_headers=False)]
    )
    hass.data[key] = True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        data = hass.data[DOMAIN].pop(entry.entry_id)
        for coordinator in data["coordinators"].values():
            await coordinator.async_shutdown()
        if data["api"] is not None:
            await data["api"].close()
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clean up stored tokens when entry is removed."""
    token_store = HassTokenStore(hass, entry.entry_id)
    await token_store.remove()
    await UnsupportedStore(hass, entry.entry_id).remove()
