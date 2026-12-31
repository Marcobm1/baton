"""HF-39. Serve the pinned pilot to one disposable Electron test over loopback."""

from contextlib import ExitStack
import gc
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from hf22_server import rehearsal
from test_chat_layout_browser import chat_site


def main():
    package = Path(os.environ["HF22_PACKAGE"])
    digest = os.environ["HF22_DIGEST"]
    if not package.is_absolute():
        raise ValueError("HF22_PACKAGE must be an absolute path")
    with TemporaryDirectory(prefix="hf39-") as directory, ExitStack() as cleanup:
        # Town Hall's SQLite context managers commit but don't close. Collect the
        # unused connections before Windows tries to unlink their database files.
        cleanup.callback(gc.collect)
        app, preview = rehearsal(Path(directory), desktop=True)
        if not preview.activate(package, digest):
            raise ValueError("Rejected HF-22 package")
        # chat_site owns the ephemeral socket and disables Baton's background workers.
        # The random fixture key travels only over the child's private stdout pipe.
        with chat_site(app) as address:
            print(json.dumps({"address": address, "key": app.state.ctx.access_key}), flush=True)
            # Only the parent can trigger the sample. No new HTTP route or external push.
            feed = app.state.ctx.notifier.apps
            if sys.stdin.readline().strip() == "notices":
                for thread in ("pilot-a", "pilot-b"):
                    feed.send("Sample", "Ready", link=f"/chat?thread={thread}", tag=thread, silent=True)
                sys.stdin.read(1)  # EOF also stops the server if the test process disappears.
            # Complete any abandoned long poll before chat_site shuts down. A bell
            # alone can put it back to sleep before the disconnect reaches ASGI.
            feed.send("Test finished", "", tag="hf39-stop", silent=True)


if __name__ == "__main__":
    main()
