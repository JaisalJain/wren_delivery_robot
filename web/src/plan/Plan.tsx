// The hotel's floor as a fine-line plan, with Wren moving on it.
import type { RefObject } from 'preact';
import { useEffect, useMemo, useRef } from 'preact/hooks';
import type { HotelMap, Pose } from '../api.ts';
import { useStill } from '../hooks.ts';
import { recessOf, restOfWay, visibleSolids, wayBetween, type Box, type Point, type Projection } from './geometry.ts';

/** Positions arrive five times a second. Drawing this far behind leaves room to move evenly between two of them. */
const BEHIND_MS = 260;
const STEP_WHEN_STILL_MS = 2000;

/** Wren from above, nose to the right: square back, rounded front. Drawn larger than life, so it can be seen from a bed. */
const BODY = 'M-17 -14 H4 C15 -14 21 -7 21 0 C21 7 15 14 4 14 H-17 Q-20 14 -20 11 V-11 Q-20 -14 -17 -14 Z';

const OUTWARD = { north: Math.PI / 2, south: -Math.PI / 2, east: 0, west: Math.PI } as const;

/** Wall thickness on paper, in metres, so that walls standing back to back meet as they do in the building. */
const WALL_M = 0.18;

const pathOf = (points: Point[], close = false) =>
  points.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join('') + (close ? 'Z' : '');

interface Props {
  map: HotelMap;
  view: Projection;
  robot: Pose | null;
  /** The guest's own room. Without it every door is numbered, for staff. */
  own?: number;
  /** The room Wren is going to, if a line should show the way. */
  goal: number | null;
  /** The position is old: show where Wren was, not where it is. */
  stale: boolean;
  /** Draw the plan line by line, once. */
  drawIn?: boolean;
  doorRef?: RefObject<SVGPathElement | null>;
  /** Already covered by another page. */
  quiet?: boolean;
}

export function Plan({ map, view, robot, own, goal, stale, drawIn, doorRef, quiet }: Props) {
  const mark = useRef<SVGGElement>(null);
  const rest = useRef<SVGPathElement>(null);
  const still = useStill();

  const drawing = useMemo(() => {
    const boxPath = (b: Box) =>
      pathOf([view.at(b.x0, b.y0), view.at(b.x1, b.y0), view.at(b.x1, b.y1), view.at(b.x0, b.y1)], true);
    return {
      outline: pathOf(map.outline.map(([x, y]) => view.at(x, y)), true),
      solids: visibleSolids(map).map((s) => ({ name: s.name, path: boxPath(s) })),
      rooms: map.rooms.map((room) => {
        const recess = recessOf(map, room);
        const middle = view.at((recess.x0 + recess.x1) / 2, (recess.y0 + recess.y1) / 2);
        const turn = (view.heading(OUTWARD[room.wall]) * Math.PI) / 180;
        return { number: room.number, recess: boxPath(recess), middle, out: { x: Math.cos(turn), y: Math.sin(turn) } };
      }),
    };
  }, [map, view]);

  const way = useMemo(() => {
    const room = map.rooms.find((r) => r.number === goal);
    return room ? wayBetween(map, map.dock, room.stop) : null;
  }, [map, goal]);

  const end = way && view.at(way.at(-1)!.x, way.at(-1)!.y);

  useGlide(robot, stale, still, (pose) => {
    const at = view.at(pose.x, pose.y);
    mark.current?.setAttribute('transform', `translate(${at.x.toFixed(2)} ${at.y.toFixed(2)}) rotate(${view.heading(pose.yaw).toFixed(1)})`);
    if (rest.current) rest.current.setAttribute('d', way ? pathOf(restOfWay(way, pose).map((p) => view.at(p.x, p.y))) : '');
  }, [view, way]);

  const small = view.scale < 38;
  return (
    <svg class={`plan${drawIn ? ' plan-draws' : ''}${stale ? ' plan-stale' : ''}`} width={view.width} height={view.height}
      viewBox={`0 0 ${view.width} ${view.height}`} data-testid={quiet ? undefined : 'map'} role="img" aria-label="Plan of the floor, showing where Wren is">
      <path class="wall-edge" d={drawing.outline} style={{ strokeWidth: `${2 * WALL_M * view.scale + 2.6}px` }} />
      <path class="wall" d={drawing.outline} style={{ strokeWidth: `${2 * WALL_M * view.scale}px` }} />
      <path class="floor" d={drawing.outline} pathLength={1} />
      <g class="furniture">{drawing.solids.map((s) => <path key={s.name} d={s.path} pathLength={1} />)}</g>
      {drawing.rooms.map((room) => {
        const mine = room.number === own;
        if (own !== undefined && !mine) return null;
        const away = (mine ? 44 : small ? 24 : 27) + Math.abs(room.out.x) * (mine ? 10 : 6);
        return (
          <g key={room.number} class={mine ? 'door door-own' : `door${room.number === goal ? ' door-goal' : ''}`}>
            <path d={room.recess} ref={mine ? doorRef : undefined} />
            <text x={room.middle.x + room.out.x * away} y={room.middle.y + room.out.y * away}
              text-anchor="middle" dominant-baseline="central">{room.number}</text>
          </g>
        );
      })}
      <path class="way" ref={rest} />
      {end && <circle class="way-end" cx={end.x} cy={end.y} r={4} />}
      <g class="wren" data-testid={quiet ? undefined : 'wren'} ref={mark} style={robot ? undefined : { display: 'none' }}>
        <g transform={`scale(${Math.max(0.62, Math.min(1, view.scale / 42)).toFixed(2)})`}><path d={BODY} /><circle r={6} /></g>
      </g>
    </svg>
  );
}

/** Moves the mark evenly between positions. With reduced motion it steps now and then instead. */
function useGlide(robot: Pose | null, stale: boolean, still: boolean, draw: (pose: Pose) => void, deps: unknown[]) {
  const trail = useRef<(Pose & { t: number })[]>([]);
  const latest = useRef(draw);
  latest.current = draw;
  const shown = useRef<Pose | null>(null);

  useEffect(() => {
    if (!robot || stale) return;
    const list = trail.current;
    const last = list.at(-1);
    // A long gap or a leap is a new start, not a journey.
    if (last && (performance.now() - last.t > 1500 || Math.hypot(last.x - robot.x, last.y - robot.y) > 2)) list.length = 0;
    list.push({ x: robot.x, y: robot.y, yaw: robot.yaw, t: performance.now() });
    if (list.length > 12) list.shift();
  }, [robot, stale]);

  useEffect(() => {
    let frame = 0;
    let lastStep = -Infinity;
    const show = (pose: Pose) => {
      const old = shown.current;
      if (old && Math.abs(old.x - pose.x) + Math.abs(old.y - pose.y) + Math.abs(old.yaw - pose.yaw) < 1e-4) return;
      shown.current = pose;
      latest.current(pose);
    };
    const tick = (now: number) => {
      frame = requestAnimationFrame(tick);
      const list = trail.current;
      const last = list.at(-1);
      if (!last) return;
      if (still) {
        if (now - lastStep >= STEP_WHEN_STILL_MS) { lastStep = now; show(last); }
        return;
      }
      const when = now - BEHIND_MS;
      const next = list.findIndex((p) => p.t >= when);
      if (next <= 0) return show(next === 0 ? list[0]! : last);
      const a = list[next - 1]!;
      const b = list[next]!;
      const k = (when - a.t) / (b.t - a.t || 1);
      const swing = Math.atan2(Math.sin(b.yaw - a.yaw), Math.cos(b.yaw - a.yaw));
      show({ x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, yaw: a.yaw + swing * k });
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [still]);

  // The drawing itself changed size or goal: put the mark back at once.
  useEffect(() => {
    const pose = shown.current ?? robot;
    if (pose) latest.current(pose);
  }, deps);
}
