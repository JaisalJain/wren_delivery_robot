import { render } from 'preact';
import './styles/base.css';
import { listenForTouch } from './chime.ts';

listenForTouch();
const page = document.getElementById('page')!;
const room = window.location.pathname.match(/^\/room\/(\d+)/)?.[1];

if (window.location.pathname.startsWith('/staff')) {
  const { Staff } = await import('./staff/Staff.tsx');
  render(<Staff />, page);
} else {
  const { Guest } = await import('./guest/Guest.tsx');
  render(<Guest room={room ?? ''} roomKey={new URLSearchParams(window.location.search).get('key') ?? ''} />, page);
}
