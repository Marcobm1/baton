"""Measure the DOM and diff work for one completed tool turn in Chromium."""
import statistics
from pathlib import Path

from playwright.sync_api import sync_playwright

TURN = """() => {
  const parent = document.createElement('div');
  const turn = BatonChat.createTurnFold({});
  const old = Array.from({length:450}, (_, i) => 'line ' + i);
  const items = Array.from({length:10}, (_, i) => {
    const changed = old.slice();
    changed[40*i + 30] = 'updated';
    return {path:'module' + i, old:old.join('\\n'), new:changed.join('\\n')};
  });
  const start = performance.now();
  items.forEach((d,i) => {
    const card = BatonChat.diffBlock(d, '{n} unchanged');
    parent.appendChild(card);
    turn.add(card, {id:String(i), status:'completed', diffs:[d]});
  });
  turn.finish(1000);
  const elapsed = performance.now()-start;
  if (!parent.querySelector('.ag-turn-fold').textContent.includes('+10 -10') ||
      parent.querySelectorAll('.ag-diff-row.add').length !== 10) throw Error('Incorrect diff');
  return elapsed;
}"""


def main():
    import baton
    assets = Path(baton.__file__).parent / "static"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.route("http://localhost/", lambda route: route.fulfill(content_type="text/html", body="<html></html>"))
        page.goto("http://localhost/")
        for name in ("icons.js", "chat-common.js"):
            page.add_script_tag(path=assets / name)
        samples = [page.evaluate(TURN) for _ in range(18)]
        print("chat", round(statistics.median(samples[3:]), 3))
        browser.close()


if __name__ == "__main__":
    main()
