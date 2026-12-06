"""The climate timer actions take their switch as a target, as in Volvo C3, and have names in the UI."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components/polestar"


def _block(name: str) -> str:
    text = (ROOT / "services.yaml").read_text()
    return re.search(rf"^{name}:\n(.*?)(?=^\S|\Z)", text, re.M | re.S).group(1)


def test_timer_actions_take_a_target():
    set_block = _block("set_climate_timer")
    # The car or any of its entities: the action only needs to know which car (it always adds a new timer).
    # Hassfest allows no device filter on a target; the entity filter already limits the devices offered.
    assert set_block.startswith("  target:\n    entity:\n      integration: polestar\n  fields:\n")
    assert "entity_id" not in set_block
    delete_block = _block("delete_climate_timer")
    assert delete_block.startswith("  target:\n") and "- switch" in delete_block and "- calendar" in delete_block
    assert "fields:" not in delete_block


def test_timer_actions_have_names():
    fields = re.findall(r"^    (\w+):$", _block("set_climate_timer").split("  fields:\n", 1)[1], re.M)
    assert fields == ["ready_at", "weekdays", "repeat", "activated"]
    for path in ("strings.json", "translations/en.json"):
        strings = json.loads((ROOT / path).read_text())["services"]
        assert strings["set_climate_timer"]["name"] == "Set climate timer"
        assert list(strings["set_climate_timer"]["fields"]) == fields
        assert strings["delete_climate_timer"]["name"] == "Delete climate timer"


def test_change_climate_timer_targets_a_timer_and_has_names():
    block = _block("change_climate_timer")
    assert block.startswith("  target:\n") and "- switch" in block and "- calendar" in block
    fields = re.findall(r"^    (\w+):$", block.split("  fields:\n", 1)[1], re.M)
    assert fields == ["ready_at", "weekdays", "repeat", "activated"]
    assert "required: true" not in block  # only what is given changes
    for path in ("strings.json", "translations/en.json"):
        strings = json.loads((ROOT / path).read_text())["services"]
        assert strings["change_climate_timer"]["name"] == "Change climate timer"
        assert list(strings["change_climate_timer"]["fields"]) == fields
