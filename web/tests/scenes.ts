// Every state of both pages, frozen so it can be looked at.
import type { Page } from 'playwright-core';
import { order, type Mock, type Scene } from './harness.ts';

export interface Shot {
  name: string;
  room?: number;
  staff?: boolean;
  key?: string;
  scene: () => Scene;
  /** What the person does before the picture is taken. */
  act?: (page: Page, mock: Mock) => Promise<void>;
}

const SMALL = { water_still: 2 };
const USUAL = { water_still: 2, towel_bath: 1 };
const SIX = { water_still: 1, soap_shampoo: 1, towel_bath: 1, kit_shaving: 1, slippers: 1, tea_box: 1 };

const HALFWAY = { x: 13.4, y: 0.05, yaw: 0, state: 'TRAVELLING' as const };
const HOME = { x: 9.5, y: 0, yaw: Math.PI, state: 'RETURNING' as const };
const AT_105 = { x: 18.2, y: 0.1, yaw: Math.PI / 2 };
const AT_107 = { x: 21.9, y: 3.6, yaw: 0 };

const tap = (page: Page, name: RegExp) => page.getByRole('button', { name }).click();

export const shots: Shot[] = [
  { name: 'guest-order-empty', scene: () => ({}) },
  {
    name: 'guest-order-chosen', scene: () => ({}),
    act: async (page) => { await tap(page, /^Still water/); await tap(page, /^Still water/); await tap(page, /^Hand towel/); },
  },
  {
    name: 'guest-order-full', scene: () => ({}),
    act: async (page) => {
      for (const item of [/^Still water/, /^Shampoo and soap/, /^Bath towel/, /^Shaving kit/, /^Slippers/, /^Tea selection/, /^Tea selection/]) await tap(page, item);
    },
  },
  {
    name: 'guest-order-refused',
    scene: () => ({ refuse: { status: 503, error: 'robot_unavailable', message: 'Wren cannot take requests at the moment. Please try again shortly.' } }),
    act: async (page) => { await tap(page, /^Still water/); await tap(page, /^Send order/); await page.getByRole('alert').waitFor(); },
  },
  {
    name: 'guest-order-lost', scene: () => ({}),
    act: async (page, mock) => { await tap(page, /^Still water/); await mock.cut(20); await page.getByText('lost touch').waitFor(); },
  },
  { name: 'guest-queue-two-ahead', scene: () => ({ orders: [order(105, 'received', USUAL, { ahead: 2, minutesAgo: 14 })], robot: { ...HALFWAY, room: 103 } }) },
  { name: 'guest-queue-next', scene: () => ({ orders: [order(105, 'received', USUAL)], robot: HOME }) },
  { name: 'guest-queue-long-wait', scene: () => ({ orders: [order(105, 'received', SIX, { ahead: 3, minutesAgo: 74 })], robot: { ...HALFWAY, room: 103 } }) },
  { name: 'guest-prepared', scene: () => ({ orders: [order(105, 'being_prepared', USUAL)], robot: { state: 'WAITING_FOR_LOAD', room: 105 } }) },
  {
    name: 'guest-order-nothing-chosen', scene: () => ({}),
    act: (page) => tap(page, /^Send order/),
  },
  travelling('guest-travelling', 105, USUAL, { ...HALFWAY, room: 105 }, 74),
  travelling('guest-travelling-far-room', 108, SIX, { ...HALFWAY, room: 108 }, 166),
  travelling('guest-checking-door', 105, USUAL, { ...AT_105, state: 'VERIFYING', room: 105 }, 3),
  arrived('guest-arrived', 105, SMALL, AT_105, 103),
  arrived('guest-arrived-six-items', 107, SIX, AT_107, 28),
  { name: 'guest-delivered', scene: () => ({ orders: [order(105, 'delivered', USUAL)], robot: HOME }) },
  { name: 'guest-not-collected', scene: () => ({ orders: [order(105, 'not_collected', USUAL)], robot: HOME }) },
  { name: 'guest-needs-staff', scene: () => ({ orders: [order(105, 'needs_staff', USUAL)], robot: HOME }) },
  { name: 'guest-cancelled', scene: () => ({ orders: [order(105, 'cancelled', USUAL)] }) },
  {
    ...travelling('guest-lost', 105, USUAL, { ...HALFWAY, room: 105 }, 74),
    act: async (page, mock) => { await mock.cut(20); await page.getByText('lost touch').waitFor(); },
  },
  {
    ...travelling('guest-restored', 105, USUAL, { ...HALFWAY, room: 105 }, 74),
    act: async (page, mock) => { await mock.cut(3); await page.getByText('lost touch').waitFor(); await page.getByText('Connected again').waitFor(); },
  },
  {
    ...arrived('guest-arrived-lost', 105, SMALL, AT_105, 80),
    act: async (page, mock) => { await mock.cut(20); await page.getByText('lost touch').waitFor(); },
  },
  {
    ...arrived('guest-arrived-lost-and-over', 105, SMALL, AT_105, 4),
    act: async (page, mock) => { await mock.cut(20); await page.getByText('may have left').waitFor(); },
  },
  { name: 'guest-bad-key', key: 'wrong', scene: () => ({}) },

  { name: 'staff-passcode', staff: true, key: 'none', scene: () => ({}) },
  {
    name: 'staff-passcode-wrong', staff: true, key: 'none', scene: () => ({}),
    act: async (page) => {
      for (let i = 0; i < 6; i++) await page.getByTestId('pin-1').click();
      await page.getByText('not right').waitFor();
      await page.getByTestId('pin-2').click();
      await page.getByTestId('pin-4').click();
    },
  },
  {
    name: 'staff-passcode-too-many', staff: true, key: 'none', scene: () => ({}),
    act: async (page) => {
      for (let i = 0; i < 6; i++) { await page.getByLabel('Staff passcode').fill('111111'); await page.waitForFunction(() => document.querySelector('input')?.value === ''); await page.waitForTimeout(120); }
      await page.getByText('half a minute').waitFor();
    },
  },
  { name: 'staff-nothing-to-do', staff: true, scene: () => ({}) },
  {
    name: 'staff-load-now', staff: true,
    scene: () => {
      const now = order(105, 'being_prepared', USUAL, { minutesAgo: 2 });
      return { orders: [now, order(107, 'received', { tea_box: 1 }, { minutesAgo: 1, ahead: 1 })], robot: { state: 'WAITING_FOR_LOAD', room: 105, order_id: now.id } };
    },
  },
  {
    name: 'staff-load-busy', staff: true,
    scene: () => {
      const now = order(102, 'being_prepared', SIX, { minutesAgo: 9 });
      return {
        orders: [now, order(107, 'received', { tea_box: 1, slippers: 2 }, { minutesAgo: 6 }), order(108, 'received', SIX, { minutesAgo: 4 }), order(104, 'received', SMALL, { minutesAgo: 0 }),
          order(103, 'not_collected', { towel_bath: 2 }, { minutesAgo: 16 })],
        robot: { state: 'WAITING_FOR_LOAD', room: 102, order_id: now.id },
      };
    },
  },
  {
    name: 'staff-rush', staff: true,
    scene: () => {
      const now = order(101, 'being_prepared', SIX, { minutesAgo: 22 });
      return {
        orders: [now, ...[102, 104, 105, 106, 108].map((room, i) => order(room, 'received', i % 2 ? SIX : USUAL, { minutesAgo: 19 - i * 4 })),
          order(103, 'not_collected', { towel_bath: 2 }, { minutesAgo: 41 }), order(107, 'needs_staff', SIX, { minutesAgo: 75 })],
        robot: { state: 'WAITING_FOR_LOAD', room: 101, order_id: now.id },
      };
    },
  },
  {
    name: 'staff-wren-out', staff: true,
    scene: () => {
      const out = order(105, 'on_the_way', USUAL);
      return { orders: [out, order(107, 'received', { tea_box: 1, water_sparkling: 2 }, { minutesAgo: 2 })], robot: { ...HALFWAY, room: 105, order_id: out.id, battery_percent: 81 }, eta: 74, distance: 6 };
    },
  },
  {
    name: 'staff-way-blocked', staff: true,
    scene: () => {
      const out = order(105, 'on_the_way', SIX);
      return { orders: [out], robot: { ...HALFWAY, room: 105, order_id: out.id, battery_percent: 79, detail: 'The way to room 105 is blocked. Wren is waiting and will try again.' }, eta: 118, distance: 6 };
    },
  },
  {
    name: 'staff-at-the-door', staff: true,
    scene: () => { const out = order(107, 'arrived', SMALL); return { orders: [out], robot: { ...AT_107, state: 'WAITING_FOR_PICKUP', room: 107, order_id: out.id, battery_percent: 77 }, pickup: 64 }; },
  },
  {
    name: 'staff-take-by-hand', staff: true,
    scene: () => ({ orders: [order(107, 'needs_staff', USUAL, { minutesAgo: 11 }), order(103, 'not_collected', { towel_bath: 2 }, { minutesAgo: 31 })], robot: { battery_percent: 64, detail: 'Wren is at its dock with the items for room 107 still on board.' } }),
  },
  { name: 'staff-not-collected', staff: true, scene: () => ({ orders: [order(103, 'not_collected', { towel_bath: 2, water_still: 1 }, { minutesAgo: 16 })], robot: { detail: 'Wren is at its dock with the items for room 103 still on board.' } }) },
  {
    name: 'staff-needs-help', staff: true,
    scene: () => ({
      orders: [order(105, 'received', USUAL)],
      robot: { x: 1.6, y: -1.2, yaw: Math.PI, state: 'NEEDS_HELP', battery_percent: 17, detail: 'Wren cannot dock and is waiting in front of its dock. Check that the dock is clear, then tap Try docking again.' },
    }),
  },
  {
    name: 'staff-lost', staff: true,
    scene: () => { const now = order(105, 'being_prepared', USUAL); return { orders: [now, order(107, 'received', { tea_box: 1 })], robot: { state: 'WAITING_FOR_LOAD', room: 105, order_id: now.id } }; },
    act: async (page, mock) => { await mock.cut(20); await page.getByText('Not connected').waitFor(); },
  },
];

function travelling(name: string, room: number, items: Record<string, number>, robot: Scene['robot'], eta: number): Shot {
  return { name, room, scene: () => { const o = order(room, 'on_the_way', items); return { orders: [o], robot: { ...robot, order_id: o.id }, eta, distance: eta / 2 }; } };
}
function arrived(name: string, room: number, items: Record<string, number>, at: { x: number; y: number; yaw: number }, left: number): Shot {
  return { name, room, scene: () => { const o = order(room, 'arrived', items); return { orders: [o], robot: { ...at, state: 'WAITING_FOR_PICKUP', room, order_id: o.id }, pickup: left }; } };
}
