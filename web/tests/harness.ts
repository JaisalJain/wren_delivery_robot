// Starts the mock gateway and a browser for the checks in this folder.
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type BrowserContextOptions, type Page } from 'playwright-core';
import type { Order, Pose, RobotState, Status } from '../src/api.ts';

export const PASSCODE = '246810';
export const web = join(dirname(fileURLToPath(import.meta.url)), '..');

export interface Scene {
  frozen?: boolean;
  orders?: Order[];
  robot?: Partial<Pose> & { state?: RobotState; room?: number | null; order_id?: string | null; battery_percent?: number | null; detail?: string };
  distance?: number | null;
  eta?: number | null;
  pickup?: number | null;
  refuse?: { status: number; error: string; message: string };
}

export async function startMock(speed = 4) {
  const port = 8200 + Math.floor(Math.random() * 700);
  const base = `http://localhost:${port}`;
  const mock = spawn(process.execPath, [join(web, 'mock', 'server.ts')], {
    env: { ...process.env, PORT: String(port), SPEED: String(speed) }, stdio: ['ignore', 'pipe', 'inherit'],
  });
  await once(mock.stdout, 'data');
  const tell = async (path: string, body: unknown) => {
    const reply = await fetch(base + path, { method: 'POST', body: JSON.stringify(body) });
    if (!reply.ok) throw new Error(`${path}: ${reply.status}`);
  };
  return {
    base,
    room: (number: number, key = 'demo') => `${base}/room/${number}?key=${key}`,
    scene: (scene: Scene) => tell('/mock/scene', scene),
    cut: (seconds: number, silent = false) => tell('/mock/cut', { seconds, silent }),
    stop: () => mock.kill(),
  };
}

export type Mock = Awaited<ReturnType<typeof startMock>>;

export const openBrowser = (): Promise<Browser> => chromium.launch({ channel: 'chrome' });

/** A page that remembers every request that leaves the hotel, and every error. */
export async function openPage(browser: Browser, base: string, options: BrowserContextOptions) {
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const strangers: string[] = [];
  const errors: string[] = [];
  page.on('request', (request) => { if (!request.url().startsWith(base)) strangers.push(request.url()); });
  page.on('pageerror', (error) => errors.push(String(error)));
  return { page, context, strangers, errors };
}

export async function signIn(page: Page, base: string, passcode = PASSCODE) {
  await page.goto(`${base}/staff`);
  await page.getByLabel('Staff passcode').fill(passcode);
  await page.getByRole('heading', { name: 'Waiting', exact: true }).waitFor();
}

let serial = 0;
const NAMES: Record<string, string> = {
  water_still: 'Still water', water_sparkling: 'Sparkling water', towel_bath: 'Bath towel', towel_hand: 'Hand towel',
  kit_dental: 'Dental kit', kit_shaving: 'Shaving kit', soap_shampoo: 'Shampoo and soap', slippers: 'Slippers', tea_box: 'Tea selection',
};

export function order(room: number, status: Status, items: Record<string, number>, more: Partial<Order> & { minutesAgo?: number } = {}): Order {
  const { minutesAgo = 3, ...rest } = more;
  return {
    id: `scene-${++serial}`, room, status,
    items: Object.entries(items).map(([id, count]) => ({ id, count, name: NAMES[id] ?? id })),
    placed_at: new Date(Date.now() - minutesAgo * 60_000).toISOString(),
    ahead: 0, open: ['received', 'being_prepared', 'on_the_way', 'arrived'].includes(status), ...rest,
  };
}
