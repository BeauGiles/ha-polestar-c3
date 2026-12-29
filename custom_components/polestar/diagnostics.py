"""Diagnostics support for the Polestar integration."""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from polestar_api import codec
from polestar_api import grpc as grpc_call
from polestar_api.models.car_information import end_ownership_action_names
from polestar_api.services.chronos import wrap_chronos
from polestar_api.wire import describe_raw, unknown_fields

from .const import CONF_VIN, DOMAIN
from .coordinator import PolestarCoordinator

TO_REDACT = {
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_VIN,
    "username",
    "internal_id",
    "registration_no",
    "id",
    "location_id",
    "location_alias",
    "latitude",
    "longitude",
    "altitude",
    "plug_and_charge_pcid",
    "vin",
    "battery_pack_serial_number",
    "grid_operator_inverter_number",
    "registration_plate",
    "nickname",
}


def _serialize(value: Any) -> Any:
    """Convert models to JSON-friendly structures, keeping enum names readable."""
    if is_dataclass(value) and not isinstance(value, type):
        # Fields the library doesn't know yet are kept as unknown_<n>, so new ones show up here first.
        out = {f.name: _serialize(getattr(value, f.name)) for f in fields(value)} | unknown_fields(value)
        if "end_ownership_actions" in out:
            out["end_ownership_actions"] = end_ownership_action_names(value.end_ownership_actions)
        return out
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        # Packed lists (such as the light warnings the car reports) as numbers, not a Python bytes repr.
        return list(value)
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_serialize(item) for item in value]
    return value


def _stream_diagnostics(coordinator: PolestarCoordinator) -> dict[str, Any]:
    """Report liveness of the long-lived streaming subscriptions."""
    now = time.monotonic()
    streams: dict[str, Any] = {}
    for attr in sorted(coordinator._STREAMS):
        task = coordinator._stream_tasks.get(attr)
        last_data = coordinator._stream_last_data.get(attr)
        info: dict[str, Any] = {
            "started": task is not None,
            "running": task is not None and not task.done(),
            "supported": attr not in coordinator._unsupported_streams,
            "seconds_since_last_data": (
                round(now - last_data, 1) if last_data is not None else None
            ),
            # How long the last subscription stayed open before the server ended it.
            "last_session_s": (
                round(session) if (session := (getattr(coordinator, "stream_last_session", None) or {}).get(attr)) is not None else None
            ),
            # Readings since setup, and how many were pushed updates (after the first of a subscription): shows
            # which streams the backend actually pushes for this car.
            "subscriptions": (getattr(coordinator, "stream_subscriptions", None) or {}).get(attr, 0),
            **((getattr(coordinator, "stream_counts", None) or {}).get(attr) or {"readings": 0, "pushed_updates": 0}),
        }
        # Same meaning as Volvo C3's: the stream has pushed a change (not just the current state on connecting), and
        # it is a real stream rather than a one-off reply (it has pushed, or the server kept reconnecting it).
        info["pushes_updates"] = info["pushed_updates"] > 0
        # As Volvo C3 decides it: a push, a second subscription, or one held open for a while (a one-off reply ends
        # at once) proves it is a real stream.
        info["proven"] = (
            info["pushes_updates"] or info["subscriptions"] >= 2 or (info["last_session_s"] or 0) >= _PROVEN_AFTER_S
        )
        last_at = (getattr(coordinator, "stream_last_data_at", None) or {}).get(attr)
        info["last_line_at"] = datetime.fromtimestamp(last_at, UTC).isoformat() if last_at else None
        if task is not None and task.done() and not task.cancelled():
            err = task.exception()
            if err is not None:
                info["failed_with"] = type(err).__name__
        streams[attr] = info
    return streams


_PROVEN_AFTER_S = 60
# Empty until something happens (a command, a charging error, an update offered): not a sign of missing data.
_EMPTY_UNTIL_SOMETHING_HAPPENS = frozenset({"last_command", "charging_error", "software"})


def _hidden_sections(coordinator: Any) -> set[str]:
    return set(getattr(coordinator, "_no_data_fetches", None) or ())


def _sections_without_data(data: Any, unsupported: Any = ()) -> list[str]:
    """Sections the car supports but has given nothing for yet. Others are in unsupported_fetches or hidden_sections."""
    if data is None:
        return []
    fields = getattr(data, "__dataclass_fields__", None) or vars(data)
    return sorted(
        name for name in fields
        if name not in _EMPTY_UNTIL_SOMETHING_HAPPENS and name not in unsupported and getattr(data, name, None) in (None, [], {}, "")
    )


def _discovery_diagnostics(api: Any) -> dict[str, Any] | None:
    """The regional C3 server the integration is using, as discovery found it."""
    endpoint = getattr(api, "c3_endpoint", None) if api is not None else None
    if endpoint is None:
        return None
    return {
        "grpc_host": endpoint.host,
        "grpc_port": endpoint.port,
        "keep_alive_time": endpoint.keep_alive_time,
        "rest_url": endpoint.rest_url,
    }


def _rate_limit_diagnostics(limit: Any) -> dict[str, Any] | None:
    if limit is None:
        return None
    return {"times": limit.hits, "paused_for_s": round(limit.remaining())}


_MIN_SECONDS_FOR_RATE = 3600  # the startup burst (every read once) would make a shorter window look huge


def _api_call_diagnostics(baseline: tuple[Counter[str], float] | None = None) -> dict[str, Any]:
    """Report call attempts per method since setup: the library counts from when it was loaded, which a reload
    doesn't restart, so what it had counted when this entry was set up (``baseline``) is taken off."""
    before, since = baseline or (Counter(), grpc_call.CALL_COUNTS_SINCE)
    counts = grpc_call.CALL_COUNTS - before
    total = sum(counts.values())
    elapsed = max(time.time() - since, 1.0)
    out = {
        "total": total,
        "per_method": dict(sorted(counts.items())),
        "since": datetime.fromtimestamp(since, UTC).isoformat(),
        "minutes_counted": round(elapsed / 60, 1),
    }
    if elapsed >= _MIN_SECONDS_FOR_RATE:
        out["per_day_rate"] = round(total * 86400 / elapsed, 1)
    else:
        out["per_day_rate"] = "counted after the first hour"
    return out


def _pb_str(field: int, value: str) -> bytes:
    return codec.encode_string(field, value)


async def _extra_reads(vehicle: Any) -> dict[str, Any]:
    """Read-only calls the integration doesn't poll, made once when diagnostics are downloaded.

    Raw replies are shown by field number (unknown_<n>), as nothing in the integration names them.
    """
    read_raw = getattr(vehicle, "read_raw", None)
    if read_raw is None:  # demo mode
        return {}
    vin = vehicle.vin
    raw_calls = {
        "car_preview": ("/car_information.CarInformation/GetCarPreview", _pb_str(1, vin), False),
        "connected_services": (
            "/userServices.ConnectedServices/GetConnectedServicesStatusByVin", _pb_str(1, vin) + _pb_str(2, "en"), False
        ),
        "pnc_enabled": ("/pnc_enabled.PncEnabledService/GetPncEnabled", _pb_str(1, vin), False),
        # Silent while there are no errors, so "no reply" is normal.
        "chronos_errors": ("/chronos.services.v1.ErrorService/GetErrors", wrap_chronos(vin), True),
    }

    async def raw(method: str, request: bytes, stream: bool) -> Any:
        data = await read_raw(method, request, stream=stream, timeout=5.0)
        return describe_raw(data) if data else "no reply within 5 s"

    async def model(fn: Any) -> Any:
        value = await asyncio.wait_for(fn(), 15)
        return _serialize(value) if value is not None else "no reply"

    jobs: dict[str, Any] = {name: raw(*call) for name, call in raw_calls.items()}
    jobs["charge_now"] = model(vehicle.get_charge_now_state)
    jobs["remote_function_data_sharing"] = model(vehicle.get_remote_function_data_sharing)
    results = await asyncio.gather(*jobs.values(), return_exceptions=True)
    out: dict[str, Any] = {}
    for name, result in zip(jobs, results, strict=True):
        if isinstance(result, BaseException):
            out[name] = f"{type(result).__name__}: {str(result)[:200]}"
        else:
            out[name] = result
    return out


def _scrub(value: Any, secrets: tuple[str, ...]) -> Any:
    """Replace the VIN and similar strings wherever they turn up, including in fields nothing names yet."""
    if isinstance(value, dict):
        return {k: _scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "**REDACTED**")
    return value


def _coordinator_diagnostics(coordinator: PolestarCoordinator) -> dict[str, Any]:
    """Dump one vehicle's coordinator state."""
    return {
        "model_name": coordinator.vehicle.model_name,
        "model_year": coordinator.vehicle.model_year,
        "parking_climate_capabilities": _serialize(
            getattr(coordinator.vehicle, "parking_climate_capabilities", None)
        ),
        "steering_wheel_heat_levels": getattr(coordinator.vehicle, "steering_wheel_heat_levels", None),
        "update_interval_seconds": (
            coordinator.update_interval.total_seconds()
            if coordinator.update_interval is not None
            else None
        ),
        "last_update_success": coordinator.last_update_success,
        "poll_count": coordinator._poll_count,
        # Seconds since each attr was last read by a poll (slow attrs and healthy streams are read less often).
        "seconds_since_poll_read": {
            attr: round(time.monotonic() - at)
            for attr, at in sorted((getattr(coordinator, "_fetched_at", None) or {}).items())
        },
        "too_many_requests": _rate_limit_diagnostics(getattr(coordinator, "rate_limit", None)),
        "unsupported_fetches": sorted(coordinator._unsupported_fetches),
        "unsupported_streams": sorted(coordinator._unsupported_streams),
        "unsupported_commands": sorted(coordinator._unsupported_commands),
        "streams": _stream_diagnostics(coordinator),
        "live_location": getattr(coordinator, "live_location", False),
        # Why streams resubscribe when they do (as Volvo C3 reports it), and whether slow reads use their in-use rates.
        "stream_pacing": coordinator.stream_pacing() if hasattr(coordinator, "stream_pacing") else None,
        "slow_readers_in_use_mode": getattr(coordinator, "slow_readers_in_use_mode", None),
        # Data sections the car supports but has given nothing for yet (None or empty); unsupported and hidden ones are left out.
        "sections_without_data": _sections_without_data(
            coordinator.data, coordinator._unsupported_fetches | _hidden_sections(coordinator)
        ),
        # Sections hidden since the first poll because the car answered with nothing (their entities are hidden).
        "hidden_sections": sorted(_hidden_sections(coordinator)),
        "live_updates": getattr(coordinator, "_live_updates", True),
        "climate_timers": getattr(coordinator, "climate_timers", None),
        # What happened over the last 24 hours (at most 5,000 lines, oldest first): stream connections, usage mode,
        # the availability loop and poll interval changes. Empty after a restart or reload.
        "event_history": history.lines() if (history := getattr(coordinator, "events", None)) is not None else [],
        "charging_error_listener": (
            coordinator.charging_error_listener() if hasattr(coordinator, "charging_error_listener") else None
        ),
        # The whole car record as last read (capabilities, limits, unknown fields), identifiers redacted.
        "car_record": async_redact_data(_serialize(getattr(coordinator.vehicle, "car_record", None)), TO_REDACT),
        "data": async_redact_data(_serialize(coordinator.data), TO_REDACT),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinators = list(data["coordinators"].values())
    extra = await asyncio.gather(*(_extra_reads(c.vehicle) for c in coordinators), return_exceptions=True)
    vehicles = []
    for coordinator, reads in zip(coordinators, extra, strict=True):
        vehicle = _coordinator_diagnostics(coordinator)
        vehicle["extra_reads"] = (
            async_redact_data(reads, TO_REDACT) if isinstance(reads, dict) else f"{type(reads).__name__}: {reads}"
        )
        vehicles.append(vehicle)
    secrets = tuple(
        s for c in coordinators
        for s in (c.vehicle.vin, getattr(c.vehicle, "plug_and_charge_pcid", None), getattr(c.vehicle, "registration_no", None))
        if isinstance(s, str) and len(s) >= 4
    )
    return _scrub({
        "entry_data": async_redact_data(dict(entry.data), TO_REDACT),
        "entry_options": async_redact_data(dict(entry.options), TO_REDACT),
        "demo_mode": data["api"] is None,
        "api_calls": _api_call_diagnostics(data.get("api_calls_baseline")),
        "c3_discovery": _discovery_diagnostics(data["api"]),
        "vehicles": vehicles,
    }, secrets)
