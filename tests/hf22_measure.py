"""Manual HF-22 Chromium measurements against a local server with hf04_server._seed."""

from contextlib import closing
from math import ceil
from statistics import median

_VIEWS = {
    "legacy": ("/chat?agent=codex&thread=pilot-a", '[data-thread-id="{}"] .thread-link'),
    "pilot": ("/pilot/#chat/pilot-a", '[data-sidebar-row="{}"]'),
}

# Install before app scripts. The two threads use different providers, so legacy
# clicks can replace the document. Only the click timestamp crosses that boundary.
_PROBE = """
(() => {
    if (window !== top || location.protocol !== "http:") return;
    performance.setResourceTimingBufferSize(2000);
    const shifts = [], tasks = [];
    function observe(type, entries) {
        const observer = new PerformanceObserver(list => entries.push(...list.getEntries()));
        observer.observe({type, buffered: true});
        return observer;
    }
    const layout = observe("layout-shift", shifts);
    const work = observe("longtask", tasks);
    window.hf22Load = () => {
        shifts.push(...layout.takeRecords());
        tasks.push(...work.takeRecords());
        let cls = 0, score = 0, start = 0, last = 0;
        for (const shift of shifts) {
            if (shift.hadRecentInput) continue;
            const t = shift.startTime;
            if (!score || t - last >= 1000 || t - start >= 5000) {
                score = 0;
                start = t;
            }
            last = t;
            score += shift.value;
            cls = Math.max(cls, score);
        }
        const entries = [...performance.getEntriesByType("navigation"),
                         ...performance.getEntriesByType("resource")];
        const sum = key => entries.reduce((n, entry) => n + entry[key], 0);
        return {
            transfer_bytes: sum("transferSize"), decoded_bytes: sum("decodedBodySize"),
            timed_responses: entries.length, input_ms: window.hf22Paint.input,
            long_tasks: tasks.length, long_task_ms: tasks.reduce((n, e) => n + e.duration, 0),
            cls, dom: document.getElementsByTagName("*").length
        };
    };

    const markers = {
        "pilot-a": "Keep the other conversations reachable",
        "pilot-b": "Readers can switch conversations"
    };
    function watch(target, click) {
        let input;
        function frame() {
            const current = document.querySelector(
                '.thread-link[aria-current="page"], [data-sidebar-row][aria-current="page"]');
            const id = current?.dataset.sidebarRow || current?.closest("[data-thread-id]")?.dataset.threadId;
            const field = document.querySelector(
                '[data-form] textarea[data-text]:enabled:not([readonly]), .composer-tiptap[contenteditable=true]');
            if (!markers[id] || (target && id !== target) || !field)
                return requestAnimationFrame(frame);
            const box = field.getBoundingClientRect();
            if (!field.contains(document.elementFromPoint(box.x + box.width/2, box.y + box.height/2)))
                return requestAnimationFrame(frame);
            input ??= performance.now();
            // Virtual rows can be mounted out of order. Match the final turn by position.
            const position = id === "pilot-a" ? 1248 : 2;
            const answer = current.hasAttribute("data-sidebar-row")
                ? document.querySelector('.timeline article[aria-posinset="' + position + '"] .body')
                : [...document.querySelectorAll('[data-log] .msg-assistant .msg-body')].at(-1);
            const rect = answer?.getBoundingClientRect();
            if (!rect?.height || rect.bottom <= 0 || rect.top >= box.top || !answer.textContent.includes(markers[id]))
                return requestAnimationFrame(frame);
            // One opportunity to paint the matching answer before reading the clock.
            requestAnimationFrame(() => {
                document.documentElement.dataset.lastPaint = id;
                window.hf22Paint = {id, input, origin: performance.timeOrigin,
                    ms: click ? performance.timeOrigin + performance.now() - click : null};
            });
        }
        requestAnimationFrame(frame);
    }
    watch(null, Number(sessionStorage.getItem("hf22-click")));
    addEventListener("click", event => {
        const row = event.target.closest("[data-sidebar-row], [data-thread-id]");
        const target = row?.dataset.sidebarRow || row?.dataset.threadId;
        if (!markers[target]) return;
        const click = performance.timeOrigin + event.timeStamp;
        sessionStorage.setItem("hf22-click", String(click));
        watch(target, click);
    }, true);
})();
"""


def _paint(page, thread):
    page.locator(f'html[data-last-paint="{thread}"]').wait_for(state="attached")
    return page.evaluate("window.hf22Paint")


def _run(context, url, row, switches):
    result = {}
    for phase in ("cold", "warm"):
        page = context.new_page()
        requests = 0

        def count_request(_):
            nonlocal requests
            requests += 1

        page.on("request", count_request)
        page.goto(url)
        paint = _paint(page, "pilot-a")
        # A fixed observation window also works with open event streams.
        page.wait_for_timeout(500)
        result[phase] = page.evaluate("hf22Load()") | {"requests": requests}
        if phase == "cold":
            page.close()

    samples = []
    documents = 0
    result["dom_after_10_round_trips"] = None
    for i in range(switches):
        thread = "pilot-a" if i % 2 else "pilot-b"
        origin = paint["origin"]
        page.locator(row.format(thread)).click()
        paint = _paint(page, thread)
        if paint["ms"] is None:
            raise RuntimeError("Missing click timestamp")
        documents += paint["origin"] != origin
        samples.append(round(paint["ms"], 2))
        if i == 19:
            page.wait_for_timeout(500)
            result["dom_after_10_round_trips"] = page.evaluate('document.getElementsByTagName("*").length')
    result["switches"] = {
        "samples_ms": samples,
        "median_ms": round(median(samples), 2),
        "p95_ms": sorted(samples)[ceil(len(samples) * 0.95) - 1],
        "new_documents": documents,
        "requests": requests - result["warm"]["requests"],
    }
    return result


def measure(browser, base: str, cookies: dict[str, str], *, runs=3, switches=30) -> dict:
    """Return independent cold/warm pairs and alternating clicks starting with B.

    Requests count Playwright starts. Bytes cover completed navigation and resource
    timings. Input means a hit-testable editable composer on the selected chat.
    Click-to-paint is a frame estimate including any fetch or document navigation.
    """
    if runs < 1 or switches < 1:
        raise ValueError("runs and switches must be positive")
    results = {name: [] for name in _VIEWS}
    for run in range(runs):
        for name in (reversed(_VIEWS) if run % 2 else _VIEWS):
            path, row = _VIEWS[name]
            with closing(browser.new_context(
                viewport={"width": 1440, "height": 900}, reduced_motion="reduce",
                color_scheme="light", service_workers="block",
            )) as context:
                context.add_cookies([{"name": k, "value": v, "url": base} for k, v in cookies.items()])
                context.add_init_script(_PROBE)
                results[name].append(_run(context, base + path, row, switches))
    return results
