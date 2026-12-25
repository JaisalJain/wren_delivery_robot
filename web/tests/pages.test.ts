// What the pages must do, checked in a real browser against the mock gateway.
//   npm run build && npm test
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import type { Browser, Page } from 'playwright-core';
import { openBrowser, openPage, order, signIn, startMock, type Mock } from './harness.ts';

const IPAD = { viewport: { width: 1180, height: 820 }, hasTouch: true };
const LAPTOP = { viewport: { width: 1440, height: 900 } };
let browser: Browser;
before(async () => { browser = await openBrowser(); });
after(async () => { await browser.close(); });

/** Runs against its own mock, so nothing leaks from one test into the next. */
const check = (name: string, speed: number, body: (mock: Mock) => Promise<void>) =>
  test(name, { timeout: 120_000 }, async () => {
    const mock = await startMock(speed);
    try { await body(mock); } finally { mock.stop(); }
  });

const heading = (page: Page) => page.locator('.sheet:not([inert]) h1, .arrival h1').innerText().then((text) => text.replace(/\s+/g, ' '));
const wren = (page: Page) => page.evaluate(() => {
  const [x, y] = document.querySelector('.wren')!.getAttribute('transform')!.match(/-?[\d.]+/g)!.map(Number);
  return { x: x!, y: y! };
});
const listenForBell = (page: Page) => page.addInitScript(() => {
  (window as any).bells = [];
  window.addEventListener('bell', (event) => (window as any).bells.push((event as CustomEvent).detail.audible));
});
const bells = (page: Page) => page.evaluate(() => (window as any).bells as boolean[]);

check('a whole delivery: three taps to order, staff send Wren, it arrives, the guest takes it', 8, async (mock) => {
  const guest = await openPage(browser, mock.base, IPAD);
  await listenForBell(guest.page);
  const staff = await openPage(browser, mock.base, LAPTOP);
  await guest.page.goto(mock.room(105));
  await signIn(staff.page, mock.base);

  let taps = 0;
  const tap = async (name: RegExp) => { taps++; await guest.page.getByRole('button', { name }).tap(); };
  await tap(/^Still water/);
  await tap(/^Still water/);
  await tap(/^Send order/);
  assert.equal(taps, 3);

  await staff.page.getByText('Load for room').waitFor();
  assert.match(await staff.page.locator('.slip').innerText(), /105\s+2\s+Still water/);
  assert.equal(await staff.page.locator('.main-button').count(), 1);
  assert.equal(await staff.page.title(), 'Load for room 105');
  await staff.page.getByRole('button', { name: 'Loaded, send Wren' }).click();

  await guest.page.getByText('Wren is on its way to you.').waitFor();
  await guest.page.locator('.arrival').waitFor({ timeout: 60_000 });
  assert.equal(await heading(guest.page), 'Wren is at your door.');
  assert.deepEqual(await bells(guest.page), [true], 'the bell rang once and could be heard');
  assert.match(await guest.page.locator('.countdown').innerText().then((t) => t.replace(/\s/g, '')), /^[12]:\d\d$/);
  await tap(/^Got it/);
  await guest.page.getByText('With our compliments.').waitFor();
  assert.deepEqual([...guest.strangers, ...staff.strangers, ...guest.errors, ...staff.errors], []);
  await guest.context.close();
  await staff.context.close();
});

check('nobody collects: a second bell at thirty seconds, then the order comes back and can be repeated', 12, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await listenForBell(page);
  const staff = await openPage(browser, mock.base, LAPTOP);
  await page.goto(mock.room(102));
  await page.getByRole('button', { name: /^Bath towel/ }).tap();
  await page.getByRole('button', { name: /^Send order/ }).tap();
  await signIn(staff.page, mock.base);
  await staff.page.getByRole('button', { name: 'Loaded, send Wren' }).click();
  await page.locator('.arrival').waitFor({ timeout: 60_000 });
  await page.getByText('Wren took your order back.').waitFor({ timeout: 60_000 });
  assert.deepEqual(await bells(page), [true, true]);
  await staff.page.getByText('Not collected at room').waitFor();
  await page.getByRole('button', { name: 'Order the same again' }).tap();
  assert.equal(await page.locator('.chosen .square').innerText(), '1');

  // It stays with staff, through a reload, until somebody clears it.
  await staff.page.reload();
  await staff.page.getByText('Not collected at room').waitFor();
  await staff.page.getByRole('button', { name: 'Clear the order for room 102' }).click();
  await staff.page.getByText('Nothing has come back.').waitFor();
  await context.close();
  await staff.context.close();
});

check('Wren moves evenly between five positions a second', 2, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  const now = order(105, 'on_the_way', { water_still: 1 });
  await mock.scene({ frozen: false, orders: [now], robot: { state: 'UNDOCKING', room: 105, order_id: now.id } });
  await page.goto(mock.room(105));
  await page.waitForTimeout(6000);
  const steps = await page.evaluate(() => new Promise<number[]>((done) => {
    const mark = document.querySelector('.wren')!;
    const at = () => mark.getAttribute('transform')!.match(/-?[\d.]+/g)!.map(Number) as [number, number];
    const found: number[] = [];
    let [x, y] = at();
    let time = performance.now();
    const frame = (now: number) => {
      const [nx, ny] = at();
      if (now > time) found.push(Math.hypot(nx - x, ny - y) / (now - time) * 1000);
      [x, y, time] = [nx, ny, now];
      if (found.length < 180) requestAnimationFrame(frame); else done(found);
    };
    requestAnimationFrame(frame);
  }));
  const moving = steps.filter((s) => s > 1).length / steps.length;
  const sorted = [...steps].sort((a, b) => a - b);
  const middle = sorted[Math.floor(sorted.length / 2)]!;
  console.log(`  frames with movement ${(moving * 100).toFixed(0)}%, speed on screen: middle ${middle.toFixed(0)} px/s, 95% of frames under ${sorted[Math.floor(sorted.length * 0.95)]!.toFixed(0)} px/s`);
  assert.ok(moving > 0.95, 'it moves in nearly every frame, not five times a second');
  assert.ok(sorted[Math.floor(sorted.length * 0.95)]! < middle * 2, 'no jumps');
  await context.close();
});

check('reduced motion: nothing animates, and Wren steps instead of gliding', 2, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, { ...IPAD, reducedMotion: 'reduce' });
  const now = order(105, 'on_the_way', { water_still: 1 });
  await mock.scene({ frozen: false, orders: [now], robot: { state: 'UNDOCKING', room: 105, order_id: now.id } });
  await page.goto(mock.room(105));
  await page.waitForTimeout(5000);
  const places = new Set<string>();
  const until = Date.now() + 4000;
  while (Date.now() < until) { places.add(JSON.stringify(await wren(page))); await page.waitForTimeout(40); }
  assert.ok(places.size >= 2 && places.size <= 4, `${places.size} places in four seconds`);
  const arrived = order(105, 'arrived', { water_still: 1 });
  await mock.scene({ orders: [arrived], robot: { x: 18.2, y: 0.1, state: 'WAITING_FOR_PICKUP', room: 105, order_id: arrived.id }, pickup: 100 });
  await page.locator('.arrival').waitFor();
  assert.equal(await page.evaluate(() => document.getAnimations().length), 0);
  await context.close();
});

check('the line drops and comes back', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  const now = order(105, 'on_the_way', { water_still: 1 });
  const scene = { orders: [now], robot: { x: 12, y: 0, yaw: 0, state: 'TRAVELLING' as const, room: 105, order_id: now.id }, eta: 40 };
  await mock.scene(scene);
  await page.goto(mock.room(105));
  await page.getByText('Wren is on its way').waitFor();
  const cutAt = Date.now();
  await mock.cut(5);
  await page.getByText('lost touch with the desk').waitFor();
  console.log(`  said so after ${((Date.now() - cutAt) / 1000).toFixed(1)} s`);
  assert.equal(await page.locator('.plan-stale').count(), 1);
  await page.getByText('Connected again').waitFor({ timeout: 15_000 });
  console.log(`  back ${((Date.now() - cutAt) / 1000 - 5).toFixed(1)} s after the line was`);
  assert.equal(await page.locator('.plan-stale').count(), 0);
  await context.close();
});

check('Got it, tapped while the line is down, still gets through', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  const now = order(105, 'arrived', { water_still: 1 });
  await mock.scene({ orders: [now], robot: { x: 18.2, y: 0.1, state: 'WAITING_FOR_PICKUP', room: 105, order_id: now.id }, pickup: 90 });
  await page.goto(mock.room(105));
  await page.locator('.arrival').waitFor();
  await mock.cut(4);
  await page.getByText('lost touch').waitFor();
  const before = await page.locator('.countdown').getAttribute('aria-label');
  await page.waitForTimeout(1500);
  assert.notEqual(await page.locator('.countdown').getAttribute('aria-label'), before, 'the countdown carries on by itself');
  await page.getByRole('button', { name: 'Got it' }).tap();
  await page.getByText('With our compliments.').waitFor({ timeout: 15_000 });
  await context.close();
});

check('the card keeps to the limits and shows a refusal without losing the order', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await mock.scene({ refuse: { status: 503, error: 'robot_unavailable', message: 'Wren is resting just now.' } });
  await page.goto(mock.room(105));
  const line = page.getByRole('button', { name: /^Still water/ });
  for (let i = 0; i < 6; i++) await line.tap();
  assert.equal(await page.locator('.chosen .square').innerText(), '4', 'four bottles at the most');
  await page.getByRole('button', { name: /^Bath towel/ }).tap();
  await page.getByRole('button', { name: /^Bath towel/ }).tap();
  await page.getByRole('button', { name: /^Slippers/ }).tap();
  assert.equal(await page.locator('.chosen').count(), 2, 'six things at the most');
  await page.getByRole('button', { name: 'One less: Bath towel' }).tap();
  await page.getByRole('button', { name: /^Send order/ }).tap();
  await page.getByText('Wren is resting just now.').waitFor();
  assert.equal(await page.locator('.chosen').count(), 2, 'the card is as it was');
  await context.close();
});

check('one tap cancels, one tap brings it back, and only until Wren has left', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await mock.scene({ orders: [order(105, 'being_prepared', { slippers: 1 })], robot: { state: 'WAITING_FOR_LOAD', room: 105 } });
  await page.goto(mock.room(105));
  await page.getByRole('button', { name: 'Cancel order' }).tap();
  await page.getByText('Your order is cancelled.').waitFor();
  await page.getByRole('button', { name: 'Order the same again' }).tap();
  assert.equal(await page.getByRole('button', { name: /^Slippers/ }).locator('.square').innerText(), '1', 'the card is filled in as before');
  await mock.scene({ orders: [order(105, 'on_the_way', { slippers: 1 })], robot: { x: 9, y: 0, state: 'TRAVELLING', room: 105 }, eta: 50 });
  await page.getByText('Wren is on its way').waitFor();
  assert.equal(await page.getByRole('button', { name: 'Cancel order' }).count(), 0);
  await context.close();
});

check('a guest can order with the keyboard alone', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await page.goto(mock.room(105));
  await page.locator('.line').first().waitFor();
  await page.keyboard.press('Tab');
  const ring = await page.evaluate(() => getComputedStyle(document.activeElement!).outlineStyle);
  assert.equal(ring, 'solid', 'the focus can be seen');
  await page.keyboard.press('Enter');
  for (let i = 0; i < 12 && !(await page.evaluate(() => document.activeElement?.textContent === 'Send order')); i++) await page.keyboard.press('Tab');
  await page.keyboard.press('Enter');
  await page.locator('.live').waitFor();
  await page.waitForFunction(() => document.activeElement?.tagName === 'H1', null, { timeout: 2000 }); // the new sentence has the focus
  await context.close();
});

check('staff: a job that went wrong, docking again, and signing out', 8, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, LAPTOP);
  await mock.scene({ orders: [order(107, 'needs_staff', { tea_box: 1 })], robot: { x: 1.6, y: -1.2, yaw: Math.PI, state: 'NEEDS_HELP', detail: 'Wren cannot dock.' } });
  await signIn(page, mock.base);
  assert.equal(await heading(page), 'Wren needs help.');
  assert.equal(await page.getByTestId('robot-state').getAttribute('data-state'), 'NEEDS_HELP');
  assert.equal(await page.locator('.main-button').count(), 1);
  await page.getByRole('button', { name: 'Try docking again' }).click();
  await page.getByText('Take by hand to room').waitFor();
  await page.getByRole('button', { name: 'Done, clear it' }).click();
  await page.getByText('Nothing has come back.').waitFor();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByLabel('Staff passcode').waitFor();
  await page.reload();
  await page.getByLabel('Staff passcode').waitFor();
  await context.close();
});

check('a wrong key and a wrong passcode are told apart from a lost connection', 4, async (mock) => {
  const guest = await openPage(browser, mock.base, IPAD);
  const sockets: string[] = [];
  guest.page.on('websocket', (socket) => sockets.push(socket.url()));
  await guest.page.goto(mock.room(105, 'wrong'));
  await guest.page.getByText('This page opens from the iPad in your room.').waitFor();
  await guest.page.waitForTimeout(3000);
  assert.deepEqual(sockets, [], 'it does not keep trying');
  const staff = await openPage(browser, mock.base, LAPTOP);
  await staff.page.goto(`${mock.base}/staff`);
  await staff.page.waitForFunction(() => document.activeElement?.id === 'passcode');
  await staff.page.keyboard.type('000000');
  await staff.page.getByText('That passcode is not right.').waitFor();
  await staff.page.waitForFunction(() => document.querySelector('input')?.value === '' && document.activeElement?.id === 'passcode');
  for (const digit of '246810') await staff.page.getByTestId(`pin-${digit}`).click(); // the pad this time
  await staff.page.getByText('Nothing to load.').waitFor();
  await guest.context.close();
  await staff.context.close();
});

check('controls that do not apply are not there', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await page.goto(mock.room(105));
  await page.getByTestId('item-slippers').waitFor();
  await page.getByTestId('place-order').tap();
  await page.getByText('Please choose something first.').waitFor(); // it answers, and sends nothing
  await page.getByTestId('item-slippers').tap();
  const staff = await openPage(browser, mock.base, LAPTOP);
  const now = order(105, 'being_prepared', { slippers: 1 });
  await mock.scene({ orders: [now, order(103, 'needs_staff', { tea_box: 1 }), order(104, 'received', { tea_box: 1 })], robot: { state: 'WAITING_FOR_LOAD', room: 105, order_id: now.id } });
  await signIn(staff.page, mock.base);
  assert.equal(await staff.page.getByTestId('order').count(), 3, 'one element for each order');
  assert.equal(await staff.page.getByTestId('retry-docking').count(), 0);
  const buttons = async (room: number) => {
    const found = [];
    for (const id of ['loaded', 'cancel', 'clear']) if (await staff.page.locator(`[data-testid=order][data-room="${room}"]`).getByTestId(id).isVisible()) found.push(id);
    return found;
  };
  assert.deepEqual([await buttons(105), await buttons(103), await buttons(104)], [['loaded', 'cancel'], ['clear'], ['cancel']]);
  await page.getByTestId('live').waitFor();
  await mock.cut(6);
  await staff.page.getByText('Not connected').waitFor();
  assert.deepEqual([await buttons(105), await buttons(103), await buttons(104)], [[], [], []], 'nothing can be done while the line is down');
  await page.getByTestId('connection-lost').waitFor();
  await context.close();
  await staff.context.close();
});

check('three clicks in the same moment send one order, and Wren once', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  const sent: string[] = [];
  page.on('request', (r) => { if (r.method() === 'POST') sent.push(new URL(r.url()).pathname); });
  await page.goto(mock.room(105));
  await page.getByTestId('item-slippers').tap();
  const hammer = (id: string) => `(() => { const b = document.querySelector('[data-testid=${id}]'); b.click(); b.click(); b.click(); })()`;
  await page.evaluate(hammer('place-order'));
  await page.getByTestId('live').waitFor();
  assert.equal(sent.length, 1);
  assert.equal(await page.getByTestId('notice').count(), 0, 'no complaint about their own order');
  const staff = await openPage(browser, mock.base, LAPTOP);
  staff.page.on('request', (r) => { if (r.url().endsWith('/loaded')) sent.push('loaded'); });
  await signIn(staff.page, mock.base);
  await ready(staff.page, id('loaded'));
  await staff.page.evaluate(hammer('loaded'));
  await page.getByTestId('time-left').waitFor();
  assert.deepEqual(sent.slice(1), ['loaded']);
  await context.close();
  await staff.context.close();
});

// ---------------------------------------------------------------- taps meant for what was there before

/** Everything the page sends, as "clear scene-3". */
const listenForPosts = (page: Page) => {
  const sent: string[] = [];
  page.on('request', (r) => { if (r.method() === 'POST') sent.push(new URL(r.url()).pathname.split('/').slice(-2).reverse().join(' ')); });
  return sent;
};
/** A finger does not wait until a button is ready, so this one does not either. */
async function touch(page: Page, selector: string) {
  const box = await page.locator(selector).first().boundingBox();
  if (box) await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
}
const ready = (page: Page, selector: string) => page.locator(`${selector}:not([aria-disabled=true])`).first().waitFor();
const MAIN = '.main-button';
const looks = async (page: Page) => {
  const seen = await page.locator(MAIN).evaluate((button) => {
    const { color, backgroundColor, boxShadow, opacity, visibility, filter } = getComputedStyle(button);
    return [color, backgroundColor, boxShadow, opacity, visibility, filter].join(' ');
  });
  assert.match(seen, /rgb.*visible/);
  return seen;
};
const id = (name: string) => `[data-testid=${name}]`;

check('staff: the second tap of two never presses the next slip’s button', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await signIn(page, mock.base);
  const sent = listenForPosts(page);
  const [first, second] = [order(107, 'needs_staff', { tea_box: 1 }), order(102, 'needs_staff', { slippers: 1 })];
  const [came, load] = [order(107, 'not_collected', { tea_box: 1 }), order(103, 'being_prepared', { slippers: 2 })];
  const scenes = [
    { name: 'two orders came back', scene: { orders: [first, second] }, once: [`clear ${first.id}`], next: `clear ${second.id}` },
    {
      name: 'one to load, one came back', once: [`loaded ${load.id}`], next: `clear ${came.id}`,
      scene: { orders: [came, load], robot: { state: 'WAITING_FOR_LOAD' as const, room: 103, order_id: load.id } },
    },
    {
      name: 'Wren stands at its dock and needs help', once: ['retry_docking robot'], next: `clear ${first.id}`,
      scene: { orders: [first], robot: { state: 'NEEDS_HELP' as const, detail: 'Wren cannot leave its dock.' } },
    },
  ];
  for (const { name, scene, once, next } of scenes) {
    for (const gap of [60, 150, 300, 500]) {
      await mock.scene({});
      await page.getByText('Nothing to load.').waitFor();
      await mock.scene(scene);
      await ready(page, MAIN);
      const before = await page.locator('.slip').innerText();
      sent.length = 0;
      await touch(page, MAIN);
      await page.waitForTimeout(gap);
      const resting = await looks(page);
      await touch(page, MAIN);
      await page.waitForTimeout(150);
      assert.deepEqual(sent, once, `${name}, ${gap} ms between the taps`);
      assert.notEqual(await page.locator('.slip').innerText(), before, 'another slip lies there now');
      await ready(page, MAIN);
      assert.equal(await looks(page), resting, 'nothing flashes');
      await touch(page, MAIN);
      await page.waitForTimeout(150);
      assert.deepEqual(sent, [...once, next], `${name}: a tap on what can be read now counts`);
    }
  }
  await context.close();
});

check('staff: in the lists a row that moves up is not pressed by the tap before', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await signIn(page, mock.base);
  const sent = listenForPosts(page);
  const back = [order(107, 'not_collected', { tea_box: 1 }), order(102, 'not_collected', { slippers: 1 }), order(101, 'needs_staff', { slippers: 1 })];
  const waits = order(106, 'received', { tea_box: 1 });
  await mock.scene({ orders: [...back, waits] });
  await ready(page, id('clear'));
  await touch(page, id('clear'));
  await page.getByRole('button', { name: 'Clear the order for room 107' }).waitFor({ state: 'detached' });
  await touch(page, id('clear'));
  await page.waitForTimeout(150);
  assert.deepEqual(sent, [`clear ${back[0]!.id}`]);
  await page.getByRole('button', { name: 'Clear the order for room 102' }).tap(); // this one waits until it is ready
  await page.getByRole('button', { name: 'Clear the order for room 102' }).waitFor({ state: 'detached' });
  assert.deepEqual(sent, [`clear ${back[0]!.id}`, `clear ${back[1]!.id}`]);
  // The question before a cancellation has to be read, too.
  await ready(page, id('cancel'));
  await touch(page, id('cancel'));
  await page.locator(id('cancel-yes')).waitFor();
  await touch(page, id('cancel-yes'));
  await page.waitForTimeout(150);
  assert.equal(sent.length, 2);
  await page.locator(id('cancel-yes')).tap();
  await page.getByText('No orders are waiting.').waitFor();
  assert.equal(sent[2], `cancel ${waits.id}`);
  await context.close();
});

check('guest: two quick taps order once, cancel once, choose nothing, and never say Got it', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  await mock.scene({});
  const sent = listenForPosts(page);
  await page.goto(mock.room(105));
  await page.getByTestId('item-slippers').tap();
  await touch(page, id('place-order'));
  await page.locator(id('cancel-order')).waitFor();
  await touch(page, id('cancel-order'));
  await page.waitForTimeout(200);
  assert.deepEqual(sent, ['orders api'], 'the order was not cancelled by the second tap');
  await page.getByTestId('cancel-order').tap();
  await page.locator(id('order-same-again')).waitFor();
  await touch(page, id('order-same-again'));
  await page.waitForTimeout(200);
  assert.equal(await heading(page), 'Your order is cancelled.');
  await page.getByTestId('order-again').tap();
  await page.locator(id('item-slippers')).waitFor();
  await touch(page, id('item-slippers'));
  await page.waitForTimeout(200);
  assert.equal(await page.locator('.chosen').count(), 0, 'nothing was chosen by the second tap');
  await page.getByTestId('item-slippers').tap();
  assert.equal(await page.locator('.chosen').count(), 1);
  // Wren arrives just as the guest touches the plan.
  const now = order(105, 'arrived', { water_still: 1 });
  sent.length = 0;
  await mock.scene({ orders: [now], robot: { x: 18.2, y: 0.1, state: 'WAITING_FOR_PICKUP', room: 105, order_id: now.id }, pickup: 90 });
  await page.locator('.arrival').waitFor();
  await touch(page, id('collected'));
  await page.waitForTimeout(200);
  assert.deepEqual(sent, []);
  await page.getByTestId('collected').tap();
  await page.getByText('With our compliments.').waitFor();
  await context.close();
});

// ---------------------------------------------------------------- when the line is down

check('the line is down when the time at the door ends: the page no longer says that Wren is there', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  const now = order(105, 'arrived', { water_still: 1 });
  const at = { x: 18.2, y: 0.1, room: 105, order_id: now.id };
  await mock.scene({ orders: [now], robot: { ...at, state: 'WAITING_FOR_PICKUP' }, pickup: 5 });
  await page.goto(mock.room(105));
  await page.locator('.arrival').waitFor();
  assert.equal(await page.title(), 'Wren is at your door');
  await mock.cut(12);
  await page.getByTestId('connection-lost').waitFor();
  assert.equal(await heading(page), 'Wren is at your door.', 'there is still time');
  assert.ok(await page.getByTestId('collected').isVisible());
  await page.getByText('Wren may have left.').waitFor({ timeout: 6000 });
  assert.doesNotMatch(await page.locator('body').innerText(), /at your door|Take your things|Got it/);
  assert.doesNotMatch(await page.title(), /at your door/);
  assert.equal(await page.getByTestId('collected').isVisible(), false);
  assert.match(await page.getByTestId('connection-lost').innerText(), /reconnecting by itself/);
  await mock.scene({ orders: [{ ...now, status: 'not_collected', open: false }], robot: { ...at, state: 'RETURNING' } });
  await page.getByText('Wren took your order back.').waitFor({ timeout: 15_000 });
  await context.close();
});

check('a connection that nobody answers is given up after five seconds', 4, async (mock) => {
  const { page, context } = await openPage(browser, mock.base, IPAD);
  const now = order(105, 'on_the_way', { water_still: 1 });
  await mock.scene({ orders: [now], robot: { x: 12, y: 0, state: 'TRAVELLING', room: 105, order_id: now.id }, eta: 40 });
  await page.goto(mock.room(105));
  await page.getByText('Wren is on its way').waitFor();
  const from = Date.now();
  // Every attempt made in this time stays without an answer, also later. Long enough for one that starts after the page has said so.
  await mock.cut(4.5, true);
  await page.getByText('lost touch with the desk').waitFor();
  await page.getByText('Connected again').waitFor({ timeout: 20_000 });
  const took = (Date.now() - from) / 1000;
  console.log(`  connected again ${took.toFixed(1)} s after the line went dead for 4.5 s`);
  assert.ok(took < 10, `${took} s`);
  await context.close();
});

check('with the line down for long, the last guest’s order goes from the page', 4, async (mock) => {
  for (const status of ['needs_staff', 'delivered'] as const) {
    const { page, context } = await openPage(browser, mock.base, IPAD);
    await page.clock.install();
    await mock.scene({ orders: [order(105, status, { tea_box: 1 })] });
    await page.goto(mock.room(105));
    await page.getByText('Tea selection').waitFor();
    await mock.cut(60);
    await page.clock.runFor(4000);
    await page.getByText('lost touch').waitFor();
    assert.equal(await page.locator(id('place-order')).count(), 0);
    await page.clock.runFor(10 * 60_000 + 15_000);
    await page.getByText('What may we bring you?').waitFor();
    assert.equal(await page.locator('.ordered').count(), 0);
    await mock.cut(0);
    await context.close();
  }
});
