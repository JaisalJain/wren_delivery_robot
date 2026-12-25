// Takes a picture of every state at every size, and checks what a machine can check:
// touch targets, contrast and other accessibility rules, nothing cut off, nothing loaded from outside.
//
//   npm run build && npm run screens -- [folder] [part of a name]
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { Page } from 'playwright-core';
import { openBrowser, openPage, signIn, startMock, web } from './harness.ts';
import { shots } from './scenes.ts';

const [folder = join(web, '..', 'generated', 'web'), only = ''] = process.argv.slice(2);
const SIZES = { '1180x820': [1180, 820], '1024x768': [1024, 768], '820x1180': [820, 1180], '768x1024': [768, 1024], '1440x900': [1440, 900] } as const;
const axeScript = createRequire(import.meta.url).resolve('axe-core/axe.min.js');
const MIN_TARGET = 48;

/** Runs in the page. */
function measure(min: number) {
  const small: string[] = [];
  for (const target of document.querySelectorAll<HTMLElement>('button, input, a')) {
    if (target.closest('[inert]')) continue;
    const { width, height } = target.getBoundingClientRect();
    if (width < min - 0.5 || height < min - 0.5) small.push(`${target.textContent || target.id}: ${width.toFixed(0)}x${height.toFixed(0)}`);
  }
  const cut: string[] = [];
  const texts = [...document.querySelectorAll<HTMLElement>('h1, h2, p, li, button, .hotel-name, .room-name, .notice, .battery')]
    .filter((e) => e.textContent?.trim() && !e.closest('[inert]') && e.getClientRects().length);
  for (const text of texts) {
    const box = text.getBoundingClientRect();
    if (box.left < -1 || box.right > innerWidth + 1 || text.scrollWidth > text.clientWidth + 2) cut.push(text.textContent!.slice(0, 50));
  }
  // Text on text: compare the ink of leaf elements that are not inside one another.
  const leaves = texts.filter((e) => !texts.some((other) => other !== e && e.contains(other)));
  const overlaps: string[] = [];
  // A text box is as tall as the font's tallest and deepest signs, 1.37 em here. The ink fills about the middle 0.95 em.
  const ink = (e: HTMLElement) => {
    const range = document.createRange();
    range.selectNodeContents(e);
    return [...range.getClientRects()].map((r) => ({ left: r.left, right: r.right, top: r.top + r.height * 0.22, bottom: r.bottom - r.height * 0.08 }));
  };
  leaves.forEach((a, i) => leaves.slice(i + 1).forEach((b) => {
    if (ink(a).some((p) => ink(b).some((q) => Math.min(p.right, q.right) - Math.max(p.left, q.left) > 3 && Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top) > 6))) {
      overlaps.push(`${a.textContent!.slice(0, 30)} / ${b.textContent!.slice(0, 30)}`);
    }
  }));
  // Text on the drawing.
  const plan = document.querySelector('.sheet:not([inert]) .plan .floor') as SVGPathElement | null;
  if (plan) {
    const toPlan = plan.getScreenCTM()!.inverse();
    for (const text of document.querySelectorAll<HTMLElement>('.telling > *, .ordered > *')) {
      for (const r of ink(text)) {
        for (const [x, y] of [[r.left, r.top], [r.right, r.top], [r.left, r.bottom], [r.right, r.bottom], [(r.left + r.right) / 2, r.bottom]] as const) {
          const p = new DOMPoint(x, y).matrixTransform(toPlan);
          if (plan.isPointInFill(p)) { overlaps.push(`on the plan: ${text.textContent!.slice(0, 40)}`); return finish(); }
        }
      }
    }
  }
  // A list that has to be scrolled hides something from a person who only glances at it.
  for (const list of document.querySelectorAll<HTMLElement>('.queue section, .slip, .arrival')) {
    if (list.scrollHeight > list.clientHeight + 1) cut.push(`scrolls inside: ${list.className || list.querySelector('h2')?.textContent}`);
  }
  // A button that is not whole on the screen at first sight, whatever does the scrolling.
  for (const button of document.querySelectorAll<HTMLElement>('.main-button')) {
    const { top, bottom } = button.getBoundingClientRect();
    if (!button.closest('[inert]') && (top < 0 || bottom > innerHeight)) cut.push(`button not whole: ${button.textContent}`);
  }
  return finish();
  function finish() {
    return { small, cut, overlaps, scrolls: document.documentElement.scrollHeight - innerHeight };
  }
}

async function rules(page: Page) {
  await page.addScriptTag({ path: axeScript });
  const found = await page.evaluate(async () => {
    const { violations, passes } = await (window as any).axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'] });
    return {
      violations: violations.map((v: any) => `${v.id}: ${v.nodes.map((n: any) => `${n.target.join(' ')} ${n.any?.[0]?.message ?? ''}`).slice(0, 3).join(' | ')}`),
      contrastChecked: passes.find((p: any) => p.id === 'color-contrast')?.nodes.length ?? 0,
    };
  });
  return found;
}

await mkdir(folder, { recursive: true });
const browser = await openBrowser();
const report: Record<string, unknown>[] = [];

async function look(size: string, width: number, height: number) {
  const mock = await startMock();
  try {
    for (const shot of shots.filter((s) => s.name.includes(only) && (s.staff || size !== '1440x900'))) {
      const { page, context, strangers, errors } = await openPage(browser, mock.base, { viewport: { width, height }, hasTouch: size !== '1440x900' });
      await mock.cut(0);
      await mock.scene(shot.scene());
      if (shot.staff && shot.key !== 'none') await signIn(page, mock.base);
      else await page.goto(shot.staff ? `${mock.base}/staff` : mock.room(shot.room ?? 105, shot.key));
      await page.locator('h1').first().waitFor();
      await shot.act?.(page, mock);
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(shot.name.includes('arrived') ? 1600 : 900); // buttons rest for 700 ms, and resting ones would not be checked
      await page.screenshot({ path: join(folder, `${shot.name}_${size}.png`) });
      const found = { ...(await page.evaluate(measure, MIN_TARGET)), ...(await rules(page)), strangers, errors };
      if (shot.staff && shot.key !== 'none' && !shot.name.includes('lost')) {
        const shown = (await page.getByTestId('order').evaluateAll((all) => all.map((e) => (e as HTMLElement).dataset.orderId))).sort();
        const real = await page.evaluate(async () => ((await (await fetch('/api/staff/orders')).json()).orders as { id: string }[]).map((o) => o.id).sort());
        if (String(shown) !== String(real)) found.cut.push(`orders shown ${shown}, orders there are ${real}`);
      }
      const bad = found.small.length + found.cut.length + found.overlaps.length + found.violations.length + strangers.length + errors.length + (found.scrolls > 0 ? 1 : 0);
      report.push({ state: shot.name, size, ok: !bad, ...found });
      if (bad) console.log(`LOOK ${shot.name} ${size} ${JSON.stringify({ ...found, contrastChecked: undefined })}`);
      await context.close();
    }
  } finally {
    mock.stop();
  }
}

try {
  await Promise.all(Object.entries(SIZES).map(([size, [width, height]]) => look(size, width, height)));
} finally {
  await browser.close();
}
const good = report.filter((r) => r.ok).length;
await writeFile(join(folder, 'checks.json'), JSON.stringify(report.sort((a, b) => String(a.state).localeCompare(String(b.state))), null, 1));
console.log(`${report.length} pictures in ${folder}, ${good} without a finding`);
process.exitCode = good === report.length ? 0 : 1;
