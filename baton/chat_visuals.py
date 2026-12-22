"""HX-63: what tells an agent that it may draw in its answers (docs/visuals.md).

A fenced block opened with ```` ```html visual <title> ```` (or ``svg``) is drawn where it is written, in
a closed frame (`static/visuals.js`, `static/frame.js`). It is the words of the answer, so it is saved,
copied and handed over with them, and works the same with every agent; none gets a tool that calls
into Huo. T3 Code offers a tool for it, always on; here a line of the instructions does it, on until
he turns it off in Settings (`own_settings`, "chat_visuals").
"""

from __future__ import annotations

from pathlib import Path

from . import own_settings, worker_requests

HINT = """\
<huo-visuals>
When a chart, a diagram or a mock-up says it better, draw it in your answer: open a fenced block with \
```html visual <title> (or ```svg visual <title>). Self-contained: inline CSS and scripts, data: images; it has no \
network. It is about 730px wide, 360 on a phone, as tall as its content (no vh), with no outer card or title. Use its \
CSS variables, not fixed colours: --foreground, --muted-foreground, --card, --border, --primary, --success, \
--warning, --destructive, --chart-1 to --chart-5.
</huo-visuals>"""


def hint(data_dir: Path) -> str:
    """What Huo adds to a chat agent's instructions."""
    base = worker_requests.CHAT_HINT
    return f"{base}\n\n{HINT}" if own_settings.get(data_dir, "chat_visuals") else base
