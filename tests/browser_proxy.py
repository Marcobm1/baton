"""Serve pages to Playwright from a FastAPI TestClient, without real sockets (GN-212).

Many browser tests route `http://testserver/**` to a `TestClient` so the page
runs against the real app with no server to start. `TestClient.request()`
returns only when the app has finished the whole response, so a live stream
(`text/event-stream`, such as `/api/workspace/events`) never returns: the route
handler blocks Playwright's dispatcher and the test hangs forever.

`serve_from(client)` builds the route handler every such test uses. Requests
for an event stream are left pending, which is what a quiet live server looks
like to the page (the stream stays "connecting", no error banner); every other
request goes to the TestClient. Tests that need real live events start uvicorn
instead (see `test_live_updates_browser.py`).
"""
from __future__ import annotations

from fastapi.testclient import TestClient


def wants_event_stream(request) -> bool:
    """True for a request the app would answer with a never-ending stream."""
    return "text/event-stream" in (request.headers.get("accept") or "").lower()


def serve_from(client: TestClient, *, default_type: str = "text/plain", forward: tuple[str, ...] = ()):
    """A Playwright route handler that answers from `client` and never blocks on a stream.

    Only the status, the body and the content type reach the browser, unless
    `forward` names more response headers to pass on (such as
    `Content-Security-Policy`, which the browser must see to enforce it)."""
    def serve(route):
        request = route.request
        if wants_event_stream(request):
            # Do not hand a live stream to the blocking TestClient call, and do not
            # answer it either: an error or an empty reply would make the page
            # report a broken connection. Closing the page drops the request.
            return
        response = client.request(request.method, request.url, content=request.post_data_buffer,
                                  headers=request.headers)
        headers = {name: response.headers[name] for name in forward if name in response.headers}
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", default_type), headers=headers or None)
    return serve
