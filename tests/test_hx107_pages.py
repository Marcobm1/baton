"""HX-107: every page, light and dark: all that is written can be read, and every control has a name.

The chosen filter of Models was white on light grey for weeks: its own rule asked for the colour of a filled
button and the look of the pages had taken the fill away. Looking at each sheet alone does not find that.
"""

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import chromium  # noqa: F401
from test_chat_layout_browser import chat_site, pytestmark, server  # noqa: F401
from test_learn_pages import EXAMPLE, PART1, SUBJECT, TOPIC
from test_models import model_item, write_config

PAGES = ("/", "/tasks", "/tasks/new", "/tasks/recurring", "/townhall", "/quotas", "/pulls", "/machines", "/settings", "/notes", "/ranking", "/chat?agent=codex")
LEARN = ("/learn", SUBJECT, TOPIC, PART1, "/learn/review", "/learn/library")
WRONG = """() => {
  const dot = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const read = colour => { dot.clearRect(0, 0, 1, 1); dot.fillStyle = colour; dot.fillRect(0, 0, 1, 1); const d = dot.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3]));
  const light = c => c.map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
  const line = e => { const all = []; for (; e; e = e.parentElement) all.push([e, getComputedStyle(e)]); return all; };
  const seen = e => e.checkVisibility({visibilityProperty: true}) && e.getClientRects().length && !e.closest('[inert], [aria-hidden="true"], [disabled], [aria-disabled="true"]');
  const what = e => `${e.tagName.toLowerCase()}.${e.getAttribute('class') || ''}#${e.id}`, found = [];
  let measured = 0;
  const words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (words.nextNode()) {
    const text = words.currentNode.data.trim(), box = words.currentNode.parentElement;
    if (!text || box.closest('script, style, svg') || !seen(box) || !parseFloat(getComputedStyle(box).fontSize)) continue;
    const up = line(box);
    if (up.some(([e, s]) => s.backgroundImage !== 'none' && !e.matches('.shell'))) continue;    // on a picture nobody can say; .shell paints the strip of the list
    measured++;
    const ground = up.toReversed().reduce((under, [, s]) => over(read(s.backgroundColor), under), [255, 255, 255]);
    const ink = read(getComputedStyle(box).color);
    const veil = up.reduce((all, [, s]) => all * s.opacity, 1);
    if (!veil) continue;                                                      // it comes when he writes or points
    ink[3] *= veil;
    const [low, high] = [light(over(ink, ground)), light(ground)].sort((a, b) => a - b), ratio = (high + .05) / (low + .05);
    if (ratio < 4.45) found.push(`${ratio.toFixed(1)}:1 "${text.slice(0, 30)}" ${what(box)}`);
  }
  for (const e of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button]')) {
    if (!seen(e)) continue;
    const by = (e.getAttribute('aria-labelledby') || '').split(' ').map(id => document.getElementById(id)?.textContent || '').join('');
    const field = e.matches('input:not([type=submit], [type=button]), select, textarea');
    const name = e.getAttribute('aria-label') || by || e.title || [...e.labels || []].map(l => l.textContent).join('') || !field && (e.textContent || e.value || e.querySelector('img[alt]')?.alt);
    if (!name || !name.trim()) found.push(`no name: ${what(e)}`);
  }
  if (measured < 5) found.push(`only ${measured} texts were measured`);
  if (document.documentElement.scrollWidth > document.documentElement.clientWidth) found.push('wider than the screen');
  return found;
}"""


def look(browser, base, paths, width, theme, route=None):
    context = browser.new_context(viewport={"width": width, "height": 860}, color_scheme=theme, service_workers="block", reduced_motion="reduce")
    if route:
        context.route("**/*", route)
    try:
        page, wrong = context.new_page(), {}
        for path in paths:
            assert page.goto(base + path).ok, path
            page.wait_for_timeout(200)                          # what a script draws when it opens
            if found := page.evaluate(WRONG):
                wrong[path] = found
        assert not wrong
    finally:
        context.close()


both = pytest.mark.parametrize(("width", "theme"), [(390, "dark"), (1440, "light"), (1440, "dark")])


@both
def test_the_pages(chromium, server, width, theme):  # noqa: F811
    look(chromium[0], server[0], PAGES, width, theme)


@both
def test_models(chromium, tmp_path, width, theme):  # noqa: F811
    data = tmp_path / "data"
    data.mkdir()
    write_config(data, [model_item(data), model_item(data, "other", vram=6.0)])
    with chat_site(web.create_app(Settings(data_dir=data, self_update=False, lang="es"))) as base:
        look(chromium[0], base, ["/models"], width, theme)


@both
def test_learn(chromium, tmp_path, width, theme):  # noqa: F811
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(EXAMPLE)))
    look(chromium[0], "http://baton.test", LEARN, width, theme, serve_from(TestClient(app)))
