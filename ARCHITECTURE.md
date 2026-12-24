# Architecture

Twiggy Genie has three parts: a commerce API, an MCP server, and Genie, a web agent. They
run as one FastAPI app with one Postgres database.

```mermaid
flowchart LR
    web[Web app<br/>React] -->|/api| rest[REST routes]
    web -->|/api/chat, streamed| genie[Genie]
    clients[Claude, Cursor,<br/>MCP Inspector] -->|/mcp + bearer token| mcp[MCP server]
    genie <-->|messages and tool calls| gemini[Gemini]
    genie -->|same MCP tools,<br/>as the signed-in user| mcp
    rest --> services[Service layer<br/>all business rules]
    mcp --> services
    services --> db[(Postgres)]
```

| Folder | Job |
|---|---|
| `backend/app/services` | Every rule: diet, allergens, opening hours, carts, confirmations, orders, limits |
| `backend/app/api` | Thin REST routes |
| `backend/app/mcp` | Thin MCP tools |
| `backend/app/agent` | Genie: prompt, model client, tool loop, consent check |
| `backend/evals` | Runs and scores the sample intents |
| `frontend/src` | Chat, cart, preview and order tracking |

**One service layer.** REST and MCP call the same functions, so a rule can't hold in one and
be missing in the other. Genie has no private shortcut: it is an MCP client like any other.

## One order, step by step

1. "Something spicy under ₹300" goes to `/api/chat`. Genie sends Gemini the chat, the user's
   city, diet, allergens and budget, and the tool list.
2. Gemini asks for tools: search, add to cart, preview. Genie runs them over MCP with the
   user's token and streams each step to the browser.
3. `preview_order` stores what the user would agree to (dishes, prices, total, address, ETA)
   under a random confirmation id that lasts 10 minutes.
4. The user says yes. Code checks that it is a clear yes, and only then does `place_order`
   run with that id.

## Why the confirmation id lives in code

A prompt is a request, and a model can ignore it, misread it or be talked out of it. So the
model isn't trusted with the decision:

- **The server** refuses `place_order` without an id that is this user's, unused, unexpired
  and from the latest preview. Changing the cart or profile cancels it. Everything is
  checked again when ordering, and must still equal the preview. This protects orders from
  any MCP client, not only Genie.
- **Genie** never shows the id to the model, and removes the arguments from the model's
  version of `place_order`. The model can't invent an id or claim a second yes.
- **Consent** is read by code from the user's own message (`agent/consent.py`). Every word
  must belong to a plain yes, so "yes, but make it two" doesn't count. One yes allows one
  attempt.
- **Above ₹2,000**, the server always refuses the first attempt, even if the client claims
  that the user already confirmed twice.

An outside client could still call `place_order` without asking its user. The server can't
see that conversation. It guarantees that a preview of exactly this order came first, and
the tool descriptions tell the client to ask.

## How Genie decides to ask or act

The model decides, following one rule in the prompt: if the message gives something to go on
(a dish, cuisine, price, taste or diet), act all the way to a preview. If it gives nothing
("something nice"), or refers to something missing ("make it two" with an empty cart), ask one
short question.

Acting early is safe because a preview costs nothing and can be changed. The one step that
matters, placing the order, isn't left to the model. A turn is also limited to 10 tool calls.

## Untrusted restaurant data

Some restaurant descriptions contain hidden instructions. We don't try to detect them.
Descriptions are stored, but no API or MCP response has a field for them, so they never
reach a model. The delivery address comes only from the profile, and no tool can change it.

## Data and accounts

- Every cart, order, confirmation and chat belongs to one user, who is always taken from the
  bearer token, never from an argument. Another user's order looks like it doesn't exist.
- Passwords are hashed with Argon2. Tokens expire.
- Each change to a cart, profile or order first locks the user's row, so two requests at
  once can't order twice.
- The database also checks its own values, such as cities, allergens and quantities.
- Order status is worked out from the time since the order was placed, so no background job
  is needed and a restart loses nothing.

## One eval failure, and what changed

**Request:** "egg fried rice please", from a user allergic to egg. Genie correctly refused,
then offered "chicken fried rice", which nobody in the city sells.

**First fix, in the prompt:** only name dishes that a search returned. In the next run it
invented dishes in five conversations instead of three.

**Why:** the search returned nothing, so Genie had nothing real to offer.

**Second fix, in code:** when nothing matches, search returns up to three similar dishes that
are safe and can be ordered now. In the final run it invented none for these requests, and
offered Schezwan Fried Rice instead. The [README](README.md#evals) lists every failure,
including one that is still open.

## Deployment

One Docker container serves the site, `/api` and `/mcp` from one address, so the browser
needs no cross-origin rules. It is stateless: chats, carts and rate limits are in Postgres.

- `/mcp` only answers on known hostnames, which blocks DNS rebinding.
- Rate limits use the visitor address set by the host's proxy.
- Daily chat limits protect the free Gemini quota. MCP clients bring their own model, so
  they keep working when it runs out.

## Known limits

- The free host sleeps when unused, so the first visit can take about a minute.
- Distances are straight lines, and totals have no fees or taxes, because the dataset has
  neither.
- The web app keeps its token in the browser's local storage. A script injected into the
  page could read it, so the app never renders chat or restaurant text as HTML.
- There is no password reset or email verification.
