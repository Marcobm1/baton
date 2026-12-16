"""Learn section (LE-05): which widget file a URL may serve, and the headers it travels with.

docs/learning.md#security is the contract. A widget is an HTML file the content
names in a part's ```` ```widget ```` block. The page shows it in an
``<iframe sandbox="allow-scripts">`` (no ``allow-same-origin``: the frame gets an
opaque origin, so it cannot read Huo's cookies or storage, nor call its API with
them), and the file itself is served with a Content-Security-Policy that blocks
every request it could make. Its only channel to the page is ``postMessage``.

A file is served only when all of these hold:

- the topic exists and one of its parts names exactly this ``src`` (so a URL can
  never pick another file of the folder, nor another topic's widget);
- ``learning.topic_file`` accepts it *now*: relative, forward slashes, and the
  real path after resolving ``..``, symlinks and junctions inside the topic folder
  (checked again at serving time, because the folder can change after loading);
- it ends in ``.html``, is not a rubric, and is a regular file.

Anything else is the same 404, so the answer never says which rule refused it.
The route lives in ``routes/learn.py``; the file read lives here, because the
web layer never reads the content folder itself.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from .learning import Topic, Widget, is_rubric, topic_file

# docs/learning.md#security, plus ``sandbox allow-scripts``: the same sandbox as
# the frame, so a widget opened on its own (typed in the address bar, or a link)
# still gets an opaque origin instead of Huo's. It only takes away.
WIDGET_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
              "sandbox allow-scripts")
WIDGET_HEADERS = {
    "Content-Security-Policy": WIDGET_CSP,
    "X-Content-Type-Options": "nosniff",
    # Marco edits a widget and reloads the page: always ask again (the ETag-less
    # file is small, and the page loads it lazily).
    "Cache-Control": "no-cache",
}

# The frame's height in CSS pixels: the block's ``height`` (or DEFAULT) first,
# then whatever the widget reports, both clamped to this range. learn.js uses the
# same numbers (a browser test holds them together).
DEFAULT_HEIGHT = 320
MIN_HEIGHT = 80
MAX_HEIGHT = 3000


def clamp_height(height: int | None) -> int:
    return max(MIN_HEIGHT, min(MAX_HEIGHT, height or DEFAULT_HEIGHT))


def widget_url(topic: Topic, widget: Widget) -> str:
    """Where the page loads ``widget`` from (without ``?theme=``, which the page adds)."""
    return f"/learn/{quote(topic.subject)}/{quote(topic.id)}/widget/{quote(widget.src)}"


def named_widgets(topic: Topic) -> set[str]:
    """Every ``src`` the topic's parts name: the only files its widget URL may serve."""
    return {block.src for part in topic.parts for block in getattr(part, "blocks", ())
            if isinstance(block, Widget)}


def widget_file(topic: Topic, src: str) -> Path | None:
    """The real path of the widget ``src`` of ``topic``, or None when it may not be served."""
    if src not in named_widgets(topic) or is_rubric(src):
        return None
    try:
        path = topic_file(topic.dir, src)
    except ValueError:
        return None
    if path.suffix.lower() != ".html" or not path.is_file():
        return None
    return path


def widget_stat(topic: Topic, src: str) -> tuple[Path, str] | None:
    """Return (real path, ETag) for a servable widget, or None."""
    path = widget_file(topic, src)
    if path is None:
        return None
    try:
        st = path.stat()
    except OSError:     # silent: removed or locked between the check and the stat
        return None
    return path, f'W/"{st.st_mtime_ns:x}-{st.st_size:x}"'


def read_widget(topic: Topic, src: str) -> bytes | None:
    """The widget's bytes as written, or None (the route answers 404)."""
    path = widget_file(topic, src)
    if path is None:
        return None
    try:
        return path.read_bytes()
    except OSError:     # removed or locked between the check and the read: same as missing
        return None
