"""Constants for the Polestar integration."""

DOMAIN = "polestar"
CONF_DEMO = "demo"
CONF_VIN = "vin"
CONF_REGISTRATION_PLATE = "registration_plate"

PLATFORMS = [
    "sensor",
    "binary_sensor",
    "device_tracker",
    "lock",
    "switch",
    "number",
    "button",
    "select",
    "time",
    "calendar",
    "update",
]

DEFAULT_UPDATE_INTERVAL = 600  # seconds
CONF_UPDATE_INTERVAL = "update_interval"
DEFAULT_ACTIVE_INTERVAL = 120  # seconds between full polls while charging, driving or climate running
CONF_ACTIVE_INTERVAL = "active_interval"
CONF_LIVE_UPDATES = "live_updates"  # options: keep update streams open (default on)
CONF_SETTINGS_INTERVAL = "settings_interval"  # options: minutes between charge/timer settings reads while parked
CONF_CLIMATE_TIMERS = "climate_timers"  # options: parking climate timers (opt in, default off)
DEFAULT_SETTINGS_MINUTES = 30
POST_TRIP_SECONDS = 300  # keep the active interval this long after driving stops
STREAM_RETRY_DELAY = 30  # seconds (initial, doubles each retry)
STREAM_MIN_RESUBSCRIBE_INTERVAL = 30  # seconds between subscribes after a clean close
# The backend ends each stream after about 2 minutes even while healthy (29 Nov 2026 diagnostics: 8 subscriptions per
# stream in 15.5 minutes), and every resubscribe is a request. While the car is parked and nothing is happening, wait
# this long before resubscribing; the first message is the current state, so a change in the gap is only delayed.
# Activity (a command, a stream showing the car in use, charging, climate) ends the wait early.
STREAM_PARKED_RESUBSCRIBE_SECONDS = 300
# The odometer and location streams don't change while parked (30 Nov 2026 diagnostics: 2 pushes each in 15.5 hours,
# both at the end of a trip), nor does air purification, so while parked they wait this long instead. Activity,
# including climate starting, still ends the wait at once.
STREAM_QUIET_PARKED_RESUBSCRIBE_SECONDS = 900
# The doors and locks stream is the lookout: while parked it still resubscribes after this long, so a door, lock,
# unlock or the alarm shows within about 30 s and wakes the other streams.
STREAM_LOOKOUT_RESUBSCRIBE_SECONDS = 30
# Plugging in doesn't show on the doors and locks stream (19 Dec 2026: a Polestar 2 charging for 3 minutes before
# Home Assistant showed it), so the battery stream resubscribes this soon while parked. Activity still ends the wait.
STREAM_BATTERY_PARKED_RESUBSCRIBE_SECONDS = 30
# Climate started from the phone or by a timer shows on no other stream, so that one waits this long while parked.
STREAM_CLIMATE_PARKED_RESUBSCRIBE_SECONDS = 60
STREAM_MAX_RETRIES = 10

SERVICE_START_CLIMATE = "start_climate"
SERVICE_SET_CHARGE_TIMER = "set_charge_timer"
SERVICE_CLEAR_CHARGE_TIMER = "clear_charge_timer"
SERVICE_CREATE_CHARGE_LOCATION = "create_charge_location"
SERVICE_UPDATE_CHARGE_LOCATION = "update_charge_location"
SERVICE_DELETE_CHARGE_LOCATION = "delete_charge_location"
SERVICE_SCHEDULE_OTA = "schedule_ota"
SERVICE_CANCEL_OTA = "cancel_ota"
SERVICE_DELETE_CLIMATE_TIMER = "delete_climate_timer"
SERVICE_SET_CLIMATE_TIMER = "set_climate_timer"
SERVICE_CHANGE_CLIMATE_TIMER = "change_climate_timer"

ATTR_ENTITY_ID = "entity_id"
ATTR_VIN = "vin"
ATTR_LOCATION_ID = "location_id"
ATTR_TIMER_ID = "timer_id"
