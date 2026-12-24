import { rupees } from "../format";
import type { Cart } from "../types";

const MAX_QUANTITY = 50;

interface Props {
  cart: Cart | null;
  disabled: boolean;
  onQuantity: (dishId: string, quantity: number) => void;
}

/** The cart, drawn as a steel tiffin: one tier for each dish. */
export function Tiffin({ cart, disabled, onQuantity }: Props) {
  if (!cart) return null;
  const empty = cart.items.length === 0;
  return (
    <section className="cart" aria-labelledby="cart-title">
      <h2 id="cart-title">Your cart</h2>
      <div className={empty ? "tiffin tiffin-empty" : "tiffin"}>
        <div className="tiffin-handle" aria-hidden="true" />
        <p className="tiffin-lid">{cart.restaurant?.name ?? "Empty for now"}</p>
        {empty ? (
          <p className="tiffin-tier">Dishes stack up here when Genie adds them.</p>
        ) : (
          <ul>
            {cart.items.map((item) => (
              <li key={item.dish_id} className="tiffin-tier">
                <span className="tier-name">{item.name}</span>
                <span className="tier-price">{rupees(item.line_total)}</span>
                <span className="stepper" role="group" aria-label={`Quantity of ${item.name}`}>
                  <button
                    disabled={disabled}
                    aria-label={item.quantity === 1 ? `Remove ${item.name}` : "One less"}
                    onClick={() => onQuantity(item.dish_id, item.quantity - 1)}
                  >
                    −
                  </button>
                  <output>{item.quantity}</output>
                  <button
                    disabled={disabled || item.quantity >= MAX_QUANTITY}
                    aria-label="One more"
                    onClick={() => onQuantity(item.dish_id, item.quantity + 1)}
                  >
                    +
                  </button>
                </span>
                {item.blocked_reasons.map((reason) => (
                  <span key={reason} className="warning">
                    {reason}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        )}
      </div>
      {!empty && (
        <p className="cart-total">
          <span>Total</span> <strong>{rupees(cart.total)}</strong>
        </p>
      )}
      {!empty && (
        <p className="hint">
          {cart.eta_minutes !== null && `About ${cart.eta_minutes} minutes to reach you. `}
          Ask Genie to order when it looks right.
        </p>
      )}
    </section>
  );
}
