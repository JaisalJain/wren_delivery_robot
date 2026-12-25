import { useEffect, useRef, useState } from 'preact/hooks';
import { Refusal, staffCalls } from '../api.ts';

const DIGITS = 6;
const REST_MS = 30_000;
const PAD = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0'];

/** Six squares, like the ones on the order card, and brass-plate numbers to fill them. The sixth digit opens the desk. */
export function Passcode({ onOpen }: { onOpen: () => void }) {
  const field = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState('');
  const [problem, setProblem] = useState('');
  const [resting, setResting] = useState(false);
  const busy = useRef(false);
  /** The digits so far. Quick fingers can be faster than the page redraws, so the state alone is not enough. */
  const typed = useRef('');
  const write = (digits: string) => {
    typed.current = digits;
    setCode(digits);
    if (field.current) field.current.value = digits;
  };

  useEffect(() => { document.title = 'The Solenne, service desk'; field.current?.focus(); }, []);

  const enter = async (text: string) => {
    if (busy.current || resting) return write(typed.current);
    const digits = text.replace(/\D/g, '').slice(0, DIGITS);
    write(digits);
    if (digits.length < DIGITS) return;
    busy.current = true;
    try {
      await staffCalls.login(digits);
      onOpen();
    } catch (error) {
      const why = error instanceof Refusal ? error.code : '';
      write('');
      if (why === 'too_many_attempts') {
        setProblem('That is too many tries. Please wait half a minute, then enter it again.');
        setResting(true);
        setTimeout(() => { setResting(false); setProblem(''); }, REST_MS);
      } else {
        setProblem(why === 'bad_key' ? 'That passcode is not right. Please enter it again.' : 'That did not reach the hotel. Please try again in a moment.');
      }
    }
    busy.current = false;
    field.current?.focus();
  };

  return (
    <div class="sheet">
      <header class="letterhead"><span class="hotel-name">The Solenne</span></header>
      <main class="sign-in">
        <div class="sign-in-words">
          <h1><label for="passcode">Staff passcode</label></h1>
          <form class={`passcode${resting ? ' resting' : ''}`} onSubmit={(event) => event.preventDefault()}>
            {/* For a keyboard. `inputMode` none keeps the tablet's own keys away, because the pad is on the page. */}
            <input id="passcode" ref={field} type="password" inputMode="none" autocomplete="off" maxLength={DIGITS}
              aria-describedby="passcode-note" onInput={(event) => enter(event.currentTarget.value)} />
            {Array.from({ length: DIGITS }, (_, i) => (
              <span key={i} class={`square${i === code.length ? ' next' : ''}`} aria-hidden="true">{i < code.length && <span class="ink dot" />}</span>
            ))}
          </form>
          <p id="passcode-note" role="status" data-testid={problem ? 'pin-error' : undefined}>
            {problem || 'Six digits. The desk opens by itself after the last one.'}
          </p>
        </div>
        <div class={`pad${resting ? ' away' : ''}`} role="group" aria-label="Numbers">
          {PAD.map((digit) => (
            <button key={digit} type="button" class={`pad-key pad-${digit}`} data-testid={`pin-${digit}`} onClick={() => enter(typed.current + digit)}>{digit}</button>
          ))}
          {code && <button type="button" class="pad-key pad-back" onClick={() => enter(typed.current.slice(0, -1))}>Undo</button>}
        </div>
      </main>
    </div>
  );
}
