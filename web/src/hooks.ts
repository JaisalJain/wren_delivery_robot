import type { RefObject } from 'preact';
import { useEffect, useLayoutEffect, useState } from 'preact/hooks';
import type { Turn } from './plan/geometry.ts';

export function useSize(ref: RefObject<HTMLElement | null>) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const measure = () => setSize({ width: element.clientWidth, height: element.clientHeight });
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(element);
    return () => watch.disconnect();
  }, []);
  return size;
}

export function useMedia(query: string) {
  const [matches, setMatches] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const media = matchMedia(query);
    const change = () => setMatches(media.matches);
    change();
    media.addEventListener('change', change);
    return () => media.removeEventListener('change', change);
  }, [query]);
  return matches;
}

export const useStill = () => useMedia('(prefers-reduced-motion: reduce)');
export const useTurn = (): Turn => (useMedia('(orientation: portrait)') ? 'portrait' : 'landscape');

/** Renders again every so often, for text such as "4 min". */
export function useTick(ms: number) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(timer);
  }, [ms]);
  return now;
}

/** Longer than the pause in a double tap, shorter than it takes to read something new and answer it. */
const REST_MS = 700;

/**
 * True for a moment after `what` has changed. A tap that comes that soon was meant for what was there before.
 * `atStart` false: not after the first showing, for a page that opens with nothing before it.
 */
export function useRest(what: string, atStart = true) {
  const [settled, setSettled] = useState<string | null>(atStart ? null : what);
  useEffect(() => {
    if (settled === what) return;
    setSettled(null);
    const timer = setTimeout(() => setSettled(what), REST_MS); // from when it can be seen
    return () => clearTimeout(timer);
  }, [what]);
  return settled !== what;
}
