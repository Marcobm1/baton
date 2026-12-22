"""HX-40: is the browser on this computer? Only there does a link that opens his editor work."""

from __future__ import annotations

import ipaddress
import time

import psutil

KEEP = 60.0             # reading the network cards takes a moment on Windows
_known: tuple[float, frozenset[str]] = (0.0, frozenset())


def _plain(address: str) -> str:
    """`fe80::1%eth0` and `::ffff:127.0.0.1` as they are compared; "" when it is no address."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return ""
    return str(getattr(ip, "ipv4_mapped", None) or ip)


def own_addresses() -> frozenset[str]:
    global _known
    if time.monotonic() - _known[0] > KEEP or not _known[1]:
        found = (_plain(one.address) for cards in psutil.net_if_addrs().values() for one in cards)
        _known = time.monotonic(), frozenset(a for a in found if a)
    return _known[1]


def is_here(client: str, forwarded: str = "") -> bool:
    """`client` is who connected; `forwarded`, who a proxy of this computer (Tailscale Serve)
    says it speaks for. It decides what is offered and, for a file outside the folder (HX-92), it is
    asked besides his session and the page's token, never in their place."""
    who = _plain(client or "")
    if not who:
        return False
    loopback = ipaddress.ip_address(who).is_loopback
    if loopback and forwarded:
        return is_here(forwarded.split(",")[-1].strip())
    return loopback or who in own_addresses()
