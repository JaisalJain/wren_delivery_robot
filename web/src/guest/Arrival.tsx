// Wren is at the door. The paper gives way to the corridor's runner, and its ochre edge is the time left.
import type { RefObject } from 'preact';
import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import type { Menu, Order } from '../api.ts';
import { ring } from '../chime.ts';
import { useSize } from '../hooks.ts';
import { Items, MainButton, RestAfter } from '../ui.tsx';
import { clock, minutes } from '../words.ts';

const REMIND_AT_S = 30;
const INSET = 20;

interface Props {
  menu: Menu;
  order: Order;
  secondsLeft: number | null;
  lost: boolean;
  door: RefObject<SVGPathElement | null>;
  onCollected: () => Promise<unknown>;
}

export function Arrival({ menu, order, secondsLeft, lost, door, onCollected }: Props) {
  const field = useRef<HTMLElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const { width, height } = useSize(field);
  const left = useCountdown(secondsLeft, menu.pickup_timeout_s, lost);
  const [taken, setTaken] = useState(false);
  const reminded = useRef(left <= REMIND_AT_S);
  const wren = menu.robot_name;
  /** The time is up and the line is down. Wren has probably gone, but nobody could say so. */
  const over = lost && left === 0;
  useEffect(() => { document.title = over ? menu.hotel_name : `${wren} is at your door`; }, [over]);

  // Open out from the guest's own door on the plan.
  useLayoutEffect(() => {
    const from = door.current?.getBoundingClientRect();
    if (from && field.current) {
      const edges = [from.top, innerWidth - from.right, innerHeight - from.bottom, from.left];
      field.current.style.setProperty('--from', `inset(${edges.map((e) => `${Math.max(0, e).toFixed(0)}px`).join(' ')})`);
      field.current.classList.add('opens');
    }
    title.current?.focus({ preventScroll: true });
    ring();
  }, []);

  useEffect(() => {
    if (left > REMIND_AT_S || reminded.current || taken) return;
    reminded.current = true;
    ring(0.12);
  }, [left]);

  // A tap made while the line is down is not forgotten: it is sent again until it gets through or the page moves on.
  useEffect(() => {
    if (!taken) return;
    let stop = false;
    const tell = () => { onCollected().catch(() => { if (!stop) setTimeout(tell, 1500); }); };
    tell();
    return () => { stop = true; };
  }, [taken]);

  const share = Math.max(0, Math.min(1, left / menu.pickup_timeout_s));
  const w = width - INSET * 2;
  const h = height - INSET * 2;
  return (
    <main class="arrival" ref={field} data-testid="arrival">
      {width > 0 && (
        <svg class="edge" width={width} height={height} aria-hidden="true">
          <rect x={INSET} y={INSET} width={w} height={h} />
          <rect class="edge-left" x={INSET} y={INSET} width={w} height={h} pathLength={1} style={{ strokeDasharray: `${share} 1` }} />
        </svg>
      )}
      <div role="alert"><h1 ref={title} tabIndex={-1} data-testid="status-line">{over ? `${wren} may have left.` : `${wren} is at your door.`}</h1></div>
      <div class="arrival-foot">
        <div class="shelf">
          <p>
            {!over ? 'Your things are on its shelf. Take them, then tap Got it.'
              : taken ? 'Thank you. This page tells the desk as soon as it is connected again.'
              : `The time is up. If you have not taken these, ${wren} is bringing them back to the desk.`}
          </p>
          <Items items={order.items} />
        </div>
        <div class="leaving">
          <p class="countdown" role="timer" data-testid="countdown" aria-label={`${clock(left)} left`}>
            {[...clock(left)].map((sign, i) => <span key={i} class={sign === ':' ? 'colon' : 'digit'}>{sign}</span>)}
          </p>
          <p class="leaving-note" data-testid={lost ? 'connection-lost' : undefined}>
            {over ? 'This page has lost touch with the desk. It is reconnecting by itself.'
              : lost ? 'This page has lost touch with the desk. Take your things as usual.'
              : `${wren} waits ${minutes(menu.pickup_timeout_s)}, then takes your order back.`}
          </p>
          {/* This page opens by itself, so the first tap on it may have been meant for the plan. */}
          <RestAfter about={over ? 'over' : 'here'}>
            <MainButton id="collected" onGreen ready={!over} onClick={() => setTaken(true)} busy={taken}>{taken ? 'Thank you' : 'Got it'}</MainButton>
          </RestAfter>
        </div>
      </div>
    </main>
  );
}

/** Follows the gateway's clock, and carries on by itself while the line is down. */
function useCountdown(secondsLeft: number | null, whole: number, lost: boolean) {
  const known = useRef({ left: secondsLeft ?? whole, at: performance.now() });
  const [, tick] = useState(0);
  useEffect(() => {
    if (secondsLeft !== null) known.current = { left: secondsLeft, at: performance.now() };
  }, [secondsLeft]);
  useEffect(() => {
    if (!lost) return;
    const timer = setInterval(() => tick((n) => n + 1), 250);
    return () => clearInterval(timer);
  }, [lost]);
  if (!lost && secondsLeft !== null) return secondsLeft;
  return Math.max(0, known.current.left - (performance.now() - known.current.at) / 1000);
}
