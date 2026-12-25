// Small parts shared by both pages.
import type { ComponentChildren } from 'preact';
import { useState } from 'preact/hooks';

interface MainButtonProps { id: string; children: ComponentChildren; onClick: () => void; ready?: boolean; quiet?: boolean; busy?: boolean; onGreen?: boolean }

/** The one main action. There is never more than one on a page. While it does not apply it is hidden, but keeps its place.
    `quiet` is the outline of the button, for when something else has to happen first. */
export function MainButton({ id, children, onClick, ready = true, quiet = false, busy = false, onGreen = false }: MainButtonProps) {
  return (
    <button type="button" class={`main-button${onGreen ? ' on-green' : ''}${quiet ? ' quiet' : ''}${ready ? '' : ' away'}`} aria-disabled={busy}
      data-testid={id} onClick={() => { if (ready && !busy) onClick(); }}>
      <span>{children}</span>
    </button>
  );
}

interface TextButtonProps { id?: string; children: ComponentChildren; onClick: () => void; label?: string; away?: boolean }

export function TextButton({ id, children, onClick, label, away }: TextButtonProps) {
  return (
    <button type="button" class={away ? 'text-button away' : 'text-button'} data-testid={id} aria-label={label} onClick={onClick}><span>{children}</span></button>
  );
}

/** Asks once more, in place, before doing something that cannot be undone. */
export function AskFirst({ id, children, question, yes, no, onYes, label, away }: {
  id: string; children: ComponentChildren; question: string; yes: string; no: string; onYes: () => void; label?: string; away?: boolean;
}) {
  const [asking, setAsking] = useState(false);
  if (!asking || away) return <TextButton id={id} label={label} away={away} onClick={() => setAsking(true)}>{children}</TextButton>;
  return (
    <span class="ask" role="group" aria-label={question}>
      <span class="ask-question">{question}</span>
      <TextButton id={`${id}-yes`} onClick={() => { setAsking(false); onYes(); }}>{yes}</TextButton>
      <TextButton id={`${id}-no`} onClick={() => setAsking(false)}>{no}</TextButton>
    </span>
  );
}

export function Items({ items }: { items: { id: string; name: string; count: number }[] }) {
  return (
    <ul class={items.length > 4 ? 'items many' : 'items'}>
      {items.map((item) => <li key={item.id}><b>{item.count}</b> <span>{item.name}</span></li>)}
    </ul>
  );
}
