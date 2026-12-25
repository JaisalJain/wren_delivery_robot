// The page between ordering and the end: the plan, with the sentence set in its empty corner.
import type { RefObject } from 'preact';
import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import { placeOf, Refusal, type GuestState, type HotelMap, type Menu, type Order } from '../api.ts';
import { bellReady, onBellReady, ring } from '../chime.ts';
import { useSize, useTurn } from '../hooks.ts';
import { project } from '../plan/geometry.ts';
import { Plan } from '../plan/Plan.tsx';
import { MainButton, TextButton } from '../ui.tsx';
import { capital, listed, LOST, tellGuest, timeOfDay } from '../words.ts';

interface Props {
  map: HotelMap;
  menu: Menu;
  room: number;
  order: Order;
  state: GuestState;
  lost: boolean;
  drawIn: boolean;
  doorRef: RefObject<SVGPathElement | null>;
  /** The arrival is opening over this page. */
  covered: boolean;
  onCancel: () => Promise<unknown>;
  onClose: (repeat: boolean) => void;
}

export function LiveView({ map, menu, room, order, state, lost, drawIn, doorRef, covered, onCancel, onClose }: Props) {
  const stage = useRef<HTMLElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const { width, height } = useSize(stage);
  const turn = useTurn();
  const [problem, setProblem] = useState('');
  const [bell, setBell] = useState(bellReady);
  useEffect(() => onBellReady(() => setBell(true)), []);

  const wall = map.rooms.find((r) => r.number === room)?.wall;
  const view = useMemo(() => {
    if (!width) return null;
    // Room for the wall line, and for the guest's own number when their door is at the far end.
    const far = wall === 'east' ? 74 : 11;
    return project(map, turn, width, height, turn === 'landscape'
      ? { top: 11, right: far, bottom: 11, left: 11 }
      : { top: 26 + far, right: 11, bottom: 11, left: 11 });
  }, [map, turn, width, height, wall]);

  // After Send order the button is gone, so the focus moves on to the new sentence.
  const drawn = view !== null;
  useEffect(() => { if (drawn && drawIn) title.current?.focus({ preventScroll: true }); }, [drawn]);

  const telling = lost ? LOST : tellGuest(order, state, menu, bell);
  const canCancel = order.status === 'received' || order.status === 'being_prepared';
  const cancel = async () => {
    setProblem('');
    try { await onCancel(); } catch (error) { setProblem(error instanceof Refusal ? error.message : ''); }
  };

  // The touch itself wakes the sound. Ring once, softly, so the guest knows what to listen for.
  const tryBell = () => setTimeout(() => { setBell(bellReady()); ring(0.12); }, 150);

  const named = (id: string) => (covered ? undefined : id);
  const across = turn === 'landscape';
  return (
    <section class={`live live-${turn}`} ref={stage} data-testid={order.open ? named('live') : undefined}>
      {view && (
        <Plan map={map} view={view} robot={placeOf(state.robot)} own={room} goal={order.status === 'on_the_way' && !lost ? room : null}
          stale={lost} drawIn={drawIn} doorRef={doorRef} quiet={covered} />
      )}
      {view && (
        <div class="telling" data-testid={lost ? named('connection-lost') : undefined} style={{ top: `${view.corner.top}px`, width: `${view.corner.width - 40}px` }}>
          <h1 ref={title} tabIndex={-1} aria-live="polite" data-testid={named('status-line')}>{telling.title}</h1>
          {telling.time && <p class="time" data-testid={named('time-left')}>{telling.time}</p>}
          {telling.note && <p class="note">{telling.note}</p>}
          {!order.open && !lost && (
            <div class="next">
              {order.status === 'not_collected'
                ? <>
                    <MainButton id="order-same-again" onClick={() => onClose(true)}>Order the same again</MainButton>
                    <TextButton id="order-again" onClick={() => onClose(false)}>Order something else</TextButton>
                  </>
                : <>
                    <TextButton id="order-again" onClick={() => onClose(false)}>Order something else</TextButton>
                    {/* One tap cancels, so one tap brings it back. */}
                    {order.status === 'cancelled' && <TextButton id="order-same-again" onClick={() => onClose(true)}>Order the same again</TextButton>}
                  </>}
            </div>
          )}
          {order.open && !bell && !lost && <TextButton id="bell" onClick={tryBell}>Ring a bell when {menu.robot_name} arrives</TextButton>}
        </div>
      )}
      {view && order.status !== 'cancelled' && (
        <div class="ordered" style={across
          ? { left: `${view.strip.left + 28}px`, top: `${view.strip.top + 18}px` }
          : { left: 0, bottom: 0, width: `${view.corner.width - 40}px` }}>
          <div class="ordered-what">
            <p class="ordered-items">{capital(listed(order.items))}</p>
            <p class="ordered-at">Ordered at {timeOfDay(order.placed_at)}</p>
          </div>
          {problem && <p class="problem" role="alert" data-testid="notice">{problem}</p>}
          {canCancel && <TextButton id="cancel-order" onClick={cancel} away={lost}>Cancel order</TextButton>}
        </div>
      )}
    </section>
  );
}
