// Keeps one live connection to the gateway and says honestly whether it is working.
import { useEffect, useState } from 'preact/hooks';

export type Link = 'connecting' | 'live' | 'lost' | 'refused';

/** The gateway closes with these when the key or the sign-in is wrong. Trying again would not help. */
const REFUSED = [4401, 4403];
/** The gateway speaks five times a second, so this much silence means something is wrong. */
const SILENCE_MS = 2500;
/** For one attempt to connect. The network can swallow it without a word, and a browser alone would wait a minute or more. */
const ATTEMPT_MS = 5000;

export function useLive<T>(path: string | null): { state: T | null; link: Link; restored: boolean } {
  const [state, setState] = useState<T | null>(null);
  const [link, setLink] = useState<Link>('connecting');
  const [restored, setRestored] = useState(false);

  useEffect(() => {
    if (!path) return;
    let socket: WebSocket | undefined;
    let finished = false;
    let everLive = false;
    let lost = false;
    let wait = 500;
    let silence: number | undefined;
    let limit: number | undefined;
    let again: number | undefined;
    let notice: number | undefined;

    const markLost = () => {
      if (finished) return;
      lost = true;
      setLink(everLive ? 'lost' : 'connecting');
    };
    const open = () => {
      const { protocol, host } = window.location;
      const mine = new WebSocket(`${protocol === 'https:' ? 'wss' : 'ws'}://${host}${path}`);
      socket = mine;
      let over = false;
      const retry = () => {
        if (over || finished) return;
        over = true;
        again = window.setTimeout(open, wait);
        wait = Math.min(wait * 1.5, 2000);
      };
      /** Does not wait for the old socket to close, because on a dead line that takes long, too. */
      const giveUpAfter = (ms: number) => {
        clearTimeout(limit);
        limit = window.setTimeout(() => { markLost(); retry(); mine.close(); }, ms);
      };
      giveUpAfter(ATTEMPT_MS);
      mine.onmessage = (event) => {
        if (over || finished) return;
        // From now on silence is a fault, even if the socket still looks open. A break that is over sooner is not mentioned.
        giveUpAfter(SILENCE_MS);
        clearTimeout(silence);
        silence = window.setTimeout(markLost, SILENCE_MS);
        wait = 500;
        setState(JSON.parse(event.data));
        setLink('live');
        if (lost && everLive) {
          setRestored(true);
          clearTimeout(notice);
          notice = window.setTimeout(() => setRestored(false), 5000);
        }
        lost = false;
        everLive = true;
      };
      mine.onclose = (event) => {
        if (over || finished) return;
        if (REFUSED.includes(event.code)) {
          over = true;
          [silence, limit].forEach((timer) => clearTimeout(timer));
          setLink('refused');
          return;
        }
        retry();
      };
    };

    open();
    return () => {
      finished = true;
      [silence, limit, again, notice].forEach((timer) => clearTimeout(timer));
      socket?.close();
    };
  }, [path]);

  return { state, link, restored };
}
