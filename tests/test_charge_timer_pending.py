"""GetGlobalChargeTimer: a change the car hasn't confirmed yet wins, as in the app."""

from polestar_api.codec import encode_message
from polestar_api.models.charging import (
    BatteryChargeTimer,
    ChronosMetadata,
    DailyTime,
    SyncState,
    SyncStatus,
    TimeZoneOffset,
)
from polestar_api.services.charge_timer import ChargeTimerServiceClient

AEDT = TimeZoneOffset(offset_minutes=660)


def _timer(start, stop, status):
    return BatteryChargeTimer(
        start=DailyTime(hour=start[0], minute=start[1], time_zone=AEDT),
        stop=DailyTime(hour=stop[0], minute=stop[1], time_zone=AEDT),
        activated=False,
        metadata=ChronosMetadata(source="car", sync_status=SyncStatus(status=status)),
    ).to_bytes()


CONFIRMED = _timer((11, 0), (15, 0), SyncState.SYNCED)
PENDING = _timer((11, 15), (15, 0), SyncState.SYNCING)


def test_pending_change_wins():
    # 6 December: the start moved to 11:15 while the car slept; the car's own timer stayed at 11:00 for 3.5 minutes.
    timer = ChargeTimerServiceClient._parse(encode_message(1, CONFIRMED) + encode_message(2, PENDING)).timer
    assert (timer.start.hour, timer.start.minute) == (11, 15)
    assert timer.metadata.sync_status.status == SyncState.SYNCING


def test_confirmed_timer_without_a_pending_change():
    timer = ChargeTimerServiceClient._parse(encode_message(1, CONFIRMED)).timer
    assert (timer.start.hour, timer.start.minute, timer.stop.hour) == (11, 0, 15)


def test_no_timer():
    assert ChargeTimerServiceClient._parse(b"").timer is None
