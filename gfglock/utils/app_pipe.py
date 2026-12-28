# app_pipe.py - asking this user's open gfgLock window, without Qt
#
# The window listens on one local channel per user session (utils/single_instance.py). The command line
# asks it about vaults here (gfglock vault unlock/lock/list): one {"vault": {...}} line, answered with one
# JSON line. A request can hold a vault's password: it is written only to a channel served by this account.

from __future__ import annotations

import json
import time

from gfglock.system import channel
from gfglock.utils.logging import write_log

APP_PREFIX = "gfgLock"
# A launch that only makes sure gfgLock runs (the command line, to hold a vault open); it never
# brings an open window forward.
BACKGROUND_MODE = "--background"

_CONNECT_MS = 2000
_READ_STEP = 64 * 1024


def ask_vault(request: dict, timeout_s: float, prefix: str = APP_PREFIX) -> dict | None:
    """Send a vault request to the open gfgLock and wait for its answer.

    None when no gfgLock of this account is listening; {"ok": False, ...} when it didn't answer in time.
    """
    account = own_account()
    connection = channel.connect(channel.address(prefix), _CONNECT_MS)
    if connection is None:
        return None
    try:
        if not account or connection.owner() != account:
            return None
        deadline = time.monotonic() + timeout_s
        if not connection.send(json.dumps({"vault": request}).encode("utf-8") + b"\n", deadline):
            return {"ok": False, "message": "gfgLock didn't take the request."}
        answer = bytearray()
        while b"\n" not in answer:
            step = connection.receive(_READ_STEP, deadline)
            if not step:
                return {"ok": False, "message": "gfgLock didn't answer in time."}
            answer += step
        parsed = json.loads(bytes(answer).partition(b"\n")[0])
        return parsed if isinstance(parsed, dict) else {"ok": False, "message": "gfgLock's answer couldn't be read."}
    except ValueError:
        return {"ok": False, "message": "gfgLock's answer couldn't be read."}
    finally:
        connection.close()


def left_ms(deadline: float) -> int:
    """Milliseconds until deadline (0 once it has passed)."""
    return max(0, int((deadline - time.monotonic()) * 1000))


def own_account() -> str:
    """The account this process runs as, or "" (logged) if it can't be read."""
    try:
        return channel.own_account()
    except OSError as error:
        write_log(f"Could not read this account's id: {error}", "critical")
        return ""
