"""Stops the same command going to the car twice in quick succession.

Pure Python (no Home Assistant imports) so it can be tested on its own.

A double tap, or an automation that fires twice, used to send the same command again while the first was still on its
way, or just after it worked. Each extra command is one more call to Polestar's servers and one more request the car
has to act on. A command is skipped while the same one is being sent, and for REPEAT_COOLDOWN_SECONDS after it
worked unless another command was sent since. A failed command can be sent again at once.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Hashable

REPEAT_COOLDOWN_SECONDS = 10.0
# How long after a command the car's reading may still be from before it: as long as the reads after a command go on.
OPPOSITE_COMMAND_SECONDS = 130.0


class CommandGuard:
    """Tracks the commands being sent and the ones that just worked, by key (the command and its values)."""

    def __init__(
        self, cooldown: float = REPEAT_COOLDOWN_SECONDS, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._cooldown = cooldown
        self._clock = clock
        self._in_flight: set[Hashable] = set()
        self._worked_at: dict[Hashable, float] = {}
        self._sent_at: dict[Hashable, float] = {}  # by command name, whatever its values and however it went

    def skip_reason(self, key: Hashable) -> str | None:
        """Why the command with ``key`` shouldn't be sent now, or None to send it."""
        if key in self._in_flight:
            return "the same command is still being sent"
        at = self._worked_at.get(key)
        if at is not None:
            ago = self._clock() - at
            if ago < self._cooldown:
                return f"the same command worked {ago:.0f} s ago"
            del self._worked_at[key]
        return None

    def start(self, key: Hashable) -> None:
        # Another command in between (stop after start, say) means a repeat is meant, not a double tap.
        self._worked_at = {k: at for k, at in self._worked_at.items() if k == key}
        self._in_flight.add(key)
        self._sent_at[key[0] if isinstance(key, tuple) else key] = self._clock()

    def undone_by(self, command: Hashable, *opposites: Hashable) -> bool:
        """Whether one of ``opposites`` was sent lately, after ``command`` was last sent. The car may not have reported
        it yet, so a reading that says it is already in the state ``command`` asks for can't be trusted."""
        last = max((self._sent_at[o] for o in opposites if o in self._sent_at), default=None)
        if last is None or self._clock() - last >= OPPOSITE_COMMAND_SECONDS:
            return False
        own = self._sent_at.get(command)
        return own is None or own <= last

    def sent_lately(self, command: Hashable) -> bool:
        """Whether ``command`` was sent so recently that the car's reading may still be from before it."""
        at = self._sent_at.get(command)
        return at is not None and self._clock() - at < OPPOSITE_COMMAND_SECONDS

    def finish(self, key: Hashable, worked: bool) -> None:
        self._in_flight.discard(key)
        if worked:
            self._worked_at[key] = self._clock()
        else:
            self._worked_at.pop(key, None)
