import assert from "node:assert/strict";
import test from "node:test";

import { formatTrackCellDisplay, layoutTrackStrip } from "../src/lib/track-math.ts";

test("formatTrackCellDisplay and layoutTrackStrip never guess values for unreadable track cells", () => {
  const unreadable = formatTrackCellDisplay({
    i: 4,
    value: null,
    icons: [],
    special: "none",
    readable: false,
  });
  assert.equal(unreadable.isUnreadable, true);
  assert.equal(unreadable.label, "?");

  const strip = layoutTrackStrip({
    track_id: "score_rondel",
    topology: "rondel",
    wraps: true,
    cells: [
      { i: 0, value: 0, icons: [], special: "start", readable: true },
      { i: 1, value: 5, icons: [], special: "bonus", readable: true },
      { i: 2, value: null, icons: [], special: "none", readable: false },
    ],
  });
  assert.equal(strip.length, 3);
  assert.equal(strip[1]?.display.label, "5");
  assert.equal(strip[2]?.display.label, "?");
  assert.equal(strip[2]?.display.isUnreadable, true);
});
