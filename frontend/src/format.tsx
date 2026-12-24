import type { ReactNode } from "react";

export const rupees = (amount: number) => `₹${amount.toLocaleString("en-IN")}`;

/** Genie's reply. Only **bold** and "- " lists are formatted; the rest stays text, so
 *  nothing in a reply can become HTML or a link. */
export function formatReply(text: string): ReactNode {
  return text
    .trim()
    .split("\n")
    .map((line, i) => {
      const item = /^\s*[-*•] +(.*)/.exec(line);
      const parts = (item?.[1] ?? line)
        .split(/\*\*(.+?)\*\*/)
        .map((part, j) => (j % 2 ? <strong key={j}>{part}</strong> : part));
      return (
        <span key={i} className={item ? "line line-item" : "line"}>
          {parts}
        </span>
      );
    });
}
