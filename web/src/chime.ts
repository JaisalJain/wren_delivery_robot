// A small bell, struck twice. Made in the browser, so there is no sound file to load.

let audio: AudioContext | undefined;
const listeners = new Set<() => void>();

/** Browsers stay silent until the page has been touched. Call this from any touch, click or key. */
function wake() {
  audio ??= new AudioContext();
  if (audio.state !== 'running') void audio.resume().then(() => listeners.forEach((tell) => tell()));
}

export function listenForTouch() {
  for (const kind of ['pointerup', 'touchend', 'click', 'keydown']) {
    window.addEventListener(kind, wake, { passive: true });
  }
}

export const bellReady = () => audio?.state === 'running';

export function onBellReady(tell: () => void) {
  listeners.add(tell);
  return () => { listeners.delete(tell); };
}

/** Partials of a small brass bell: how high above the note, how loud, how many seconds it lasts. */
const PARTIALS = [[1, 1, 2.6], [2.01, 0.42, 1.7], [2.99, 0.2, 1.1], [4.17, 0.1, 0.6], [5.43, 0.05, 0.35]] as const;

function strike(on: AudioContext, note: number, at: number, loudness: number) {
  for (const [ratio, level, seconds] of PARTIALS) {
    const tone = on.createOscillator();
    const volume = on.createGain();
    tone.frequency.value = note * ratio;
    volume.gain.setValueAtTime(0, at);
    volume.gain.linearRampToValueAtTime(level * loudness, at + 0.012);
    volume.gain.exponentialRampToValueAtTime(0.0001, at + seconds);
    tone.connect(volume).connect(on.destination);
    tone.start(at);
    tone.stop(at + seconds + 0.05);
  }
}

export function ring(loudness = 0.22) {
  // Left for the page to notice, so that a test can hear it too.
  window.dispatchEvent(new CustomEvent('bell', { detail: { audible: bellReady() } }));
  if (!audio || audio.state !== 'running') return;
  const now = audio.currentTime + 0.03;
  strike(audio, 659.26, now, loudness);
  strike(audio, 523.25, now + 0.62, loudness * 0.9);
}
