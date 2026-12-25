// The slip on the counter: the next thing for a person to do, and the one button that says it is done.
import { useEffect, useRef, useState } from 'preact/hooks';
import type { Menu, Order, OrderAction, StaffRobot } from '../api.ts';
import { AskFirst, Items, MainButton, RestAfter } from '../ui.tsx';
import { timeLeft } from '../words.ts';
import { tagged } from './tagged.ts';

interface Props {
  menu: Menu;
  robot: StaffRobot;
  loading: Order | undefined;
  waiting: Order[];
  back: Order[];
  lost: boolean;
  problem: string;
  onOrder: (order: Order, action: OrderAction) => Promise<void>;
  onRetry: () => Promise<void>;
}

export function Slip({ menu, robot, loading, waiting, back, lost, problem, onOrder, onRetry }: Props) {
  const wren = menu.robot_name;
  const [busy, setBusy] = useState(false);
  /** Two quick taps come before the page has redrawn, so the state alone would let both through. */
  const working = useRef(false);
  const run = async (work: () => Promise<void>) => {
    if (working.current) return;
    working.current = true;
    setBusy(true);
    await work();
    working.current = false;
    setBusy(false);
  };
  const byHand = back.find((o) => o.status === 'needs_staff');
  const uncollected = back.find((o) => o.status === 'not_collected');
  const next = waiting[0];
  const alarm = robot.state === 'NEEDS_HELP';
  const coming = robot.state === 'RETURNING' || robot.state === 'DOCKING';

  const what = alarm ? 'help' : loading ? loading.id : (byHand ?? uncollected ?? next)?.id ?? 'none';
  const job = loading ? 'to load' : byHand || uncollected ? 'came back' : '';
  useEffect(() => setBusy(false), [what]);

  let slip;
  if (alarm) {
    slip = (
      <>
        <h1>{wren} needs help.</h1>
        <p class="slip-text">{robot.detail || `${wren} could not get back to its dock. Make sure nothing stands in its way, then tap Try docking again.`}</p>
        <Foot problem={problem} lost={lost}><MainButton id="retry-docking" busy={busy} ready={!lost} onClick={() => run(onRetry)}>{busy ? 'Trying' : 'Try docking again'}</MainButton></Foot>
      </>
    );
  } else if (loading) {
    slip = (
      <>
        <h1><span>Load for room</span> <strong>{loading.room}</strong></h1>
        <Items items={loading.items} />
        {back[0] && <p class="slip-text first">First take out what came back{back.length === 1 ? ` from room ${back[0].room}` : ''}.</p>}
        <Foot problem={problem} lost={lost}>
          <MainButton id="loaded" busy={busy} ready={!lost} onClick={() => run(() => onOrder(loading, 'loaded'))}>{busy ? `Sending ${wren}` : `Loaded, send ${wren}`}</MainButton>
          <AskFirst id="cancel" question="Cancel this order?" yes="Yes, cancel it" no="Keep it" away={lost} onYes={() => onOrder(loading, 'cancel')}>Cancel this order</AskFirst>
        </Foot>
      </>
    );
  } else if (byHand) {
    slip = (
      <>
        <h1><span>Take by hand to room</span> <strong>{byHand.room}</strong></h1>
        <Items items={byHand.items} />
        <p class="slip-text">{robot.order_id === byHand.id && coming
          ? `${wren} could not reach the door and is bringing the items back.` : `${wren} could not reach the door. Take these out of ${wren}.`} The guest knows that somebody is coming.</p>
        <Foot problem={problem} lost={lost}><MainButton id="job-done" busy={busy} ready={!lost} onClick={() => run(() => onOrder(byHand, 'clear'))}>Done, clear it</MainButton></Foot>
      </>
    );
  } else if (uncollected) {
    slip = (
      <>
        <h1><span>Not collected at room</span> <strong>{uncollected.room}</strong></h1>
        <Items items={uncollected.items} />
        <p class="slip-text">{coming
          ? `${wren} is bringing these back. Put them away when it has docked.` : `Take these out of ${wren} and put them away.`}</p>
        <Foot problem={problem} lost={lost}><MainButton id="job-done" busy={busy} ready={!lost} onClick={() => run(() => onOrder(uncollected, 'clear'))}>Done, clear it</MainButton></Foot>
      </>
    );
  } else if (next) {
    const home = robot.state === 'RETURNING' ? timeLeft(robot.eta_s) : '';
    slip = (
      <>
        <h1><span>Get ready for room</span> <strong>{next.room}</strong></h1>
        <Items items={next.items} />
        <p class="slip-text">{wren} is out. You can load it when it is back at the dock{home ? `: ${home.toLowerCase()}` : ''}.</p>
        <Foot problem={problem} lost={lost} />
      </>
    );
  } else {
    slip = (
      <>
        <h1>Nothing to load.</h1>
        <p class="slip-text">New orders appear here by themselves.</p>
        <Foot problem={problem} lost={lost} />
      </>
    );
  }
  // The next slip has its button in the same place, so the second tap of two would press it unread.
  return <section class={`slip${alarm ? ' slip-alarm' : ''}${what === 'none' ? ' slip-none' : ''}`} key={what} aria-live="polite" {...(loading && !alarm ? tagged(loading) : {})}><RestAfter about={`${what} ${job}`}>{slip}</RestAfter></section>;
}

function Foot({ problem, lost, children }: { problem: string; lost: boolean; children?: preact.ComponentChildren }) {
  return <div class="slip-foot">{lost && children && <p class="problem">The buttons come back as soon as this screen is connected again.</p>}{problem && <p class="problem" role="alert">{problem}</p>}{children}</div>;
}
