"""Frames shared by Huo's live streams (TL-07, docs/live-updates.md).

A comment line (`: keepalive`) keeps a proxy from closing a quiet stream, but a
page never sees it. `PING` is a real event: `static/stream.js` counts it as a
frame, so a stream that sends nothing for 40 s is a dead socket and reopens.
"""

# The data line matters: an event with empty data is never dispatched to the page.
PING = "event: ping\ndata: {}\n\n"
PING_SECONDS = 15.0
