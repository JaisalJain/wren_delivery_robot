import type { Order } from '../api.ts';

/** Marks the one element that stands for an order. */
export const tagged = (order: Order) => ({
  'data-testid': 'order', 'data-order-id': order.id, 'data-room': order.room, 'data-status': order.status,
});
