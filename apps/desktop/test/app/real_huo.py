"""A real Huo from this checkout, with some conversations in a temporary folder: what the pictures of
the desktop app show. No agent, no GitHub and no update runs in it.

    python real_huo.py <port> <folder> <access key>
"""

import sys
from pathlib import Path

import uvicorn

from baton import web
from baton.config import Settings

port, folder, key = int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
app = web.create_app(Settings(data_dir=folder / "data", self_update=False, chat_scratch=str(folder / "scratch"), access_key=key))
history = app.state.ctx.chat_history
for title, asked, answered in [
    ("Why is the build slow?", "Where does the time go in the build?", "Most of it is one step.\n\n| Step | Time |\n|---|---|\n| Install | 0:42 |\n| Tests | 12:10 |"),
    ("Rename the settings file", "Rename `settings.toml` to `huo.toml`.", "Done, with the three places that read it."),
    ("Preview timeout", "Can you update the preview timeout?", "The preview now waits **10 seconds**.\n\n```toml\ntimeout = 10\n```"),
]:
    one = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch", folder_label="scratch", title=title)
    history.append_message(one["id"], "user", asked)
    history.append_message(one["id"], "assistant", answered)
    print(one["id"], flush=True)
uvicorn.run(app, host="127.0.0.1", port=port, lifespan="off", log_level="warning")
