"""Start the opt-in owner review from a separate development checkout.

python tests/hf43_run.py --package <unpacked-folder> --digest <trusted-build-output>
This launcher never starts the installed service or opens the normal browser profile.
"""

import argparse
from contextlib import closing, contextmanager
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread

import uvicorn
from playwright.sync_api import Error as BrowserError, sync_playwright


@contextmanager
def local_site(app):
    # No lifespan hooks, agent manager, trusted proxy headers or public bind.
    config = uvicorn.Config(app, lifespan="off", log_config=None, access_log=False,
                            timeout_graceful_shutdown=2, proxy_headers=False, ws="none")
    server = uvicorn.Server(config)
    with socket.create_server(("127.0.0.1", 0)) as listener:
        base = f"http://127.0.0.1:{listener.getsockname()[1]}"
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield base
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            if worker.is_alive():
                raise RuntimeError("Review did not stop")


def open_review(context, base, ctx):
    """Sign in only in this isolated context. Never put the temporary key in a URL or page."""
    def local(route):
        if route.request.url.startswith(base + "/"):
            route.continue_()
        else:
            route.abort("blockedbyclient")

    context.route("**/*", local)
    context.route_web_socket("**/*", lambda ws: ws.close())
    result = context.request.post(base + "/login", max_redirects=0, headers={"Origin": base},
                                  form={"csrf": ctx.login_csrf, "key": ctx.access_key, "next": "/review"})
    if result.status != 303 or result.headers.get("location") != "/review":
        raise RuntimeError("Temporary sign-in failed")
    result.dispose()
    page = context.new_page()
    response = page.goto(base + "/review")
    if not response or response.status != 200 or page.url != base + "/review":
        raise RuntimeError("Owner panel unavailable")
    return page


def run(root, package, digest, language, smoke):
    # Run before importing the application. Test data, preferences, CLI homes and
    # cookies all belong to this launch. Never load the developer checkout's .env.
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=smoke, chromium_sandbox=not smoke or sys.platform == "win32",
                                     channel="chromium" if sys.platform == "win32" else None)
        with closing(browser), closing(browser.new_context(
            locale="es-ES" if language == "es" else "en-US", service_workers="block",
            no_viewport=True, accept_downloads=False,
        )) as context:
            from hf43_owner import owner_app

            app, preview = owner_app(root, package, digest, language)
            with local_site(app) as base:
                page = open_review(context, base, app.state.ctx)
                try:
                    if smoke:
                        with context.expect_page() as opened:
                            page.locator("button.primary").press("Enter")
                        candidate = opened.value
                        candidate.locator(".timeline").wait_for()
                        candidate.locator("[data-classic-chat]").click()
                        candidate.locator("[data-chat-root]").wait_for()
                        # Finish the classic page's startup reads before retiring its origin.
                        candidate.wait_for_load_state("networkidle")
                        candidate.close()
                        page.close()
                    else:
                        while browser.is_connected() and context.pages:
                            try:
                                context.pages[0].wait_for_event("close", timeout=0)
                            except BrowserError:
                                if browser.is_connected() and context.pages:
                                    raise
                finally:
                    preview.rollback()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--language", choices=("es", "en"), default="es")
    parser.add_argument("--smoke", action="store_true", help="Exercise the real launcher without showing a window")
    args = parser.parse_args()
    package = args.package.absolute()
    previous = Path.cwd()
    # Discover the installed Playwright browser before isolating the home directory.
    if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ:
        with sync_playwright() as pw:
            binary = Path(pw.chromium.executable_path)
            cache = next(p.parent for p in binary.parents if p.name.startswith("chromium-") and p.name[9:].isdigit())
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(cache)
    with TemporaryDirectory(prefix="huo-review-") as temp:
        root = Path(temp)
        # No inherited app, proxy, debug or provider configuration in this process tree.
        for key in list(os.environ):
            upper = key.upper()
            if (upper.startswith(("BATON_", "ANTHROPIC_", "OPENAI_", "GEMINI_", "CLAUDE_", "CODEX_",
                                  "GOOGLE_", "GITHUB_", "GH_", "OPENCODE_", "GIT_", "PWDEBUG"))
                    or upper in {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "DEBUG", "NODE_OPTIONS"}):
                del os.environ[key]
        for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
            os.environ[name] = temp
        os.chdir(root)
        try:
            run(root, package, args.digest, args.language, args.smoke)
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception as error:
        # The request that failed can contain the temporary login. Never print it.
        from baton.i18n import strings

        print(strings("en" if "en" in sys.argv else "es")["owner_startFail"], type(error).__name__, file=sys.stderr)
        raise SystemExit(1) from None
