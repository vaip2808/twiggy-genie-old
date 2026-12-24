import { useCallback, useState } from "react";

import type { Api } from "../api";
import { rupees } from "../format";
import { useSession } from "../session";
import { Chat } from "./Chat";
import { OrderCard, STATUS_TEXT } from "./OrderCard";
import { ProfileDialog } from "./ProfileDialog";
import { Tiffin } from "./Tiffin";

interface Props {
  api: Api;
  onSignedOut: (message?: string) => void;
}

export function Home({ api, onSignedOut }: Props) {
  const expired = useCallback(
    () => onSignedOut("Your session has ended. Log in again."),
    [onSignedOut],
  );
  const { state, actions } = useSession(api, expired);
  const [showProfile, setShowProfile] = useState(false);
  const [showCart, setShowCart] = useState(false); // only matters on small screens

  const { cart, order } = state;
  const count = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;
  const summary = count
    ? `Cart: ${count} ${count === 1 ? "item" : "items"}, ${rupees(cart!.total)}`
    : order
      ? `Order: ${STATUS_TEXT[order.status]}`
      : "Cart is empty";

  return (
    <div className="home">
      <header className="top">
        <h1 className="brand">Twiggy Genie</h1>
        <nav>
          {state.entries.length > 0 && (
            <button onClick={actions.clearChat} disabled={state.busy}>
              New chat
            </button>
          )}
          <button onClick={() => setShowProfile(true)}>Profile</button>
        </nav>
      </header>
      <button
        className="cart-toggle"
        aria-expanded={showCart}
        aria-controls="cart"
        onClick={() => setShowCart(!showCart)}
      >
        <span>{summary}</span>
        <span>{showCart ? "Back to chat" : "View"}</span>
      </button>
      <div className={showCart ? "columns columns-cart" : "columns"}>
        <Chat state={state} actions={actions} />
        <aside id="cart" aria-label="Cart and order">
          {order && (
            <OrderCard order={order} onCancel={() => actions.cancelOrder(order.id)} />
          )}
          <Tiffin cart={cart} disabled={state.busy} onQuantity={actions.setQuantity} />
        </aside>
      </div>
      {showProfile && (
        <ProfileDialog
          api={api}
          onClose={() => setShowProfile(false)}
          onSaved={actions.sync}
          onSignedOut={onSignedOut}
        />
      )}
    </div>
  );
}
