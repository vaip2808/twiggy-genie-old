// The whole app in a simulated browser, with a fake API that streams real event text.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { App } from "./App";
import type { Cart, ChatEvent, ChatHistory, Order, Preview } from "./types";

const restaurant = { id: "R001", name: "Dosa Corner" };
const line = { dish_id: "D1", name: "Masala Dosa", price: 200, quantity: 1, line_total: 200 };
const cart: Cart = {
  restaurant,
  items: [{ ...line, blocked_reasons: [] }],
  total: 200,
  eta_minutes: 25,
};
const noCart: Cart = { restaurant: null, items: [], total: 0, eta_minutes: null };
const preview: Preview = {
  confirmation_id: "abc",
  expires_at: new Date(Date.now() + 600_000).toISOString(),
  restaurant,
  items: [line],
  total: 200,
  address: "12 MG Road",
  eta_minutes: 25,
  over_budget: true,
  needs_second_confirmation: false,
  warnings: ["This is over your budget."],
};
const order: Order = {
  id: "o1",
  status: "PLACED",
  restaurant_name: "Dosa Corner",
  items: [line],
  total: 200,
  address: "12 MG Road",
  can_cancel: true,
};

type Call = { method: string; path: string; body: any; token: string | null };
let calls: Call[];
let server: {
  history: ChatHistory;
  cart: Cart;
  orders: Order[];
  /** Overrides the answer to one request, by "METHOD /path". */
  answers: Record<string, () => Response>;
};

const events = (...list: ChatEvent[]) =>
  list.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e.data)}\n\n`).join("");
const done: ChatEvent = { type: "done", data: { seconds: 1, tool_calls: 1 } };
const stream = (text: string) => new Response(text);
const fail = (status: number, code: string, message: string, details?: unknown) =>
  Response.json({ error: { code, message, details } }, { status });
const sent = (path: string) => calls.filter((c) => c.path === path && c.method !== "GET");

beforeEach(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  localStorage.setItem("twiggy-token", "t1");
  calls = [];
  server = {
    history: { messages: [], preview: null, answering: false, asked_again: false },
    cart: noCart,
    orders: [],
    answers: {},
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const headers = init.headers as Record<string, string>;
    const path = url.replace("/api", "");
    const method = init.method!;
    calls.push({
      method,
      path,
      body: init.body ? JSON.parse(init.body as string) : undefined,
      token: headers.Authorization ?? null,
    });
    const answer = server.answers[`${method} ${path}`];
    if (answer) return answer();
    if (method === "DELETE") return new Response(null, { status: 204 });
    if (path === "/chat") return Response.json(server.history);
    if (path === "/cart") return Response.json(server.cart);
    if (path.startsWith("/orders?")) return Response.json({ orders: server.orders });
    throw new Error(`unexpected request ${method} ${path}`);
  });
});
afterEach(() => {
  cleanup();
  localStorage.clear();
});

async function say(user: ReturnType<typeof userEvent.setup>, text: string) {
  await screen.findByRole("log");
  await screen.findByText("Your cart");
  await user.type(screen.getByLabelText("Message to Genie"), `${text}{Enter}`);
}

test("shows the reply, what Genie did, the cart and the preview", async () => {
  const user = userEvent.setup();
  render(<App />);
  server.answers["POST /chat"] = () => {
    server.cart = cart;
    server.history.preview = preview;
    return stream(
      events(
        { type: "tool_start", data: { step: 1, tool: "search_restaurants" } },
        {
          type: "tool_end",
          data: { step: 1, tool: "search_restaurants", ok: true, summary: "4 found" },
        },
        { type: "cart", data: cart },
        { type: "preview", data: preview },
        { type: "text", data: { text: "Shall I " } },
        { type: "text", data: { text: "order **it**? <b>x</b>" } },
        done,
      ),
    );
  };
  await say(user, "a dosa");
  expect(await screen.findByText("4 found")).toBeTruthy();
  expect(screen.getByText("a dosa")).toBeTruthy();
  expect(screen.getByText("it").tagName).toBe("STRONG");
  expect(screen.getByText(/<b>x<\/b>/)).toBeTruthy(); // stays text, never HTML
  const card = await screen.findByRole("region", { name: "Check your order" });
  for (const text of ["12 MG Road", "This is over your budget."])
    expect(within(card).getByText(text)).toBeTruthy();
  expect(sent("/chat")[0]).toMatchObject({ body: { message: "a dosa" }, token: "Bearer t1" });
});

test("Confirm sends the confirmation id and shows the order", async () => {
  server.history.preview = preview;
  server.cart = cart;
  const user = userEvent.setup();
  render(<App />);
  server.answers["POST /chat"] = () => {
    server.cart = noCart;
    server.history.preview = null;
    return stream(events({ type: "order", data: order }, done));
  };
  await user.click(await screen.findByRole("button", { name: "Confirm order" }));
  expect(await screen.findByText("Your order from Dosa Corner")).toBeTruthy();
  expect(sent("/chat").map((c) => c.body)).toEqual([{ confirm: "abc" }]);
  await waitFor(() => expect(screen.queryByText("Check your order")).toBeNull());
});

test("an order above ₹2,000 needs a second press", async () => {
  const big = { ...preview, total: 3430, needs_second_confirmation: true };
  server.history.preview = big;
  const user = userEvent.setup();
  render(<App />);
  server.answers["POST /chat"] = () => {
    server.history.asked_again = true;
    return stream(
      events({ type: "confirm_again", data: { confirmation_id: "abc" } }, done),
    );
  };
  await user.click(await screen.findByRole("button", { name: "Confirm order" }));
  expect(await screen.findByText("Confirm ₹3,430 once more")).toBeTruthy();
  expect(sent("/chat")).toHaveLength(1);
  await user.click(screen.getByRole("button", { name: "Yes, order for ₹3,430" }));
  expect(sent("/chat")).toHaveLength(2);
});

test("Cancel tells the server, so a later yes can't order it", async () => {
  server.history.preview = preview;
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByText("Check your order")).toBeNull());
  expect(sent("/chat/preview")[0]!.method).toBe("DELETE");
});

test("an expired preview can't be confirmed", async () => {
  server.history.preview = { ...preview, expires_at: new Date(0).toISOString() };
  render(<App />);
  expect(await screen.findByText(/preview has expired/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Confirm order" })).toBeNull();
});

test("changing the cart removes the old preview", async () => {
  server.history.preview = preview;
  server.cart = cart;
  const two = { ...cart, items: [{ ...cart.items[0]!, quantity: 2 }], total: 400 };
  server.answers["PATCH /cart/items/D1"] = () => Response.json(two);
  server.answers["DELETE /cart/items/D1"] = () => Response.json(noCart);
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name: "One more" }));
  expect(await screen.findByText("₹400")).toBeTruthy();
  expect(screen.queryByText("Check your order")).toBeNull();
  expect(sent("/cart/items/D1")[0]!.body).toEqual({ quantity: 2 });

  await user.click(screen.getByRole("button", { name: "One less" }));
  expect(sent("/cart/items/D1")[1]!.body).toEqual({ quantity: 1 });
});

test("a refused message goes back in the box", async () => {
  server.answers["POST /chat"] = () => fail(429, "too_many_requests", "Try again in 9 seconds.");
  const user = userEvent.setup();
  render(<App />);
  await say(user, "a dosa");
  expect((await screen.findByRole("alert")).textContent).toBe("Try again in 9 seconds.");
  const box = screen.getByLabelText<HTMLTextAreaElement>("Message to Genie");
  await waitFor(() => expect(box.value).toBe("a dosa"));
});

test("a dropped connection is reported and the cart is read again", async () => {
  const user = userEvent.setup();
  render(<App />);
  server.answers["POST /chat"] = () => {
    server.cart = cart;
    return stream(events({ type: "text", data: { text: "Looking" } }));
  };
  await say(user, "a dosa");
  expect((await screen.findByRole("alert")).textContent).toContain("connection dropped");
  expect(await screen.findByText("Masala Dosa")).toBeTruthy();
});

test("a reply being written during a reload appears when it is ready", async () => {
  server.history.answering = true;
  server.history.messages = [{ role: "user", text: "a dosa", tools: [] }];
  render(<App />);
  expect(await screen.findByText("Genie is thinking")).toBeTruthy();
  server.history.answering = false;
  server.history.messages.push({ role: "genie", text: "Found one", tools: ["get_menu"] });
  expect(await screen.findByText("Found one", {}, { timeout: 4000 })).toBeTruthy();
  expect(screen.queryByText("Genie is thinking")).toBeNull();
  expect(screen.getByText("Read the menu")).toBeTruthy();
});

test("an old session returns to the login page", async () => {
  server.answers["GET /chat"] = () => fail(401, "unauthorized", "Invalid token.");
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain("session has ended");
  expect(localStorage.getItem("twiggy-token")).toBeNull();
});

test("signing up sends the diet and allergies the user chose", async () => {
  localStorage.clear();
  server.answers["POST /auth/signup"] = () => Response.json({ token: "new" }, { status: 201 });
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("button", { name: "Create an account" }));
  for (const radio of screen.getAllByRole<HTMLInputElement>("radio"))
    expect(radio.checked).toBe(false); // nothing is guessed
  await user.type(screen.getByLabelText("Email"), "a@example.com");
  await user.type(screen.getByLabelText("Password"), "long enough");
  await user.click(screen.getByLabelText("Jain"));
  await user.click(screen.getByLabelText("Tree nuts"));
  await user.selectOptions(screen.getByLabelText("City"), "Pune");
  await user.type(screen.getByLabelText("Delivery address"), "4 FC Road");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  await screen.findByText("What do you feel like eating?");
  expect(sent("/auth/signup")[0]!.body).toEqual({
    email: "a@example.com",
    password: "long enough",
    address: "4 FC Road",
    city: "Pune",
    diet: "jain",
    allergens: ["tree_nut"],
    budget: null,
  });
  expect(localStorage.getItem("twiggy-token")).toBe("new");
});

test("a wrong password shows the server's message", async () => {
  localStorage.clear();
  server.answers["POST /auth/login"] = () => fail(401, "unauthorized", "Wrong email or password.");
  const user = userEvent.setup();
  render(<App />);
  await user.type(screen.getByLabelText("Email"), "a@example.com");
  await user.type(screen.getByLabelText("Password"), "nope");
  await user.click(screen.getByRole("button", { name: "Log in" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Wrong email or password.");
});

test("saving the profile sends only the preferences", async () => {
  const saved = { city: "Pune", diet: "veg", allergens: [], address: "x", budget: 500 };
  const profile = { ...saved, email: "a@example.com", lat: 1, lng: 2 };
  server.answers["GET /profile"] = () => Response.json(profile);
  server.answers["PATCH /profile"] = () => Response.json(profile);
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name: "Profile" }));
  await user.click(await screen.findByLabelText("Peanut"));
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(screen.queryByText("Your profile")).toBeNull());
  expect(sent("/profile")[0]!.body).toEqual({ ...saved, allergens: ["peanut"] });
});
