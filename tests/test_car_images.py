"""The Car images sensor: the app's CarVisualisations query, the picture names and the sensor's attributes."""

import asyncio

import httpx

from polestar_api import discovery

from .test_climate_sync import utils  # noqa: F401  (the utils.py loader fixture)

BASE = "https://car-images.polestar.com/534/2026/summary/X/"


def _group(kind, count, alt=True):
    return [
        {"alt": f"{kind} {n}" if alt else None, "angle": n, "url": f"{BASE}{kind}/{n}.png"} for n in range(count)
    ]


# Shape from a Polestar 2 (Nov 2026): 6 exterior views, the same 6 on a clear background, 5 interior, 1 rim.
REPLY = {"data": {"assets": {"car": {
    "exterior": list(reversed(_group("exterior", 6))),
    "exteriorTransparent": _group("transparent", 6, alt=False),
    "interior": _group("interior", 5),
    "rims": _group("rims", 1),
}}}}


def _run(monkeypatch, reply, status=200, pno34="PNO34   ", year=2026, week="202611"):
    sent = {}

    class FakeClient:
        def __init__(self, *a, **k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return None
        async def post(self, url, headers=None, json=None):
            sent.update(json)
            return httpx.Response(status, json=reply)

    monkeypatch.setattr(discovery.httpx, "AsyncClient", FakeClient)
    return asyncio.run(discovery.get_car_images("tok", pno34, year, week)), sent


def test_pictures_are_named_by_view(monkeypatch):
    images, sent = _run(monkeypatch, REPLY)

    assert sent["operationName"] == "CarVisualisations" and "mutation" not in sent["query"]
    # pno34 is sent as returned (its trailing spaces matter); the model year as a string.
    assert sent["variables"] == {"carVisualisationInput": {"pno34": "PNO34   ", "modelYear": "2026", "structureWeek": "202611"}}
    assert images["exterior_side"] == f"{BASE}exterior/0.png"
    assert images["exterior_rear"] == f"{BASE}exterior/4.png"
    assert images["exterior_top"] == f"{BASE}exterior/5.png"
    assert images["exterior_front_three_quarters_transparent"] == f"{BASE}transparent/1.png"
    assert images["interior_1"] == f"{BASE}interior/0.png" and images["interior_5"] == f"{BASE}interior/4.png"
    assert images["rims"] == f"{BASE}rims/0.png"
    assert len(images) == 18


def test_unknown_angles_and_bad_links(monkeypatch):
    reply = {"data": {"assets": {"car": {
        "exterior": [{"angle": 9, "url": f"{BASE}9.png"}, {"angle": 0, "url": "http://insecure"}, {"angle": 1}],
        "rims": _group("rims", 2),
    }}}}
    images, _ = _run(monkeypatch, reply)
    assert images == {"exterior_angle_9": f"{BASE}9.png", "rims_1": f"{BASE}rims/0.png", "rims_2": f"{BASE}rims/1.png"}


def test_no_pictures_or_a_failure_gives_none(monkeypatch):
    assert _run(monkeypatch, {"data": {"assets": {"car": None}}})[0] is None
    assert _run(monkeypatch, {"data": {"assets": None}})[0] is None
    assert _run(monkeypatch, {"errors": [{"message": "modelYear must be non-null"}]})[0] is None
    assert _run(monkeypatch, {}, status=500)[0] is None


def test_nothing_is_asked_without_the_car_details(monkeypatch):
    for missing in ({"pno34": None}, {"year": None}, {"week": None}):
        images, sent = _run(monkeypatch, REPLY, **missing)
        assert images is None and sent == {}


def test_attributes_add_card_aliases_and_a_picture(monkeypatch, utils):
    images, _ = _run(monkeypatch, REPLY)

    attrs = utils.car_image_attributes(images)
    assert attrs["exterior_side_left"] == images["exterior_side_transparent"]
    assert attrs["exterior_back"] == images["exterior_rear_transparent"]
    assert len(attrs) == len(images) + 2
    assert utils.car_image_picture(images) == images["exterior_side_transparent"]
    assert utils.car_image_picture({"interior_1": "https://x"}) == "https://x"
    assert utils.car_image_attributes(None) == {} and utils.car_image_picture(None) is None
