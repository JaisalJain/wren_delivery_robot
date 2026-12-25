// The breakfast card: a square before every line, and a number written in it for each touch.
import { useContext, useRef, useState } from 'preact/hooks';
import { Refusal, type Menu, type MenuItem, type OrderItem } from '../api.ts';
import { MainButton, Resting } from '../ui.tsx';
import { capital, countOf, inWords } from '../words.ts';

interface Props {
  menu: Menu;
  room: string;
  start: OrderItem[];
  lost: boolean;
  onSend: (items: { id: string; count: number }[]) => Promise<void>;
}

export function OrderCard({ menu, room, start, lost, onSend }: Props) {
  const [counts, setCounts] = useState<Record<string, number>>(() =>
    Object.fromEntries(start.filter((s) => menu.items.some((m) => m.id === s.id)).map((s) => [s.id, s.count])));
  const [enough, setEnough] = useState<string | null>(null);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  /** Two quick taps come before the page has redrawn, so the state alone would let both through. */
  const sending = useRef(false);
  const [hurried, setHurried] = useState(false);
  const resting = useContext(Resting);

  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const full = total >= menu.max_items_per_order;

  const change = (item: MenuItem, by: 1 | -1) => {
    if (resting) return;
    const now = counts[item.id] ?? 0;
    setProblem('');
    setHurried(false);
    if (by > 0 && (now >= item.max || full)) return setEnough(now >= item.max ? item.id : null);
    setEnough(null);
    setCounts({ ...counts, [item.id]: Math.max(0, now + by) });
  };

  const send = async () => {
    if (!total) return setHurried(true);
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    setProblem('');
    try {
      await onSend(menu.items.filter((m) => counts[m.id]).map((m) => ({ id: m.id, count: counts[m.id]! })));
    } catch (error) {
      setProblem(error instanceof Refusal ? error.message : 'That did not reach the desk. Please try again in a moment.');
    }
    sending.current = false;
    setBusy(false);
  };

  const wren = menu.robot_name;
  return (
    <section class="card">
      <div class="card-top">
        <h1 data-testid="status-line">What may we bring you?</h1>
        <p>Everything here is complimentary. {wren}, the hotel’s delivery robot, brings it to your door.</p>
      </div>

      <ul class="lines">
        {menu.items.map((item) => {
          const count = counts[item.id] ?? 0;
          const most = enough === item.id;
          return (
            <li key={item.id} class={`line${count ? ' chosen' : ''}${full && !count ? ' resting' : ''}`}>
              <button type="button" class="line-add" data-testid={`item-${item.id}`} onClick={() => change(item, 1)} aria-disabled={resting || undefined}
                aria-label={`${item.name}, ${item.detail}. ${count ? `${count} chosen. ` : ''}Add one`}>
                <span class="square">{count > 0 && <span key={count} class="ink">{count}</span>}</span>
                <span class="line-name">{item.name}</span>
                <span class="line-detail">{most ? `${capital(inWords(item.max))} ${item.max === 1 ? 'is' : 'are'} the most per order` : item.detail}</span>
              </button>
              {count > 0 && (
                <button type="button" class="line-less" aria-label={`One less: ${item.name}`} onClick={() => change(item, -1)}>
                  <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true"><path d="M3 11h16" /></svg>
                </button>
              )}
            </li>
          );
        })}
      </ul>

      <div class="card-foot">
        {problem && <p class="problem" role="alert" data-testid="notice">{problem}</p>}
        <p class="total" aria-live="polite" data-testid={lost ? 'connection-lost' : undefined}>
          {lost ? 'This page has lost touch with the desk. You can send your order as soon as it is back.'
            : full ? `${capital(inWords(total))} items for room ${room}. That is a full load for ${wren}.`
            : total ? `${countOf(total)} for room ${room}`
            : hurried ? 'Please choose something first. Tap a line once for each one you would like.'
            : 'Tap a line once for each one you would like.'}
        </p>
        <MainButton id="place-order" onClick={send} ready={!lost} quiet={total === 0} busy={busy}>{busy ? 'Sending' : 'Send order'}</MainButton>
      </div>
    </section>
  );
}
