import { useEffect, useState } from "react";

import { rupees } from "../format";
import type { Preview } from "../types";

interface Props {
  preview: Preview;
  askedAgain: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function PreviewCard({ preview, askedAgain, onConfirm, onCancel }: Props) {
  const expired = useExpired(preview.expires_at);
  const total = rupees(preview.total);

  return (
    <section className="preview" aria-labelledby="preview-title">
      <h2 id="preview-title">
        {askedAgain ? `Confirm ${total} once more` : "Check your order"}
      </h2>
      <p>From {preview.restaurant.name}</p>
      <table>
        <tbody>
          {preview.items.map((item) => (
            <tr key={item.dish_id}>
              <td>{item.quantity} ×</td>
              <th scope="row">{item.name}</th>
              <td>{rupees(item.line_total)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td />
            <th scope="row">Total</th>
            <td>{total}</td>
          </tr>
        </tfoot>
      </table>
      <p>
        Arrives in about {preview.eta_minutes} minutes at{" "}
        <span className="preview-address">{preview.address}</span>
      </p>
      {/* The heading replaces the warning that a second yes is coming. */}
      {(askedAgain ? [] : preview.warnings).map((warning) => (
        <p key={warning} className="warning">
          {warning}
        </p>
      ))}
      {askedAgain && preview.over_budget && (
        <p className="warning">This is over your budget.</p>
      )}
      {expired ? (
        <p className="warning">This preview has expired. Ask Genie for a new one.</p>
      ) : (
        <div className="preview-actions">
          <button className="button-primary" onClick={onConfirm}>
            {askedAgain ? `Yes, order for ${total}` : "Confirm order"}
          </button>
          <button className="button-link" onClick={onCancel}>
            Cancel
          </button>
        </div>
      )}
    </section>
  );
}

function useExpired(at: string): boolean {
  const left = () => new Date(at).getTime() - Date.now();
  const [expired, setExpired] = useState(() => left() <= 0);
  useEffect(() => {
    // setTimeout can't wait longer than this many milliseconds
    const timer = setTimeout(() => setExpired(true), Math.min(Math.max(left(), 0), 2 ** 31 - 1));
    return () => clearTimeout(timer);
  }, [at]);
  return expired;
}
