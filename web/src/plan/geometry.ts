// Turns the hotel's map into something that can be drawn: screen coordinates, door recesses, the free corner
// for the text, and the way from any place to a door.
import type { HotelMap, Pose, Room, Solid } from '../api.ts';

export interface Point { x: number; y: number }
export interface Box { x0: number; y0: number; x1: number; y1: number }

/** Landscape: east to the right. Portrait: the plan is turned so that east points up and the lobby is at the bottom. */
export type Turn = 'landscape' | 'portrait';

const OUTWARD = { north: [0, 1], south: [0, -1], east: [1, 0], west: [-1, 0] } as const;

export function boundsOf(points: Point[]): Box {
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
}

export function inside(outline: [number, number][], x: number, y: number) {
  let result = false;
  for (let i = 0, j = outline.length - 1; i < outline.length; j = i++) {
    const [ax, ay] = outline[i]!;
    const [bx, by] = outline[j]!;
    if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) result = !result;
  }
  return result;
}

/** The floor of a door recess: the small notch the outline makes behind the wall line at each door. */
export function recessOf(map: HotelMap, room: Room): Box {
  const [ox, oy] = OUTWARD[room.wall];
  const beyond = map.outline
    .map(([x, y]) => ({ x, y, out: (x - room.door.x) * ox + (y - room.door.y) * oy, along: Math.hypot((x - room.door.x) * oy, (y - room.door.y) * ox) }))
    .filter((p) => p.out > 0.01 && p.out < 1 && p.along < 1.2);
  if (beyond.length < 2) return { x0: room.door.x, x1: room.door.x, y0: room.door.y, y1: room.door.y };
  return boundsOf([...beyond, { x: ox ? room.door.x : beyond[0]!.x, y: oy ? room.door.y : beyond[0]!.y }]);
}

/** Only what stands on the floor Wren uses. What is inside guest rooms stays private. */
export const visibleSolids = (map: HotelMap): Solid[] =>
  map.solids.filter((s) => inside(map.outline, (s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2));

export interface Projection {
  scale: number;
  width: number;
  height: number;
  at: (x: number, y: number) => Point;
  /** Heading on screen, in degrees clockwise from pointing right. */
  heading: (yaw: number) => number;
  /** The largest empty rectangle in the drawing's free corner, in pixels: above the corridor, or beside it in portrait. */
  corner: { top: number; width: number; height: number };
  /** The free strip on the far side of the corridor, measured from the lobby's edge. Landscape only. */
  strip: { left: number; top: number };
}

export function project(map: HotelMap, turn: Turn, width: number, height: number, pad: { top: number; right: number; bottom: number; left: number }): Projection {
  const world = boundsOf(map.outline.map(([x, y]) => ({ x, y })));
  const across = turn === 'landscape' ? world.x1 - world.x0 : world.y1 - world.y0;
  const down = turn === 'landscape' ? world.y1 - world.y0 : world.x1 - world.x0;
  const scale = Math.max(1, Math.min((width - pad.left - pad.right) / across, (height - pad.top - pad.bottom) / down));
  // Landscape hangs from the left margin; portrait from the right one, to leave the tall space for the text.
  const left = turn === 'landscape' ? pad.left : width - pad.right - across * scale;
  const bottom = height - pad.bottom;
  const at = turn === 'landscape'
    ? (x: number, y: number) => ({ x: left + (x - world.x0) * scale, y: bottom - (y - world.y0) * scale })
    : (x: number, y: number) => ({ x: left + (world.y1 - y) * scale, y: bottom - (x - world.x0) * scale });
  const heading = (yaw: number) => (turn === 'landscape' ? -yaw : -yaw - Math.PI / 2) * (180 / Math.PI);

  const drawn = map.outline.map(([x, y]) => at(x, y));
  const all = boundsOf(drawn);
  // Try a horizontal cut at every corner of the outline and keep the biggest rectangle that touches nothing.
  let corner = { top: 0, width: 0, height: 0 };
  for (const cut of new Set(drawn.map((p) => p.y))) {
    let reach = Infinity;
    drawn.forEach((a, i) => {
      const b = drawn[(i + 1) % drawn.length]!;
      const hit = turn === 'landscape'
        ? Math.min(a.y, b.y) < cut - 0.5
        : Math.max(a.y, b.y) > cut + 0.5;
      if (hit) reach = Math.min(reach, a.x, b.x);
    });
    const tall = turn === 'landscape' ? cut : height - cut;
    if (Number.isFinite(reach) && reach * tall > corner.width * corner.height) corner = { top: turn === 'landscape' ? 0 : cut, width: reach, height: tall };
  }
  const lobbyEdge = drawn.filter((p) => Math.abs(p.y - all.y1) < 0.5).reduce((far, p) => Math.max(far, p.x), 0);
  const beyondLobby = drawn.filter((p) => p.x > lobbyEdge + 1);
  const strip = { left: lobbyEdge, top: beyondLobby.length ? Math.max(...beyondLobby.map((p) => p.y)) : all.y1 };
  return { scale, width, height, at, heading, corner, strip };
}

// ------------------------------------------------------------------ the way to a door

const STEP = 0.2;

function distanceToBox(x: number, y: number, b: Box) {
  return Math.hypot(Math.max(b.x0 - x, 0, x - b.x1), Math.max(b.y0 - y, 0, y - b.y1));
}

function distanceToEdge(x: number, y: number, a: readonly number[], b: readonly number[]) {
  const dx = b[0]! - a[0]!;
  const dy = b[1]! - a[1]!;
  const t = Math.max(0, Math.min(1, ((x - a[0]!) * dx + (y - a[1]!) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(x - a[0]! - t * dx, y - a[1]! - t * dy);
}

/** A calm line through the middle of the free floor. For drawing only: Wren's own planner decides where it drives. */
export function wayBetween(map: HotelMap, from: Point, to: Point): Point[] {
  const world = boundsOf(map.outline.map(([x, y]) => ({ x, y })));
  const cols = Math.ceil((world.x1 - world.x0) / STEP) + 1;
  const rows = Math.ceil((world.y1 - world.y0) / STEP) + 1;
  const solids = visibleSolids(map);
  const room = new Float64Array(cols * rows);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const x = world.x0 + c * STEP;
      const y = world.y0 + r * STEP;
      if (!inside(map.outline, x, y)) continue;
      let free = Infinity;
      map.outline.forEach((a, i) => { free = Math.min(free, distanceToEdge(x, y, a, map.outline[(i + 1) % map.outline.length]!)); });
      for (const s of solids) free = Math.min(free, distanceToBox(x, y, s));
      room[r * cols + c] = free;
    }
  }
  const cell = (p: Point) => Math.round((p.y - world.y0) / STEP) * cols + Math.round((p.x - world.x0) / STEP);
  const start = cell(from);
  const goal = cell(to);
  const cost = new Float64Array(cols * rows).fill(Infinity);
  const back = new Int32Array(cols * rows).fill(-1);
  const waiting = new Map<number, number>([[start, 0]]);
  cost[start] = 0;
  while (waiting.size) {
    let here = -1;
    let least = Infinity;
    for (const [index, value] of waiting) if (value < least) { least = value; here = index; }
    waiting.delete(here);
    if (here === goal) break;
    const c0 = here % cols;
    const r0 = (here - c0) / cols;
    for (let dr = -1; dr <= 1; dr++) {
      for (let dc = -1; dc <= 1; dc++) {
        const c = c0 + dc;
        const r = r0 + dr;
        if ((!dr && !dc) || c < 0 || r < 0 || c >= cols || r >= rows) continue;
        const next = r * cols + c;
        if (room[next]! < 0.25 && next !== goal) continue;
        const total = least + Math.hypot(dr, dc) * STEP * (1 + 0.9 / Math.max(room[next]!, 0.1) ** 2);
        if (total < cost[next]!) { cost[next] = total; back[next] = here; waiting.set(next, total); }
      }
    }
  }
  if (!Number.isFinite(cost[goal]!)) return [from, to];
  let way: Point[] = [];
  for (let i = goal; i !== -1; i = back[i]!) way.push({ x: world.x0 + (i % cols) * STEP, y: world.y0 + Math.floor(i / cols) * STEP });
  way.reverse();
  way[0] = { x: from.x, y: from.y };
  way[way.length - 1] = { x: to.x, y: to.y };
  // Take the staircase out of the grid path.
  for (let pass = 0; pass < 12; pass++) {
    way = way.map((p, i) => i === 0 || i === way.length - 1 ? p : {
      x: (way[i - 1]!.x + 2 * p.x + way[i + 1]!.x) / 4,
      y: (way[i - 1]!.y + 2 * p.y + way[i + 1]!.y) / 4,
    });
  }
  return way;
}

/** What is left of a way for someone standing at `here`. */
export function restOfWay(way: Point[], here: Point): Point[] {
  let nearest = 0;
  let least = Infinity;
  way.forEach((p, i) => {
    const d = Math.hypot(p.x - here.x, p.y - here.y);
    if (d < least) { least = d; nearest = i; }
  });
  // Join a little ahead, so the line leaves Wren's nose smoothly.
  return [here, ...way.slice(Math.min(nearest + 3, way.length - 1))];
}

export const lengthOf = (way: Point[]) =>
  way.reduce((sum, p, i) => (i ? sum + Math.hypot(p.x - way[i - 1]!.x, p.y - way[i - 1]!.y) : 0), 0);

export function alongWay(way: Point[], distance: number): Pose {
  let left = distance;
  for (let i = 1; i < way.length; i++) {
    const a = way[i - 1]!;
    const b = way[i]!;
    const step = Math.hypot(b.x - a.x, b.y - a.y);
    if (left <= step || i === way.length - 1) {
      const t = step ? Math.min(1, left / step) : 0;
      return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t, yaw: Math.atan2(b.y - a.y, b.x - a.x) };
    }
    left -= step;
  }
  return { ...way[way.length - 1]!, yaw: 0 };
}
