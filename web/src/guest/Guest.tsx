import type { ComponentChildren } from 'preact';
import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import '../styles/guest.css';
import { guestCalls, Refusal, type GuestState, type HotelMap, type Menu, type Order } from '../api.ts';
import { useRest, useTick } from '../hooks.ts';
import { useLive } from '../live.ts';
import { Resting } from '../ui.tsx';
import { Arrival } from './Arrival.tsx';
import { LiveView } from './LiveView.tsx';
import { OrderCard } from './OrderCard.tsx';

/** How long the page keeps showing how an order ended before the card comes back by itself. */
const KEEP_MS = { delivered: 3 * 60_000, cancelled: 60_000 } as Partial<Record<Order['status'], number>>;
/** The gateway takes an order away ten minutes after it is over. With the line down it cannot, so the page does the same by itself. */
const UNHEARD_MS = 10 * 60_000;
const SEEN = 'solenne.ended';

/** When this iPad first saw that an order had ended, or that the guest has read it. Survives a reload. */
function endedAt(order: Order): number {
  const saved = JSON.parse(localStorage.getItem(SEEN) ?? 'null') as { id: string; at: number } | null;
  if (saved?.id === order.id) return saved.at;
  // An iPad that has just been set up should not thank anyone for something that came an hour ago.
  const stale = (order.status === 'delivered' || order.status === 'cancelled') && Date.now() - Date.parse(order.placed_at) > 60 * 60_000;
  const at = stale ? 0 : Date.now();
  localStorage.setItem(SEEN, JSON.stringify({ id: order.id, at }));
  return at;
}
const putAway = (order: Order) => localStorage.setItem(SEEN, JSON.stringify({ id: order.id, at: 0 }));

export function Guest({ room, roomKey }: { room: string; roomKey: string }) {
  const calls = useMemo(() => guestCalls(room, roomKey), [room, roomKey]);
  const [hotel, setHotel] = useState<{ menu: Menu; map: HotelMap } | null>(null);
  const [denied, setDenied] = useState(!room || !roomKey);
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    if (denied) return;
    let stop = false;
    let timer: number | undefined;
    const load = async () => {
      try {
        // The key first: with a wrong one there is nothing else to show.
        await calls.current();
        const [menu, map] = await Promise.all([calls.menu(), calls.map()]);
        if (!stop) setHotel({ menu, map });
      } catch (error) {
        if (stop) return;
        if (error instanceof Refusal && error.code === 'bad_key') return setDenied(true);
        setSlow(true);
        timer = window.setTimeout(load, 2000);
      }
    };
    void load();
    return () => { stop = true; clearTimeout(timer); };
  }, [calls, denied]);

  const { state, link, restored } = useLive<GuestState>(hotel ? calls.socket : null);

  if (denied || link === 'refused') return <Denied />;
  if (!hotel || !state) return <Opening room={room} slow={slow} />;
  return <InRoom room={room} calls={calls} hotel={hotel} state={state} lost={link !== 'live'} restored={restored} />;
}

interface InRoomProps {
  room: string;
  calls: ReturnType<typeof guestCalls>;
  hotel: { menu: Menu; map: HotelMap };
  state: GuestState;
  lost: boolean;
  restored: boolean;
}

function InRoom({ room, calls, hotel, state, lost, restored }: InRoomProps) {
  const { menu, map } = hotel;
  // What the gateway just answered counts until the live line has caught up with it.
  const [answered, setAnswered] = useState<{ order: Order; at: number } | null>(null);
  const [again, setAgain] = useState<Order | null>(null);
  const [justSent, setJustSent] = useState(false);
  const [, redraw] = useState(0);
  useTick(15_000); // while the line is down nothing else makes this page look at the clock
  const heard = useRef(Date.now());
  if (!lost) heard.current = Date.now();
  const door = useRef<SVGPathElement>(null);

  const ahead = answered && state.order?.id !== answered.order.id && Date.now() - answered.at < 3000;
  const order = ahead ? answered.order : state.order;

  // An order that ended is shown for a while, or until the guest puts it away.
  let ended = false;
  if (order && !order.open) {
    const keep = KEEP_MS[order.status] ?? Infinity;
    const since = endedAt(order);
    ended = since === 0 || Date.now() - since > keep || Date.now() - heard.current > UNHEARD_MS;
  }

  const send = async (items: { id: string; count: number }[]) => {
    // Noted before asking, because the live line can bring the new order sooner than the answer does.
    setJustSent(true);
    try {
      const { order: placed } = await calls.order(items);
      setAnswered({ order: placed, at: Date.now() });
      setAgain(null);
    } catch (error) {
      setJustSent(false);
      throw error;
    }
  };
  const close = (repeat: boolean) => {
    if (!order) return;
    putAway(order);
    setAgain(repeat ? order : null);
    setJustSent(false);
    redraw((n) => n + 1);
  };

  const arrived = order?.status === 'arrived';
  const showCard = !order || ended;
  // Cancel order must not take the second tap on Send order, nor the card the second tap on Order something else.
  const resting = useRest(showCard ? 'card' : `${order.id} ${order.open ? 'open' : order.status}`, false);
  useEffect(() => { document.title = arrived ? `${menu.robot_name} is at your door` : menu.hotel_name; }, [arrived]);

  // The plan stays underneath for a moment while the green opens over it.
  const [covered, setCovered] = useState(false);
  useEffect(() => {
    if (!arrived) { setCovered(false); return; }
    const timer = setTimeout(() => setCovered(true), 1200);
    return () => clearTimeout(timer);
  }, [arrived]);

  return (
    <>
      {!covered && (
        <Sheet room={room} name={menu.hotel_name} notice={restored ? 'Connected again' : ''} hidden={arrived}>
          <Resting.Provider value={resting}>
            {showCard
              ? <OrderCard key={again?.id ?? 'new'} menu={menu} room={room} start={again?.items ?? []} lost={lost} onSend={send} />
              : <LiveView key={order.id} map={map} menu={menu} room={Number(room)} order={order} state={state} lost={lost}
                  drawIn={justSent} doorRef={door} covered={arrived} onCancel={() => calls.cancel(order.id)} onClose={close} />}
          </Resting.Provider>
        </Sheet>
      )}
      {arrived && (
        <Arrival key={order.id} menu={menu} order={order} secondsLeft={state.pickup_seconds_left} lost={lost}
          door={door} onCollected={() => calls.collected(order.id)} />
      )}
    </>
  );
}

/** The sheet of paper every page but the arrival is printed on. */
export function Sheet({ room, name, notice = '', hidden = false, children }: {
  room?: string; name: string; notice?: string; hidden?: boolean; children: ComponentChildren;
}) {
  return (
    <div class="sheet" inert={hidden}>
      <header class="letterhead">
        <span class="hotel-name">{name}</span>
        <span class="notice" role="status">{notice}</span>
        {room && <span class="room-name">Room {room}</span>}
      </header>
      <main>{children}</main>
    </div>
  );
}

function Opening({ room, slow }: { room: string; slow: boolean }) {
  return (
    <Sheet room={room} name="The Solenne">
      <section class="message">
        {slow && <><h1>One moment.</h1><p>This page is waiting for an answer from the desk. It keeps trying by itself.</p></>}
      </section>
    </Sheet>
  );
}

function Denied() {
  return (
    <Sheet name="The Solenne">
      <section class="message" data-testid="bad-key">
        <h1 data-testid="status-line">This page opens from the iPad in your room.</h1>
        <p>The link you used does not belong to a room. Please use the iPad beside your bed, or ask at the desk in the lift lobby.</p>
      </section>
    </Sheet>
  );
}
