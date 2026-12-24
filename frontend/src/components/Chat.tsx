import { type KeyboardEvent, useEffect, useRef, useState } from "react";

import { formatReply } from "../format";
import type { Entry, State, Step, useSession } from "../session";
import { PreviewCard } from "./PreviewCard";

const IDEAS = [
  "Something spicy under ₹300 that gets here fast",
  "Dinner for two, not too spicy",
  "Aaj kuch halka khana hai",
  "A dosa from a well-rated place",
];

interface Props {
  state: State;
  actions: ReturnType<typeof useSession>["actions"];
}

export function Chat({ state, actions }: Props) {
  const { entries, busy, loaded, preview } = state;
  const [draft, setDraft] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const following = useRef(true); // false once the user scrolls up to read

  useEffect(() => {
    if (following.current) log.current?.scrollTo?.({ top: log.current.scrollHeight });
  }, [entries, preview, busy]);

  // Stay at the newest message when a phone keyboard opens or the cart view closes.
  useEffect(() => {
    const element = log.current;
    if (!element || !("ResizeObserver" in window)) return;
    const observer = new ResizeObserver(() => {
      if (following.current) element.scrollTo({ top: element.scrollHeight });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  async function say(message: string) {
    if (!message.trim() || busy) return;
    following.current = true;
    setDraft("");
    input.current?.focus();
    // If it never reached Genie, give the words back, unless something new was typed.
    if (!(await actions.say(message.trim()))) setDraft((now) => now || message);
  }

  function onKeyDown(event: KeyboardEvent) {
    // While typing Hindi, Enter picks a word instead of sending.
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    void say(draft);
  }

  return (
    <main className="chat">
      <div
        ref={log}
        className="log"
        role="log"
        aria-label="Chat with Genie"
        aria-busy={busy}
        tabIndex={0}
        onScroll={({ currentTarget: el }) => {
          following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
      >
        <div className="log-inner">
          {loaded && entries.length === 0 && (
            <section className="welcome">
              <h2>What do you feel like eating?</h2>
              <p>Tell Genie a dish, a mood, a budget or how soon you need it.</p>
              <ul>
                {IDEAS.map((idea) => (
                  <li key={idea}>
                    <button onClick={() => say(idea)}>{idea}</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {entries.map((entry, i) => (
            <Message key={i} entry={entry} writing={busy && i === entries.length - 1} />
          ))}
          {preview && !busy && (
            <PreviewCard
              key={preview.confirmation_id}
              preview={preview}
              askedAgain={state.askedAgain}
              onConfirm={() => {
                following.current = true;
                void actions.confirm(preview.confirmation_id);
              }}
              onCancel={actions.dismissPreview}
            />
          )}
          {!loaded && entries.length > 0 && (
            <button className="button-primary" onClick={actions.load}>
              Try again
            </button>
          )}
        </div>
      </div>
      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          void say(draft);
        }}
      >
        <textarea
          ref={input}
          rows={1}
          maxLength={1000}
          aria-label="Message to Genie"
          placeholder="Tell Genie what you want"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button className="button-primary" disabled={busy || !loaded || !draft.trim()}>
          Send
        </button>
      </form>
    </main>
  );
}

function Message({ entry, writing }: { entry: Entry; writing: boolean }) {
  if (entry.kind === "user") return <p className="said">{entry.text}</p>;
  if (entry.kind === "notice") {
    return (
      <p className="notice" role="alert">
        {entry.text}
      </p>
    );
  }
  const waiting = writing && !entry.text && !entry.steps.some((s) => s.state === "running");
  return (
    <div className="reply">
      {entry.steps.length > 0 && <Steps steps={entry.steps} />}
      {entry.text && <p>{formatReply(entry.text)}</p>}
      {waiting && <p className="thinking">Genie is thinking</p>}
    </div>
  );
}

const STATE_TEXT = { running: "In progress: ", ok: "", failed: "Not done: " };

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ul className="steps" aria-label="What Genie did">
      {steps.map((step) => (
        <li key={step.id} className={`step step-${step.state}`}>
          <span className="visually-hidden">{STATE_TEXT[step.state]}</span>
          {step.text}
        </li>
      ))}
    </ul>
  );
}
