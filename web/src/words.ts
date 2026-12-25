// Every sentence that changes with the delivery, in one place.
import type { GuestState, Menu, Order, StaffRobot } from './api.ts';

const NUMBERS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'];
export const inWords = (n: number) => NUMBERS[n] ?? String(n);
export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export const itemCount = (items: { count: number }[]) => items.reduce((sum, item) => sum + item.count, 0);
export const countOf = (n: number) => `${n} ${n === 1 ? 'item' : 'items'}`;

/** "still water × 2, bath towel". A number is never left alone at the start of a line. */
export const listed = (items: { name: string; count: number }[]) =>
  items.map((item) => `${item.name.charAt(0).toLowerCase()}${item.name.slice(1)}${item.count > 1 ? `\u00a0×\u00a0${item.count}` : ''}`).join(', ');

/** Short enough for one row of a list: three kinds by name, more than that as a number. */
export const briefly = (items: { name: string; count: number }[]) => (items.length > 3 ? countOf(itemCount(items)) : listed(items));

export const minutes = (seconds: number) => {
  const n = Math.round(seconds / 60);
  return n === 1 ? 'one minute' : `${inWords(n)} minutes`;
};

/** Time left, no more exact than anyone needs. */
export function timeLeft(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return '';
  if (seconds < 12) return 'A few seconds';
  if (seconds < 50) return 'Less than a minute';
  if (seconds < 90) return 'About a minute';
  return `About ${inWords(Math.round(seconds / 60))} minutes`;
}

export function clock(seconds: number) {
  const whole = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

export const timeOfDay = (iso: string) =>
  new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });

export function waited(iso: string, now = Date.now()) {
  const passed = Math.max(0, Math.floor((now - Date.parse(iso)) / 60000));
  if (passed < 1) return 'just now';
  if (passed < 60) return `${passed} min`;
  return `${Math.floor(passed / 60)} h ${passed % 60} min`;
}

export interface Telling { title: string; time?: string; note?: string }

/** What the guest reads between ordering and the end. Arrival has its own page. */
export function tellGuest(order: Order, live: GuestState | null, menu: Menu, bellReady: boolean): Telling {
  const wren = menu.robot_name;
  const robot = live?.robot.state;
  const bell = bellReady ? `A bell rings here when ${wren} is at your door.` : '';
  switch (order.status) {
    case 'received': {
      if (order.ahead > 0) {
        const n = order.ahead;
        const out = robot === 'UNDOCKING' || robot === 'TRAVELLING' || robot === 'VERIFYING' || robot === 'WAITING_FOR_PICKUP';
        return {
          title: `${capital(inWords(n))} ${n === 1 ? 'order is' : 'orders are'} ahead of yours.`,
          note: out ? `${wren} is delivering to another room first. ${bell}`.trim() : bell,
        };
      }
      if (robot === 'NEEDS_HELP') {
        return { title: 'Your order is next.', note: `Staff are seeing to ${wren} first. Your order keeps its place.` };
      }
      if (robot === 'RETURNING' || robot === 'DOCKING') {
        return { title: 'Your order is next.', note: `${wren} is on its way back to the desk to collect it. ${bell}` };
      }
      if (robot && robot !== 'DOCKED' && robot !== 'WAITING_FOR_LOAD') {
        return { title: 'Your order is next.', note: `${wren} is finishing another delivery first. ${bell}` };
      }
      return { title: 'The desk has your order.', note: bell };
    }
    case 'being_prepared':
      return { title: 'Your order is being packed.', note: `${wren} sets off as soon as it is loaded. ${bell}` };
    case 'on_the_way':
    case 'arrived': {
      if (robot === 'WAITING_FOR_LOAD' || robot === 'DOCKED' || robot === 'UNDOCKING') {
        return { title: `${wren} is setting off.`, time: timeLeft(live?.eta_s ?? null) };
      }
      if (robot === 'VERIFYING') {
        return { title: `${wren} is checking your room number.`, time: 'A few seconds' };
      }
      const eta = live?.eta_s ?? null;
      if (eta !== null && eta < 12) return { title: `${wren} is nearly at your door.`, time: timeLeft(eta) };
      return { title: `${wren} is on its way to you.`, time: timeLeft(eta) };
    }
    case 'delivered':
      return { title: 'With our compliments.', note: `${wren} is on its way back to the desk.` };
    case 'not_collected':
      return {
        title: `${wren} took your order back.`,
        note: `Nobody came to the door within ${minutes(menu.pickup_timeout_s)}. Order again whenever you like, and ${wren} will make another trip.`,
      };
    case 'needs_staff':
      return {
        title: 'A member of staff will bring your order.',
        note: `${wren} could not reach your door, so the desk is taking over. There is nothing you need to do.`,
      };
    case 'cancelled':
      return { title: 'Your order is cancelled.', note: 'Nothing is on its way to you.' };
  }
}

export const LOST: Telling = {
  title: 'This page has lost touch with the desk.',
  note: 'Your order is not affected. The page is reconnecting by itself.',
};

/**
 * Where Wren is and what it is doing, for staff. The delivery service writes a sentence of its own, which also knows about
 * blocked ways and tags that could not be read, so that one is used. What the slip already says is not repeated here.
 */
export function tellStaff(robot: StaffRobot, wren: string): Telling {
  if (robot.state === 'NEEDS_HELP') return { title: `${wren} has stopped here.` };
  const detail = robot.state === 'WAITING_FOR_LOAD' && robot.detail.startsWith('Load ') ? '' : robot.detail;
  const [first = '', ...rest] = (detail || ownWords(robot, wren)).split(/(?<=\.)\s+/);
  const waits = robot.state === 'WAITING_FOR_PICKUP' && robot.pickup_seconds_left !== null;
  const noTime = robot.state === 'DOCKING' || /\bis blocked\b/.test(detail);       // a driving time would read as the length of the wait
  return {
    title: first,
    note: rest.join(' '),
    time: waits ? `Waits another ${clock(robot.pickup_seconds_left!)}` : noTime ? '' : timeLeft(robot.eta_s),
  };
}

function ownWords(robot: StaffRobot, wren: string): string {
  const room = robot.room ? `room ${robot.room}` : 'the room';
  switch (robot.state) {
    case 'WAITING_FOR_LOAD': return `${wren} is at its dock, ready to load.`;
    case 'UNDOCKING': return `${wren} is leaving its dock.`;
    case 'TRAVELLING': return `${wren} is on its way to ${room}.`;
    case 'VERIFYING': return `${wren} is checking the tag at ${room}.`;
    case 'WAITING_FOR_PICKUP': return `${wren} is at ${room}, waiting for the guest.`;
    case 'RETURNING': return `${wren} is on its way home.`;
    case 'DOCKING': return `${wren} is docking.`;
    default: return `${wren} is at its dock.`;
  }
}
