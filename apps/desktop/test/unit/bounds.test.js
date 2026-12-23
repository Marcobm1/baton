import assert from "node:assert/strict";
import { test } from "node:test";
import { SMALLEST, USUAL, fit, readBounds } from "../../src/bounds.js";

const main = { x: 0, y: 0, width: 1920, height: 1040 };
const second = { x: 1920, y: 0, width: 2560, height: 1400 };

test("it opens where it was", () => {
  const place = { x: 100, y: 50, width: 1200, height: 800 };
  assert.deepEqual(fit(place, [main]), place);
  const other = { x: 2500, y: 100, width: 1600, height: 1000 };
  assert.deepEqual(fit(other, [main, second]), other);
});

test("the first time it is centred, and no bigger than the screen", () => {
  assert.deepEqual(fit(null, [main]), USUAL);
  assert.deepEqual(fit(null, [{ x: 0, y: 0, width: 1024, height: 728 }]), { width: 1024, height: 728 });
  assert.deepEqual(fit(undefined, []), USUAL);
});

test("a screen that is gone does not take the window with it", () => {
  assert.deepEqual(fit({ x: 2500, y: 100, width: 1600, height: 1000 }, [main]), { width: 1600, height: 1000 });
});

test("one that sticks out is brought in, and one larger than the screen is made to fit", () => {
  const out = fit({ x: 1500, y: 700, width: 1200, height: 800 }, [main]);
  assert.ok(out.x + out.width <= 1920 + 16 && out.y + out.height <= 1040 + 16);
  const big = fit({ x: 0, y: 0, width: 5000, height: 4000 }, [main]);
  assert.ok(big.width <= 1952 && big.height <= 1072);
  // The invisible frame of Windows is not "out": a window beside the edge does not move at each start.
  const edge = { x: -8, y: 0, width: 960, height: 1048 };
  assert.deepEqual(fit(edge, [main]), edge);
});

test("a place that makes no sense is no place", () => {
  for (const raw of [null, {}, { x: 1, y: 1, width: "9", height: 9 }, { x: NaN, y: 0, width: 500, height: 500 }, { x: 0, y: 0, width: 5, height: 5 }]) assert.equal(readBounds(raw), null);
  assert.ok(fit({ x: 0, y: 0, width: 120, height: 120 }, [main]).width === SMALLEST.width);
});
