// Shapes and calls of the hotel's web gateway.

export type Status =
  | 'received' | 'being_prepared' | 'on_the_way' | 'arrived'
  | 'delivered' | 'not_collected' | 'needs_staff' | 'cancelled';

export type RobotState =
  | 'DOCKED' | 'WAITING_FOR_LOAD' | 'UNDOCKING' | 'TRAVELLING' | 'VERIFYING'
  | 'WAITING_FOR_PICKUP' | 'RETURNING' | 'DOCKING' | 'NEEDS_HELP';

export interface MenuItem { id: string; name: string; detail: string; max: number }

export interface Menu {
  hotel_name: string;
  robot_name: string;
  max_items_per_order: number;
  pickup_timeout_s: number;
  items: MenuItem[];
}

export interface Pose { x: number; y: number; yaw: number }
/** Nobody may know yet where Wren is, just after a start. */
type MaybePose = { [k in keyof Pose]: number | null };
export type Wall = 'north' | 'south' | 'east' | 'west';
export interface Room { number: number; wall: Wall; door: { x: number; y: number }; stop: Pose }
export interface Solid { name: string; x0: number; x1: number; y0: number; y1: number }

export interface HotelMap {
  outline: [number, number][];
  rooms: Room[];
  dock: Pose;
  solids: Solid[];
}

export interface OrderItem { id: string; name: string; count: number }

export interface Order {
  id: string;
  room: number;
  items: OrderItem[];
  status: Status;
  placed_at: string;
  ahead: number;
  open: boolean;
}

export interface GuestState {
  type: 'state';
  order: Order | null;
  robot: MaybePose & { state: RobotState };
  distance_remaining: number | null;
  eta_s: number | null;
  pickup_seconds_left: number | null;
}

export interface StaffRobot extends MaybePose {
  state: RobotState;
  room: number | null;
  order_id: string | null;
  distance_remaining: number | null;
  eta_s: number | null;
  pickup_seconds_left: number | null;
  battery_percent: number | null;
  detail: string;
}

export interface StaffState { type: 'state'; orders: Order[]; robot: StaffRobot }

export const placeOf = (robot: MaybePose): Pose | null =>
  (robot.x === null || robot.y === null || robot.yaw === null ? null : (robot as Pose));

/** The gateway said no, in words a person can read. `code` is 'unreachable' when it did not answer at all. */
export class Refusal extends Error {
  readonly code: string;
  readonly status: number;
  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function call<T>(path: string, options: RequestInit = {}): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(path, { ...options, signal: AbortSignal.timeout(8000) });
  } catch {
    throw new Refusal('unreachable', 'That did not reach the desk. Please try again in a moment.', 0);
  }
  const body: any = await reply.json().catch(() => null);
  if (reply.ok) return body as T;
  throw new Refusal(
    body?.error ?? 'unreachable',
    body?.message ?? 'That did not reach the desk. Please try again in a moment.',
    reply.status,
  );
}

function post<T>(path: string, headers: Record<string, string>, body: unknown = {}): Promise<T> {
  return call<T>(path, {
    method: 'POST',
    headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

const segment = encodeURIComponent;

export function guestCalls(room: string, key: string) {
  const headers = { 'X-Room': room, 'X-Room-Key': key };
  return {
    menu: () => call<Menu>('/api/menu', { headers }),
    map: () => call<HotelMap>('/api/map', { headers }),
    current: () => call<{ order: Order | null }>('/api/orders/current', { headers }),
    order: (items: { id: string; count: number }[]) => post<{ order: Order }>('/api/orders', headers, { items }),
    collected: (id: string) => post<unknown>(`/api/orders/${segment(id)}/collected`, headers),
    cancel: (id: string) => post<unknown>(`/api/orders/${segment(id)}/cancel`, headers),
    socket: `/ws/room?room=${segment(room)}&key=${segment(key)}`,
  };
}

export type OrderAction = 'loaded' | 'cancel' | 'clear';

export const staffCalls = {
  menu: () => call<Menu>('/api/menu'),
  map: () => call<HotelMap>('/api/map'),
  login: (passcode: string) => post<unknown>('/api/staff/login', {}, { passcode }),
  logout: () => post<unknown>('/api/staff/logout', {}),
  orders: () => call<{ orders: Order[] }>('/api/staff/orders'),
  act: (id: string, action: OrderAction) => post<unknown>(`/api/staff/orders/${segment(id)}/${action}`, {}),
  retryDocking: () => post<unknown>('/api/staff/robot/retry_docking', {}),
  socket: '/ws/staff',
};
