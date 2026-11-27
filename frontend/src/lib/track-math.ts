import type { TrackCell, TrackSpec } from "../types/recipe.ts";

export interface TrackCellDisplay {
  label: string;
  isUnreadable: boolean;
}

/**
 * Compute visible cell label strictly obeying "never guess unreadable track values".
 */
export function formatTrackCellDisplay(cell: TrackCell): TrackCellDisplay {
  if (cell.readable === false) {
    return { label: "?", isUnreadable: true };
  }
  if (cell.value !== null && cell.value !== undefined) {
    return { label: String(cell.value), isUnreadable: false };
  }
  if (cell.special && cell.special !== "none") {
    return {
      label: cell.special === "start" ? "S" : cell.special === "end" ? "E" : "★",
      isUnreadable: false,
    };
  }
  return { label: String(cell.i), isUnreadable: false };
}

export interface PositionedTrackCell {
  cell: TrackCell;
  display: TrackCellDisplay;
  xPercent: number;
  yPercent: number;
}

/**
 * Deterministically unroll any track topology onto normalized container coordinates.
 */
export function layoutTrackStrip(
  track: TrackSpec,
  maxCells = 14,
): PositionedTrackCell[] {
  const cells = track.cells.slice(0, maxCells);
  const count = cells.length;
  if (count === 0) return [];

  if (track.topology === "rondel" && count <= 12) {
    return cells.map((cell, idx) => {
      const angle = (idx / count) * Math.PI * 2 - Math.PI / 2;
      return {
        cell,
        display: formatTrackCellDisplay(cell),
        xPercent: Math.round((50 + Math.cos(angle) * 35) * 100) / 100,
        yPercent: Math.round((50 + Math.sin(angle) * 35) * 100) / 100,
      };
    });
  }

  return cells.map((cell, idx) => ({
    cell,
    display: formatTrackCellDisplay(cell),
    xPercent: count === 1 ? 50 : Math.round(((idx + 0.5) / count) * 10000) / 100,
    yPercent: 50,
  }));
}
