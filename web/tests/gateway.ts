// Runs both pages against the real gateway and delivery service, with a pretend robot that can be told to misbehave.
// Every size is open at the same time, and every state is reached by using the pages, not by setting it.
//
//   npm run build
//   tools/simrun web -- node web/tests/gateway.ts [folder for the pictures]      from the top folder
import assert from 'node:assert/strict';
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { Page } from 'playwright-core';
import { openBrowser, openPage, signIn, web } from './harness.ts';

const port = process.env.HOTEL_WEB_PORT;
assert.ok(port, 'start this through tools/simrun, so that it has a port and an order log of its own');
const root = join(web, '..');
const folder = process.argv[2] ?? join(root, 'generated', 'web', 'gateway');
const base = `http://localhost:${port}`;
const SPEED = 5;
await mkdir(folder, { recursive: true });

const service = spawn('ros2', ['launch', 'hotel_delivery', 'fake_robot.launch.py', `speed:=${SPEED}`], { stdio: ['ignore', 'inherit', 'inherit'] });
const pause = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** Tells the pretend robot what to do wrong. On a busy computer `ros2` can give up looking before it has found the node. */
async function misbehave(name: string, value: string) {
  for (let left = 10; ; left--) {
    const { stdout, stderr } = spawnSync('ros2', ['param', 'set', '/fake_robot', name, value], { encoding: 'utf8' });
    if (stdout.includes('successful')) return;
    assert.ok(left > 0 && stderr.includes('Node not found'), `could not set ${name} to ${value}: ${stdout}${stderr}`);
    await pause(500);
  }
}
for (let i = 0; ; i++) {
  if (await fetch(`${base}/staff`).then((r) => r.ok, () => false)) break;
  assert.ok(i < 60, 'the gateway did not start');
  await pause(500);
}
// The gateway made these on its first start. They are never printed.
const access: { staff_passcode: string; rooms: Record<string, string> } = JSON.parse(execFileSync('python3', ['-c',
  'import json, yaml; print(json.dumps(yaml.load(open("config/access.local.yaml"), Loader=yaml.BaseLoader)))'], { cwd: root, encoding: 'utf8' }));

const browser = await openBrowser();
const GUEST = { '1180x820': [1180, 820], '1024x768': [1024, 768], '820x1180': [820, 1180] } as const;
const STAFF = { ...GUEST, '1440x900': [1440, 900] } as const;
const outside: string[] = [];
const errors: string[] = [];
const done: { check: string; seconds: number }[] = [];
type Pages = { size: string; page: Page }[];

async function open(sizes: Record<string, readonly [number, number]>, visit: (page: Page) => Promise<unknown>): Promise<Pages> {
  return Promise.all(Object.entries(sizes).map(async ([size, [width, height]]) => {
    const opened = await openPage(browser, base, { viewport: { width, height }, hasTouch: true });
    outside.push(...opened.strangers);
    opened.page.on('request', (r) => { if (!r.url().startsWith(base)) outside.push(r.url()); });
    opened.page.on('pageerror', (e) => errors.push(String(e)));
    await opened.page.addInitScript(() => { (window as any).bells = 0; window.addEventListener('bell', () => (window as any).bells++); });
    await visit(opened.page);
    return { size, page: opened.page };
  }));
}
const room = (number: number) => open(GUEST, (page) => page.goto(`${base}/room/${number}?key=${access.rooms[number]}`));
const close = (pages: Pages) => Promise.all(pages.map(({ page }) => page.context().close()));
const every = (pages: Pages, text: string, timeout = 60_000) =>
  Promise.all(pages.map(({ page }) => page.locator('.sheet:not([inert]), .arrival').getByText(text).first().waitFor({ timeout })));
const shoot = (pages: Pages, name: string) =>
  Promise.all(pages.map(({ size, page }) => page.screenshot({ path: join(folder, `${name}_${size}.png`) })));
const tap = (pages: Pages, name: string | RegExp) => pages[0]!.page.getByRole('button', { name }).first().tap();
const lastStaff = () => staff.at(-1)!.page;
const send = async () => { await lastStaff().getByRole('button', { name: 'Loaded, send Wren' }).click({ timeout: 90_000 }); };
async function step(check: string, body: () => Promise<void>) {
  const from = Date.now();
  await body();
  done.push({ check, seconds: (Date.now() - from) / 1000 });
  console.log(`ok   ${check} (${((Date.now() - from) / 1000).toFixed(1)} s)`);
}

let staff: Pages = [];
try {
  await step('sign in at four sizes', async () => {
    staff = await open(STAFF, (page) => signIn(page, base, access.staff_passcode));
    await every(staff, 'Nothing to load.');
    await shoot(staff, 'staff-nothing-to-do');
  });

  await step('room 105: order in three taps, load, travel, arrive, collect', async () => {
    const guest = await room(105);
    await every(guest, 'What may we bring you?');
    await shoot(guest, 'guest-order-empty');
    await tap(guest, /^Still water/);
    await tap(guest, /^Still water/);
    await tap(guest, /^Send order/);
    await every(guest, 'Your order is being packed.');
    await pause(1800);
    await shoot(guest, 'guest-prepared');
    await every(staff, 'Load for room');
    await shoot(staff, 'staff-load-now');
    await send();
    await every(guest, 'Wren is on its way to you.');
    await pause(5000);
    await shoot(guest, 'guest-travelling');
    await shoot(staff, 'staff-wren-out');
    await every(guest, 'Wren is at your door.');
    await pause(1500);
    await shoot(guest, 'guest-arrived');
    await shoot(staff, 'staff-at-the-door');
    assert.deepEqual(await Promise.all(guest.map(({ page }) => page.evaluate(() => (window as any).bells))), [1, 1, 1]);
    await tap(guest, 'Got it');
    await every(guest, 'With our compliments.');
    await pause(1500);
    await shoot(guest, 'guest-delivered');
    await close(guest);
  });

  await step('four rooms at once: everyone keeps their place, and nobody collects at 102', async () => {
    const [first, second, third, fourth] = [await room(102), await room(103), await room(107), await room(108)] as [Pages, Pages, Pages, Pages];
    await tap(first, /^Bath towel/); await tap(first, /^Send order/); await every(first, 'Ordered at');
    for (const item of [/^Still water/, /^Shampoo and soap/, /^Bath towel/, /^Shaving kit/, /^Slippers/, /^Tea selection/]) await tap(second, item);
    await tap(second, /^Send order/); await every(second, 'Ordered at');
    await tap(third, /^Tea selection/); await tap(third, /^Send order/); await every(third, 'Ordered at');
    await tap(fourth, /^Slippers/); await tap(fourth, /^Send order/); await every(fourth, 'Three orders are ahead of yours.');
    await every(third, 'Two orders are ahead of yours.');
    await shoot(third, 'guest-queue-two-ahead');
    await send();
    await every(staff, 'Get ready for room');
    await shoot(staff, 'staff-queue');
    await every(first, 'Wren took your order back.', 120_000);
    await every(second, 'Your order is next.').catch(() => every(second, 'One order is ahead of yours.'));
    await shoot(second, 'guest-queue-next');
    await shoot(first, 'guest-not-collected');
    await every(staff, 'Not collected at room');
    await shoot(staff, 'staff-not-collected');
    await tap(fourth, 'Cancel order');
    await every(fourth, 'Your order is cancelled.');
    await shoot(fourth, 'guest-cancelled');
    await every(staff, 'Load for room');
    await shoot(staff, 'staff-load-after-return');
    await lastStaff().getByRole('button', { name: 'Clear the order for room 102' }).click();
    await every(staff, 'Nothing has come back.');
    await send();
    await every(second, 'Wren is at your door.');
    await pause(1500);
    await shoot(second, 'guest-arrived-six-items');
    await tap(second, 'Got it');
    await send();
    await every(third, 'Wren is at your door.');
    await tap(third, 'Got it');
    await every(third, 'With our compliments.');
    await Promise.all([first, second, third, fourth].map(close));
    await every(staff, 'Wren is at its dock.');
  });

  await step('room 104: the way is blocked once, then the tag cannot be read, so staff take over', async () => {
    await misbehave('way_out', 'blocked:1');
    await misbehave('tag', 'none');
    await misbehave('docking', 'fail'); // for the way home; set early, because this robot is quick
    const guest = await room(104);
    await tap(guest, /^Sparkling water/);
    await tap(guest, /^Send order/);
    await send();
    await every(staff, 'is blocked');
    await shoot(staff, 'staff-way-blocked');
    await every(guest, 'A member of staff will bring your order.', 120_000);
    assert.deepEqual(await Promise.all(guest.map(({ page }) => page.evaluate(() => (window as any).bells))), [0, 0, 0], 'never said to have arrived');
    await shoot(guest, 'guest-needs-staff');
    await every(staff, 'Take by hand to room');
    await shoot(staff, 'staff-take-by-hand');
    await misbehave('tag', 'normal');
    await lastStaff().getByRole('button', { name: 'Done, clear it' }).click();
    await close(guest);
  });

  await step('docking fails, staff let it try again', async () => {
    await every(staff, 'Wren needs help.', 180_000);
    await shoot(staff, 'staff-needs-help');
    await misbehave('docking', 'normal');
    await lastStaff().getByRole('button', { name: 'Try docking again' }).click();
    await every(staff, 'Nothing to load.');
    await every(staff, 'Wren is at its dock.', 90_000);
  });

  await step('the gateway goes away in the middle of a trip and comes back', async () => {
    const guest = await room(106);
    await tap(guest, /^Tea selection/);
    await tap(guest, /^Send order/);
    await send();
    await every(guest, 'Wren is on its way to you.');
    const listening = execFileSync('ss', ['-ltnpH', `sport = :${port}`], { encoding: 'utf8' }).match(/pid=(\d+)/);
    assert.ok(listening);
    process.kill(Number(listening[1]), 'SIGKILL');
    await every(guest, 'This page has lost touch with the desk.', 10_000);
    await shoot(guest, 'guest-lost');
    await shoot(staff, 'staff-lost');
    await every(guest, 'Connected again', 60_000);
    await shoot(guest, 'guest-restored');
    await every(guest, 'Wren is at your door.', 90_000);
    await tap(guest, 'Got it');
    await every(guest, 'With our compliments.');
    await close(guest);
  });

  for (const number of [101, 108]) {
    await step(`room ${number}: one whole delivery`, async () => {
      const guest = await room(number);
      // The last order here was cancelled, and the page still says so.
      if (number === 108) { await every(guest, 'Your order is cancelled.'); await tap(guest, 'Order something else'); }
      await tap(guest, /^Hand towel/);
      await tap(guest, /^Send order/);
      await send();
      await every(guest, 'Wren is on its way to you.');
      await pause(4000);
      await shoot(guest, `guest-travelling-${number}`);
      await every(guest, 'Wren is at your door.', 90_000);
      await tap(guest, 'Got it');
      await every(guest, 'With our compliments.');
      await close(guest);
    });
  }

  await step('refusals: a second order for the same room, a wrong key, too many wrong passcodes', async () => {
    const headers = { 'X-Room': '105', 'X-Room-Key': access.rooms['105']!, 'Content-Type': 'application/json' };
    const place = () => fetch(`${base}/api/orders`, { method: 'POST', headers, body: '{"items":[{"id":"slippers","count":1}]}' });
    assert.equal((await place()).status, 200);
    const second = await place();
    assert.deepEqual([second.status, (await second.json()).error], [409, 'open_order_exists']);
    const wrong = await open(GUEST, (page) => page.goto(`${base}/room/105?key=wrong`));
    await every(wrong, 'This page opens from the iPad in your room.');
    await shoot(wrong, 'guest-bad-key');
    await close(wrong);
    const stranger = await open({ '1180x820': [1180, 820] }, (page) => page.goto(`${base}/staff`));
    const { page } = stranger[0]!;
    for (let i = 0; i < 6; i++) {
      await page.waitForFunction(() => document.querySelector('input')?.value === '' && document.activeElement?.id === 'passcode');
      await page.keyboard.type(access.staff_passcode === '000000' ? '000001' : '000000');
      await pause(300);
    }
    await every(stranger, 'wait half a minute');
    await shoot(stranger, 'staff-passcode-too-many');
    await close(stranger);
  });

  assert.deepEqual(outside, [], 'nothing is loaded from outside the hotel');
  assert.deepEqual(errors, [], 'no page had an error');
  console.log(`All ${done.length} checks passed against the real gateway.`);
} catch (error) {
  await shoot(staff, 'failed-staff').catch(() => {});
  let n = 0;
  for (const context of browser.contexts()) for (const page of context.pages()) await page.screenshot({ path: join(folder, `failed_${n++}.png`) }).catch(() => {});
  console.error(error);
  process.exitCode = 1;
} finally {
  await writeFile(join(folder, 'checks.json'), JSON.stringify({ speed: SPEED, passed: done, outside, errors }, null, 1));
  await browser.close();
  service.kill('SIGINT');
}
