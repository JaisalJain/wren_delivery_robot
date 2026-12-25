// A stand-in for the hotel's gateway, for working on the pages without ROS.
//
//   npm run build && npm run mock        then open http://localhost:8090/room/105?key=demo  and  /staff (passcode 246810)
//
// It answers the same calls as the real gateway and drives a pretend Wren through whole deliveries. Tests can freeze it in
// any state with POST /mock/scene, or cut the line with POST /mock/cut {"seconds": 5}. With "silent": true whatever is asked in that
// time is swallowed: no answer and no refusal, not even afterwards.
//   PORT   default 8090        SPEED   how much faster than life, default 4
import { execFileSync } from 'node:child_process';
import { createReadStream, existsSync } from 'node:fs';
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { dirname, extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';
import { WebSocketServer, type WebSocket } from 'ws';
import type { HotelMap, Menu, Order, Pose, RobotState, Status } from '../src/api.ts';
import { alongWay, lengthOf, wayBetween, type Point } from '../src/plan/geometry.ts';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const dist = process.env.DIST ?? join(here, '..', 'dist');
const KEY = 'demo';
const PASSCODE = '246810';

// Dimensions and names come from the same files the real gateway reads.
const hotel: { map: HotelMap; menu: Menu; speed: number } = JSON.parse(execFileSync('python3', ['-c', `
import json, sys, yaml
sys.path.insert(0, "tools")
from layout import load, derive
cfg = load(); d = derive(cfg); s = yaml.safe_load(open("config/service.yaml")); keep = ("name", "x0", "x1", "y0", "y1")
print(json.dumps({
  "map": {"outline": d["outline"], "dock": d["dock"]["docked"], "solids": [{k: b[k] for k in keep} for b in d["solids"]],
          "rooms": [{"number": n, "wall": r["wall"], "door": r["door"], "stop": r["stop"]} for n, r in d["rooms"].items()]},
  "menu": {"hotel_name": s["hotel_name"], "robot_name": s["robot_name"], "max_items_per_order": s["rules"]["max_items_per_order"],
           "pickup_timeout_s": s["rules"]["pickup_timeout_s"], "items": s["menu"]},
  "speed": cfg["robot"]["max_speed"] * 0.8}))`], { cwd: root, encoding: 'utf8' }));

const { map, menu } = hotel;
const speed = Number(process.env.SPEED ?? 4);

interface Robot extends Pose { state: RobotState; room: number | null; order_id: string | null; battery_percent: number | null; detail: string }
interface World {
  orders: Order[];
  robot: Robot;
  distance: number | null;
  eta: number | null;
  pickup: number | null;
  frozen: boolean;
}

const OPEN: Status[] = ['received', 'being_prepared', 'on_the_way', 'arrived'];
const KEPT: Status[] = ['not_collected', 'needs_staff'];

const atDock = (): Robot => ({ ...map.dock, state: 'DOCKED', room: null, order_id: null, battery_percent: 96, detail: '' });
const fresh = (): World => ({ orders: [], robot: atDock(), distance: null, eta: null, pickup: null, frozen: false });
let world = fresh();
let serial = 0;
let cutUntil = 0;
let silent = false;
let refuseNext: { status: number; error: string; message: string } | null = null;
let wrongTries = 0;
let lockedUntil = 0;

const tidy = () => {
  const open = world.orders.filter((o) => OPEN.includes(o.status));
  for (const order of world.orders) {
    order.open = OPEN.includes(order.status);
    if (!world.frozen) order.ahead = Math.max(0, open.indexOf(order));
  }
};

// ------------------------------------------------------------------ a pretend delivery

const ways = new Map<number, Point[]>();
const wayTo = (room: number) => {
  if (!ways.has(room)) ways.set(room, wayBetween(map, map.dock, map.rooms.find((r) => r.number === room)!.stop));
  return ways.get(room)!;
};
let gone = 0; // metres along the way
let timer = 0; // seconds spent in this state

function enter(state: RobotState) {
  world.robot.state = state;
  timer = 0;
}

const serving = () => world.orders.find((o) => o.id === world.robot.order_id);

function step(dt: number) {
  const { robot } = world;
  timer += dt;
  world.distance = world.eta = world.pickup = null;
  const way = robot.room ? wayTo(robot.room) : [];
  const total = lengthOf(way);
  if (robot.state === 'DOCKED') {
    const next = world.orders.find((o) => o.status === 'received');
    if (next && timer > 1) {
      next.status = 'being_prepared';
      Object.assign(robot, { room: next.room, order_id: next.id });
      enter('WAITING_FOR_LOAD');
    }
  } else if (robot.state === 'UNDOCKING' || robot.state === 'TRAVELLING') {
    gone = Math.min(total, gone + dt * (robot.state === 'UNDOCKING' ? 0.15 : hotel.speed));
    Object.assign(robot, alongWay(way, gone));
    if (robot.state === 'UNDOCKING' && gone > 0.7) enter('TRAVELLING');
    world.distance = total - gone;
    world.eta = world.distance / hotel.speed + 4;
    if (gone >= total) {
      robot.yaw = map.rooms.find((r) => r.number === robot.room)!.stop.yaw;
      enter('VERIFYING');
    }
  } else if (robot.state === 'VERIFYING') {
    world.distance = 0;
    world.eta = Math.max(0, 4 - timer);
    if (timer > 4) {
      serving()!.status = 'arrived';
      enter('WAITING_FOR_PICKUP');
    }
  } else if (robot.state === 'WAITING_FOR_PICKUP') {
    world.pickup = Math.max(0, menu.pickup_timeout_s - timer);
    if (world.pickup === 0) {
      serving()!.status = 'not_collected';
      enter('RETURNING');
    }
  } else if (robot.state === 'RETURNING') {
    gone = Math.max(0, gone - dt * hotel.speed);
    Object.assign(robot, alongWay(way, gone));
    robot.yaw += Math.PI;
    world.distance = gone;
    world.eta = gone / hotel.speed;
    if (gone < 0.7) enter('DOCKING');
  } else if (robot.state === 'DOCKING' && timer > 6) {
    Object.assign(robot, atDock());
    gone = 0;
    enter('DOCKED');
  }
  tidy();
}

// ------------------------------------------------------------------ what each side may see

const guestView = (room: number) => {
  const last = world.orders.filter((o) => o.room === room).at(-1) ?? null;
  const order = last && Date.now() - (cleared.get(last.id) ?? Infinity) < 600_000 / speed || !cleared.has(last?.id ?? '') ? last : null;
  const { x, y, yaw, state } = world.robot;
  const mine = !!order && order.open && world.robot.order_id === order.id;
  return {
    type: 'state', order, robot: { x, y, yaw, state },
    distance_remaining: mine ? world.distance : null, eta_s: mine ? world.eta : null, pickup_seconds_left: mine ? world.pickup : null,
  };
};
const staffOrders = () => world.orders.filter((o) => o.open || (KEPT.includes(o.status) && !cleared.has(o.id)));
/** When staff cleared an order. The room sees it for ten minutes more. */
const cleared = new Map<string, number>();
const staffView = () => ({
  type: 'state', orders: staffOrders(),
  robot: { ...world.robot, distance_remaining: world.distance, eta_s: world.eta, pickup_seconds_left: world.pickup },
});

// ------------------------------------------------------------------ calls

const say = (reply: ServerResponse, status: number, body: unknown, headers: Record<string, string> = {}) => {
  reply.writeHead(status, { 'Content-Type': 'application/json', ...headers });
  reply.end(JSON.stringify(body));
};
const refuse = (reply: ServerResponse, status: number, error: string, message: string) => say(reply, status, { error, message });

async function read(request: IncomingMessage): Promise<any> {
  let text = '';
  for await (const part of request) text += part;
  return text ? JSON.parse(text) : {};
}

const signedIn = (request: IncomingMessage) => (request.headers.cookie ?? '').includes('staff=yes');
const knownRoom = (room: unknown, key: unknown) => key === KEY && map.rooms.some((r) => r.number === Number(room));

function changeOrder(reply: ServerResponse, order: Order | undefined, action: string) {
  if (!order) return refuse(reply, 404, 'not_found', 'We cannot find that order.');
  const { robot } = world;
  const waiting = order.status === 'received' || order.status === 'being_prepared';
  if (action === 'cancel' && waiting) {
    order.status = 'cancelled';
    if (robot.order_id === order.id) Object.assign(robot, atDock());
  } else if (action === 'loaded' && order.status === 'being_prepared') {
    order.status = 'on_the_way';
    gone = 0;
    enter('UNDOCKING');
  } else if (action === 'collected' && order.status === 'arrived') {
    order.status = 'delivered';
    enter('RETURNING');
  } else if (action === 'clear' && KEPT.includes(order.status)) {
    cleared.set(order.id, Date.now());
  } else {
    return refuse(reply, 409, 'not_allowed_now', action === 'cancel'
      ? `${menu.robot_name} has already left with this order, so it can no longer be cancelled.`
      : 'That is not possible at the moment.');
  }
  tidy();
  speak();
  say(reply, 200, { order });
}

const KINDS: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2', '.svg': 'image/svg+xml',
};

const server = createServer(async (request, reply) => {
  const url = new URL(request.url ?? '/', 'http://hotel');
  const path = url.pathname;
  const posting = request.method === 'POST';

  if (path === '/mock/scene' && posting) {
    const scene = await read(request);
    world = { ...fresh(), frozen: true, ...scene, robot: { ...atDock(), ...scene.robot } };
    cleared.clear();
    if (!world.frozen) gone = 0;
    refuseNext = scene.refuse ?? null;
    wrongTries = lockedUntil = 0;
    tidy();
    speak();
    return say(reply, 200, {});
  }
  if (path === '/mock/cut' && posting) {
    const cut = await read(request);
    cutUntil = Date.now() + cut.seconds * 1000;
    silent = !!cut.silent;
    for (const client of [...guests.keys(), ...staff]) client.terminate();
    return say(reply, 200, {});
  }
  if (Date.now() < cutUntil) return silent ? undefined : request.socket.destroy();

  if (path === '/api/menu' || path === '/api/map') {
    if (!signedIn(request) && !knownRoom(request.headers['x-room'], request.headers['x-room-key'])) return refuse(reply, 403, 'bad_key', 'This page belongs to another room.');
    return say(reply, 200, path === '/api/menu' ? menu : map);
  }

  if (path === '/api/staff/login' && posting) {
    const { passcode } = await read(request);
    if (Date.now() < lockedUntil) return refuse(reply, 429, 'too_many_attempts', 'Too many tries. Please wait half a minute.');
    if (passcode === PASSCODE) { wrongTries = 0; return say(reply, 200, {}, { 'Set-Cookie': 'staff=yes; HttpOnly; SameSite=Strict; Path=/' }); }
    if (++wrongTries >= 5) { lockedUntil = Date.now() + 30000; wrongTries = 0; }
    return refuse(reply, 403, 'bad_key', 'That passcode is not right.');
  }
  if (path.startsWith('/api/staff/')) {
    if (!signedIn(request)) return refuse(reply, 401, 'not_signed_in', 'Please sign in again.');
    if (path === '/api/staff/logout') return say(reply, 200, {}, { 'Set-Cookie': 'staff=; Max-Age=0; Path=/' });
    if (path === '/api/staff/orders') return say(reply, 200, { orders: staffOrders() });
    if (path === '/api/staff/robot/retry_docking' && posting) {
      if (world.robot.state !== 'NEEDS_HELP') return refuse(reply, 409, 'not_allowed_now', `${menu.robot_name} does not need help at the moment.`);
      enter('DOCKING');
      world.robot.detail = '';
      speak();
      return say(reply, 200, {});
    }
    const [, id, action] = path.match(/^\/api\/staff\/orders\/([^/]+)\/(loaded|cancel|clear)$/) ?? [];
    if (id && action && posting) return changeOrder(reply, world.orders.find((o) => o.id === id), action);
  } else if (path.startsWith('/api/')) {
    const room = Number(request.headers['x-room']);
    if (!knownRoom(room, request.headers['x-room-key'])) return refuse(reply, 403, 'bad_key', 'This page belongs to another room.');
    if (path === '/api/orders/current') return say(reply, 200, { order: guestView(room).order });
    if (path === '/api/orders' && posting) {
      const { items = [] } = await read(request);
      if (refuseNext) { const no = refuseNext; refuseNext = null; return refuse(reply, no.status, no.error, no.message); }
      if (world.orders.some((o) => o.room === room && o.open)) return refuse(reply, 409, 'open_order_exists', 'An order for your room is already on its way.');
      const count = items.reduce((sum: number, i: { count: number }) => sum + i.count, 0);
      if (!count) return refuse(reply, 400, 'empty_order', 'Please choose at least one thing.');
      if (count > menu.max_items_per_order) return refuse(reply, 400, 'too_many_items', `${menu.robot_name} carries up to six items at a time.`);
      const named = items.map((i: { id: string; count: number }) => ({ ...i, name: menu.items.find((m) => m.id === i.id)?.name }));
      if (named.some((i: { name?: string }) => !i.name)) return refuse(reply, 400, 'unknown_item', 'One of those is no longer on the card.');
      const order: Order = { id: `order-${++serial}`, room, items: named, status: 'received', placed_at: new Date().toISOString(), ahead: 0, open: true };
      world.orders.push(order);
      tidy();
      speak();
      return say(reply, 201, { order });
    }
    const [, id, action] = path.match(/^\/api\/orders\/([^/]+)\/(collected|cancel)$/) ?? [];
    if (id && action && posting) return changeOrder(reply, world.orders.find((o) => o.id === id && o.room === room), action);
  } else if (/^\/(room\/\d+|staff)\/?$/.test(path) || path.startsWith('/assets/')) {
    const file = path.startsWith('/assets/') ? join(dist, normalize(path)) : join(dist, 'index.html');
    if (file.startsWith(dist) && existsSync(file)) {
      reply.writeHead(200, { 'Content-Type': KINDS[extname(file)] ?? 'application/octet-stream', 'Cache-Control': 'no-cache' });
      return createReadStream(file).pipe(reply);
    }
  }
  refuse(reply, 404, 'not_found', 'There is nothing here.');
});

// ------------------------------------------------------------------ live updates

const guests = new Map<WebSocket, number>();
const staff = new Set<WebSocket>();
const sockets = new WebSocketServer({ noServer: true });

server.on('upgrade', (request, socket, head) => {
  if (Date.now() < cutUntil) return silent ? undefined : socket.destroy();
  const url = new URL(request.url ?? '/', 'http://hotel');
  sockets.handleUpgrade(request, socket, head, (client) => {
    if (url.pathname === '/ws/staff') {
      if (!signedIn(request)) return client.close(4401, 'not_signed_in');
      staff.add(client);
    } else {
      const room = Number(url.searchParams.get('room'));
      if (!knownRoom(room, url.searchParams.get('key'))) return client.close(4403, 'bad_key');
      guests.set(client, room);
    }
    client.on('close', () => { guests.delete(client); staff.delete(client); });
    speak();
  });
});

function speak() {
  for (const [client, room] of guests) client.send(JSON.stringify(guestView(room)));
  const view = JSON.stringify(staffView());
  for (const client of staff) client.send(view);
}

setInterval(() => {
  if (!world.frozen) step(0.2 * speed);
  speak();
}, 200);

const port = Number(process.env.PORT ?? 8090);
server.listen(port, () => console.log(`Mock gateway on http://localhost:${port}/room/105?key=${KEY} and http://localhost:${port}/staff (passcode ${PASSCODE})`));
