import { rupees } from "../format";
import type { Order, OrderStatus } from "../types";

export const STATUS_TEXT: Record<OrderStatus, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Being cooked",
  OUT_FOR_DELIVERY: "On its way",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};
const STAGES: OrderStatus[] = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];

export function OrderCard({ order, onCancel }: { order: Order; onCancel: () => void }) {
  const reached = STAGES.indexOf(order.status);
  return (
    <section className="order" aria-labelledby="order-title">
      <h2 id="order-title">Your order from {order.restaurant_name}</h2>
      <p role="status" className="order-status">
        {STATUS_TEXT[order.status]}
      </p>
      {reached >= 0 && (
        <ol aria-label="Order progress">
          {STAGES.map((stage, i) => (
            <li
              key={stage}
              className={i <= reached ? "reached" : undefined}
              aria-current={i === reached ? "step" : undefined}
            >
              <span className="visually-hidden">{STATUS_TEXT[stage]}</span>
            </li>
          ))}
        </ol>
      )}
      <p>
        {order.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}, {rupees(order.total)}
      </p>
      {order.can_cancel && (
        <button className="button-link" onClick={onCancel}>
          Cancel order
        </button>
      )}
    </section>
  );
}
