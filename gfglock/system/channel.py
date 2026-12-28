# channel.py - how two gfgLock processes of one user reach each other, with a Windows and a Linux side
#
#   address(prefix)            where this user's window listens (a name for QLocalServer)
#   connect(address, ms)       a Connection to it, or None when nobody listens
#   Connection                 send, receive, owner (the account that serves it), close
#   own_account()              this user, as owner() and peer_account() name one
#   peer_account(handle), peer_process(handle), peer_waits(handle)
#                              who is at the other end of a socket QLocalServer or QLocalSocket gave
#   alone(name, ms)            a with-block only one process of this user is in; yields False when it isn't alone
#   clear_address(address)     take away what a window that ended by force left behind
#   may_come_forward()         let the other window come to the front

from __future__ import annotations

import sys

if sys.platform == "win32":
    from gfglock.system.channel_windows import (Connection, address, alone, clear_address, connect, may_come_forward,
                                                own_account, peer_account, peer_process, peer_waits)
else:
    from gfglock.system.channel_linux import (Connection, address, alone, clear_address, connect, may_come_forward,
                                              own_account, peer_account, peer_process, peer_waits)

__all__ = ["Connection", "address", "alone", "clear_address", "connect", "may_come_forward", "own_account",
           "peer_account", "peer_process", "peer_waits"]
