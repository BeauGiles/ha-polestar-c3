"""The app-backend lookups at start-up run together, and each result lands in its own place."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from polestar_api import client as client_module


@pytest.mark.asyncio
@pytest.mark.parametrize("guest", [False, True])
async def test_the_four_lookups_run_together(monkeypatch, guest):
    running, most = 0, 0

    def lookup(name):
        async def run(*args):
            nonlocal running, most
            running += 1
            most = max(most, running)
            await asyncio.sleep(0.01)
            running -= 1
            return None if name == "plan" else name  # a lookup that failed

        return run

    async def token():
        return "token"

    async def cars(*args):
        return [SimpleNamespace(
            vin="VIN", internal_id="", registration_no="", model_year="2026", model_name="Polestar 2", slug=None,
            pno34=None, structure_week=None, is_primary_driver=None, is_bst_edition=None,
        )]

    async def no_details(*args):
        return {}

    monkeypatch.setattr(client_module, "get_vehicles", cars)
    monkeypatch.setattr(client_module, "get_car_information_by_vins", no_details)
    monkeypatch.setattr(client_module, "get_internet_activation", lookup("activation"))
    monkeypatch.setattr(client_module, "get_order_specification", lookup("order"))
    monkeypatch.setattr(client_module, "get_service_plan", lookup("plan"))
    monkeypatch.setattr(client_module, "get_car_images", lookup("images"))
    monkeypatch.setattr(client_module, "Vehicle", lambda **kwargs: SimpleNamespace(**kwargs))

    api = client_module.PolestarApi("user@example.com", "pw")
    api._auth = SimpleNamespace(ensure_valid_token=token)
    vehicle = (await api.get_vehicles())[0]
    if guest:
        vehicle, most = SimpleNamespace(**{**vars(vehicle), "vin": "GUEST"}), 0
        await api.async_enrich_vehicle(vehicle)
    assert most == 4
    assert (vehicle.internet_activation, vehicle.order_specification, vehicle.service_plan, vehicle.car_images) == (
        "activation", "order", None, "images"
    )
