import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import '../styles/staff.css';
import { placeOf, Refusal, staffCalls, type HotelMap, type Menu, type Order, type OrderAction, type StaffState } from '../api.ts';
import { useSize, useTick } from '../hooks.ts';
import { useLive } from '../live.ts';
import { project } from '../plan/geometry.ts';
import { Plan } from '../plan/Plan.tsx';
import { AskFirst, RestAfter, TextButton } from '../ui.tsx';
import { briefly, capital, tellStaff, waited } from '../words.ts';
import { Passcode } from './Passcode.tsx';
import { Slip } from './Slip.tsx';
import { tagged } from './tagged.ts';

export function Staff() {
  // null while finding out whether this screen is signed in already.
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [hotel, setHotel] = useState<{ menu: Menu; map: HotelMap } | null>(null);

  useEffect(() => {
    if (signedIn === false) return;
    let stop = false;
    let timer: number | undefined;
    const load = async () => {
      try {
        await staffCalls.orders();
        const [menu, map] = await Promise.all([staffCalls.menu(), staffCalls.map()]);
        if (stop) return;
        setHotel({ menu, map });
        setSignedIn(true);
      } catch (error) {
        if (stop) return;
        if (error instanceof Refusal && error.code === 'not_signed_in') return setSignedIn(false);
        timer = window.setTimeout(load, 2000);
      }
    };
    void load();
    return () => { stop = true; clearTimeout(timer); };
  }, [signedIn]);

  if (signedIn === false) return <Passcode onOpen={() => setSignedIn(true)} />;
  if (!hotel) return <div class="sheet" />;
  return <Desk menu={hotel.menu} map={hotel.map} onSignedOut={() => { setHotel(null); setSignedIn(false); }} />;
}

function Desk({ menu, map, onSignedOut }: { menu: Menu; map: HotelMap; onSignedOut: () => void }) {
  const { state, link, restored } = useLive<StaffState>(staffCalls.socket);
  const [problem, setProblem] = useState('');
  useEffect(() => { if (link === 'refused') onSignedOut(); }, [link]);

  const lost = link !== 'live';
  const act = async (work: () => Promise<unknown>) => {
    setProblem('');
    try {
      await work();
    } catch (error) {
      if (error instanceof Refusal && error.code === 'not_signed_in') return onSignedOut();
      setProblem(error instanceof Refusal ? error.message : 'That did not go through. Please try again.');
    }
  };
  const change = (order: Order, action: OrderAction) => act(() => staffCalls.act(order.id, action));

  const loading = state?.orders.find((o) => o.status === 'being_prepared');
  const needsHelp = state?.robot.state === 'NEEDS_HELP';
  useEffect(() => {
    document.title = needsHelp ? `${menu.robot_name} needs help` : loading ? `Load for room ${loading.room}` : `${menu.hotel_name}, service desk`;
  }, [needsHelp, loading?.id]);

  if (!state) return <div class="sheet" />;
  const { robot, orders } = state;
  const waiting = orders.filter((o) => o.status === 'received' || (needsHelp && o.status === 'being_prepared'));
  const back = orders.filter((o) => o.status === 'needs_staff' || o.status === 'not_collected');
  const battery = robot.battery_percent;

  return (
    <div class={`sheet desk${lost ? ' desk-lost' : ''}`} data-testid="board">
      <header class="letterhead">
        <span class="hotel-name">{menu.hotel_name}</span>
        <span class="notice" role="status">
          {lost ? 'Not connected. This is how things were a moment ago. Reconnecting by itself.' : restored ? 'Connected again' : ''}
        </span>
        {battery !== null && <span class={battery < 20 ? 'battery low' : 'battery'}>Battery {Math.round(battery)}%</span>}
        <TextButton id="sign-out" onClick={() => act(async () => { await staffCalls.logout(); onSignedOut(); })}>Sign out</TextButton>
      </header>
      <main class="desk-main">
        <Slip menu={menu} robot={robot} loading={loading} waiting={waiting} back={back} lost={lost} problem={problem}
          onOrder={change} onRetry={() => act(staffCalls.retryDocking)} />
        <Floor map={map} menu={menu} state={state} lost={lost} />
        {/* A row that goes lets the next one move up under the finger. Upright, another slip above moves the whole list. */}
        <RestAfter about={[needsHelp ? 'help' : loading?.id, ...[...waiting, ...back].map((o) => `${o.id} ${o.status}`)].join()}>
          <Queue waiting={waiting} back={back} lost={lost} onOrder={change} />
        </RestAfter>
      </main>
    </div>
  );
}

function Floor({ map, menu, state, lost }: { map: HotelMap; menu: Menu; state: StaffState; lost: boolean }) {
  const stage = useRef<HTMLElement>(null);
  const { width, height } = useSize(stage);
  const { robot } = state;
  const view = useMemo(
    () => (width ? project(map, 'landscape', width, height, { top: 10, right: 60, bottom: 34, left: 10 }) : null),
    [map, width, height],
  );
  const going = robot.room && ['WAITING_FOR_LOAD', 'UNDOCKING', 'TRAVELLING', 'VERIFYING', 'WAITING_FOR_PICKUP'].includes(robot.state);
  const telling = tellStaff(robot, menu.robot_name);
  const carrying = state.orders.find((o) => o.status === 'on_the_way' || o.status === 'arrived');
  return (
    <section class="where" ref={stage}>
      {view && (
        <>
          <Plan map={map} view={view} robot={placeOf(robot)} goal={going && !lost ? robot.room : null} stale={lost} />
          <div class="telling" data-testid="robot-state" data-state={robot.state} style={{ width: `${view.corner.width - 28}px` }}>
            <h2>{telling.title}</h2>
            {telling.time && <p class="time">{telling.time}</p>}
            {telling.note && <p class="note">{telling.note}</p>}
            {carrying && <p class="note" {...tagged(carrying)}>Carrying {briefly(carrying.items)}</p>}
          </div>
        </>
      )}
    </section>
  );
}

function Queue({ waiting, back, lost, onOrder }: {
  waiting: Order[]; back: Order[]; lost: boolean; onOrder: (order: Order, action: OrderAction) => void;
}) {
  const now = useTick(15_000);
  return (
    <div class={`queue${waiting.length && !back.length ? ' mostly-waiting' : ''}${back.length && !waiting.length ? ' mostly-back' : ''}`}>
      <section>
        <h2>Waiting{waiting.length > 0 && <span aria-hidden="true">{waiting.length}</span>}</h2>
        {waiting.length === 0 && <p class="none">No orders are waiting.</p>}
        <ul>
          {waiting.map((order) => (
            <li key={order.id} {...tagged(order)}>
              <span class="room-number">{order.room}</span>
              <span class="what">{capital(briefly(order.items))}</span>
              <span class="when">{waited(order.placed_at, now)}</span>
              <AskFirst id="cancel" question="Cancel it?" yes="Yes" no="No" label={`Cancel the order for room ${order.room}`} away={lost}
                onYes={() => onOrder(order, 'cancel')}>Cancel</AskFirst>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>Came back{back.length > 0 && <span aria-hidden="true">{back.length}</span>}</h2>
        {back.length === 0 && <p class="none">Nothing has come back.</p>}
        <ul>
          {back.map((order) => (
            <li key={order.id} {...tagged(order)}>
              <span class="room-number">{order.room}</span>
              <span class="what">
                <em class={order.status}>{order.status === 'needs_staff' ? 'Take it by hand' : 'Not collected'}</em>
                {capital(briefly(order.items))}
              </span>
              <span class="when">{waited(order.placed_at, now)}</span>
              <TextButton id="clear" label={`Clear the order for room ${order.room}`} away={lost} onClick={() => onOrder(order, 'clear')}>Clear</TextButton>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
