import {
  type Dispatch,
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
} from "react";

import { type Api, ApiError } from "./api";
import type { Cart, ChatEvent, ChatHistory, Order, Preview } from "./types";

export interface Step {
  id: number;
  text: string;
  state: "running" | "ok" | "failed";
}

export type Entry =
  | { kind: "user"; text: string }
  | { kind: "genie"; text: string; steps: Step[] }
  | { kind: "notice"; text: string };

export interface State {
  loaded: boolean;
  busy: boolean;
  entries: Entry[];
  cart: Cart | null;
  preview: Preview | null;
  /** The user said yes once; orders above ₹2,000 need another. */
  askedAgain: boolean;
  order: Order | null;
}

export const initialState: State = {
  loaded: false,
  busy: false,
  entries: [],
  cart: null,
  preview: null,
  askedAgain: false,
  order: null,
};

export type Action =
  | { type: "loaded"; history: ChatHistory; cart: Cart; order: Order | null }
  | { type: "synced"; history: ChatHistory; cart: Cart }
  | { type: "sent"; text: string }
  | { type: "unsent" }
  | { type: "event"; event: ChatEvent }
  | { type: "finished" }
  | { type: "notice"; text: string }
  | { type: "cart"; cart: Cart }
  | { type: "order"; order: Order }
  | { type: "dismissed" }
  | { type: "cleared" };

const RUNNING: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Reading the menu",
  add_to_cart: "Adding to the cart",
  update_cart_item: "Updating the cart",
  view_cart: "Checking the cart",
  preview_order: "Preparing a preview",
  place_order: "Placing the order",
  track_order: "Checking the order",
  cancel_order: "Cancelling the order",
};

const DONE: Record<string, string> = {
  search_restaurants: "Searched restaurants",
  get_menu: "Read the menu",
  add_to_cart: "Updated the cart",
  update_cart_item: "Updated the cart",
  view_cart: "Checked the cart",
  preview_order: "Prepared a preview",
  place_order: "Tried to place the order",
  track_order: "Checked the order",
  cancel_order: "Tried to cancel the order",
};

function fromHistory(history: ChatHistory): Entry[] {
  return history.messages.map((m) =>
    m.role === "user"
      ? { kind: "user", text: m.text }
      : {
          kind: "genie",
          text: m.text,
          steps: m.tools.map((tool, id) => ({
            id,
            text: DONE[tool] ?? "Used a tool",
            state: "ok",
          })),
        },
  );
}

/** Change the reply being written, which is always the last entry. */
function reply(state: State, change: (e: Entry & { kind: "genie" }) => Entry): State {
  const last = state.entries.at(-1);
  if (last?.kind !== "genie") return state;
  return { ...state, entries: [...state.entries.slice(0, -1), change(last)] };
}

function onEvent(state: State, event: ChatEvent): State {
  switch (event.type) {
    case "text":
      return reply(state, (e) => ({ ...e, text: e.text + event.data.text }));
    case "tool_start": {
      const { step, tool } = event.data;
      const text = RUNNING[tool] ?? "Using a tool";
      return reply(state, (e) => ({
        ...e,
        // Text before a tool call is a separate thought from the text after it.
        text: e.text && `${e.text.trimEnd()}\n`,
        steps: [...e.steps, { id: step, text, state: "running" }],
      }));
    }
    case "tool_end": {
      const { step, ok, summary } = event.data;
      return reply(state, (e) => ({
        ...e,
        steps: e.steps.map((s) =>
          s.id === step ? { id: step, text: summary, state: ok ? "ok" : "failed" } : s,
        ),
      }));
    }
    case "cart":
      return { ...state, cart: event.data };
    case "preview":
      return { ...state, preview: event.data, askedAgain: false };
    case "confirm_again":
      return { ...state, askedAgain: true };
    case "order":
      return { ...state, order: event.data, preview: null, askedAgain: false };
    case "error":
      return reducer(state, { type: "notice", text: event.data.message });
    case "done":
      return state;
  }
}

export function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "loaded":
      return {
        ...initialState,
        loaded: true,
        busy: action.history.answering,
        entries: action.history.answering
          ? [...fromHistory(action.history), { kind: "genie", text: "", steps: [] }]
          : fromHistory(action.history),
        cart: action.cart,
        preview: action.history.preview,
        askedAgain: action.history.asked_again,
        order: action.order,
      };
    case "synced":
      return {
        ...state,
        cart: action.cart,
        preview: action.history.preview,
        askedAgain: action.history.asked_again,
      };
    case "sent":
      return {
        ...state,
        busy: true,
        entries: [
          ...state.entries,
          { kind: "user", text: action.text },
          { kind: "genie", text: "", steps: [] },
        ],
      };
    case "unsent":
      return { ...state, entries: state.entries.slice(0, -2) };
    case "event":
      return onEvent(state, action.event);
    case "finished": {
      const last = state.entries.at(-1);
      const empty = last?.kind === "genie" && !last.text && !last.steps.length;
      return {
        ...state,
        busy: false,
        entries: empty ? state.entries.slice(0, -1) : state.entries,
      };
    }
    case "notice":
      return { ...state, entries: [...state.entries, { kind: "notice", text: action.text }] };
    case "cart":
      return { ...state, cart: action.cart };
    case "order":
      return { ...state, order: action.order };
    case "dismissed":
      return { ...state, preview: null, askedAgain: false };
    case "cleared":
      return { ...state, entries: [], preview: null, askedAgain: false };
  }
}

const TRACK_EVERY = 4000;
const CHECK_REPLY_EVERY = 2000;
const isMoving = (order: Order | null) =>
  order !== null && order.status !== "DELIVERED" && order.status !== "CANCELLED";

/** The chat, cart and latest order of the signed-in user. */
export function useSession(api: Api, onSignedOut: () => void) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const abort = useRef<AbortController | null>(null);
  const running = useRef(false); // set at once, unlike state.busy

  const report = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) onSignedOut();
      else if (error instanceof ApiError) dispatch({ type: "notice", text: error.message });
      else throw error;
    },
    [onSignedOut],
  );

  /** The server decides which preview can still be ordered, so ask it. */
  const sync = useCallback(async () => {
    const [history, cart] = await Promise.all([api.history(), api.cart()]);
    dispatch({ type: "synced", history, cart });
  }, [api]);

  const load = useCallback(async () => {
    try {
      const [history, cart, order] = await Promise.all([
        api.history(),
        api.cart(),
        api.latestOrder(),
      ]);
      dispatch({ type: "loaded", history, cart, order: isMoving(order) ? order : null });
    } catch (error) {
      report(error);
    }
  }, [api, report]);

  useEffect(() => {
    void load();
    return () => abort.current?.abort();
  }, [load]);

  /** Returns false if the message never reached Genie, so it can be sent again. */
  const talk = useCallback(
    async (body: { message: string } | { confirm: string }): Promise<boolean> => {
      if (running.current) return false;
      running.current = true;
      const controller = (abort.current = new AbortController());
      const text = "message" in body ? body.message : "Yes, place the order.";
      let accepted = false;
      dispatch({ type: "sent", text });
      try {
        await api.chat(
          body,
          (event) => {
            accepted = true;
            dispatch({ type: "event", event });
          },
          controller.signal,
        );
      } catch (error) {
        if (controller.signal.aborted) return true;
        accepted ||= error instanceof ApiError && error.code === "dropped";
        if (!accepted) dispatch({ type: "unsent" });
        report(error);
      } finally {
        running.current = false;
        if (!controller.signal.aborted) {
          await sync().catch(() => {}); // the events already gave us a good copy
          dispatch({ type: "finished" });
        }
      }
      return accepted;
    },
    [api, report, sync],
  );

  // The page was reloaded while Genie was answering: wait for the finished reply.
  useEffect(() => {
    if (!state.busy || running.current) return;
    const timer = setTimeout(load, CHECK_REPLY_EVERY);
    return () => clearTimeout(timer);
  }, [state, load]);

  const act = useCallback(
    async (work: () => Promise<void>) => {
      try {
        await work();
      } catch (error) {
        report(error);
      }
    },
    [report],
  );

  const actions = useMemo(
    () => ({
      say: (message: string) => talk({ message }),
      confirm: (id: string) => talk({ confirm: id }),
      setQuantity: (dishId: string, quantity: number) =>
        act(async () => {
          dispatch({ type: "cart", cart: await api.setQuantity(dishId, quantity) });
          dispatch({ type: "dismissed" }); // it showed the old cart
        }),
      dismissPreview: () =>
        act(async () => {
          await api.dismissPreview();
          dispatch({ type: "dismissed" });
        }),
      cancelOrder: (id: string) =>
        act(async () => dispatch({ type: "order", order: await api.cancelOrder(id) })),
      clearChat: () =>
        act(async () => {
          await api.clearChat();
          dispatch({ type: "cleared" });
        }),
      sync: () => act(sync),
      load,
    }),
    [act, api, load, sync, talk],
  );

  useTracking(api, state.order, dispatch);
  return { state, actions };
}

function useTracking(api: Api, order: Order | null, dispatch: Dispatch<Action>) {
  const id = isMoving(order) ? order!.id : null;
  useEffect(() => {
    if (id === null) return;
    let current = true;
    const timer = setInterval(() => {
      api.order(id).then(
        (latest) => current && dispatch({ type: "order", order: latest }),
        () => {}, // try again next time
      );
    }, TRACK_EVERY);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [api, id, dispatch]);
}
