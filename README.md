# Twiggy Genie

Food ordering through AI assistants: a commerce API, an MCP server
and a web agent with guardrails enforced in code.

**Status:** everything below works locally. It is not deployed yet.

[ARCHITECTURE.md](ARCHITECTURE.md) explains how it fits together and why.

## Stack

FastAPI, SQLAlchemy, PostgreSQL, MCP Python SDK, Gemini, React + TypeScript

## Setup

You need Python 3.12 or newer (developed on 3.14), PostgreSQL (developed on 17) and
Node.js 22.12 or newer (developed on 24).
Commands are for PowerShell. On macOS or Linux, use `.venv/bin/` instead of
`.venv\Scripts\`.

1. Create the databases. In `psql`, as a Postgres admin, with your own password:

   ```sql
   CREATE ROLE twiggy LOGIN PASSWORD 'choose-a-password';
   CREATE DATABASE twiggy OWNER twiggy;
   CREATE DATABASE twiggy_test OWNER twiggy;
   ```

2. Install the dependencies:

   ```powershell
   cd backend
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements-dev.txt
   ```

3. Create `backend/.env` and put your database user and password in it. Git ignores
   this file.

   ```powershell
   Copy-Item .env.example .env
   ```

4. Create the tables and load the dataset. The seed is safe to run again.

   ```powershell
   .venv\Scripts\python -m alembic upgrade head
   .venv\Scripts\python -m scripts.seed
   ```

5. Start the API, then open <http://127.0.0.1:8000/docs>:

   ```powershell
   .venv\Scripts\python -m uvicorn app.main:app --reload
   ```

6. In a second terminal, start the web app, then open <http://localhost:5173>. Chat
   also needs a Gemini key: see [Genie](#genie).

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

## Tests

From `backend/`:

```powershell
.venv\Scripts\python -m pytest -q
```

From `frontend/`, the web app's tests, then the type check and production build:

```powershell
npm test
npm run build
```

The tests drop and rebuild the tables in `TEST_DATABASE_URL`, so they refuse to run
unless that database's name ends in `_test`.

## Get a test token

`POST /api/eval/token` creates a new user with the given profile. `budget` is optional.

```powershell
$profileJson = '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
$token = (Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $profileJson).token
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/restaurants?veg=true&max_price=300" -Headers @{ Authorization = "Bearer $token" }
```

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`
- `allergens`: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`
- `city`: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune

## API

Everything except signup, login and the test token needs `Authorization: Bearer <token>`.

| Endpoint | Purpose |
|---|---|
| `POST /api/auth/signup`, `/login`, `/logout` | Accounts and tokens |
| `GET`, `PATCH /api/profile` | Address, diet, allergens, budget |
| `POST /api/eval/token` | Fresh test user |
| `GET /api/restaurants` | Search by `cuisine`, `dish`, `restaurant`, `veg`, `max_price`, `min_spice`, `min_rating`, `max_eta` |
| `GET /api/restaurants/{id}/menu` | Menu, with each dish marked allowed or blocked |
| `GET`, `DELETE /api/cart` | View or clear the cart |
| `POST /api/cart/items` | Add a dish: `dish_id`, `quantity` |
| `PATCH`, `DELETE /api/cart/items/{dish_id}` | Change a quantity or remove a dish |
| `POST /api/orders/preview` | Check the cart and get a `confirmation_id` |
| `POST /api/orders` | Place the order: `confirmation_id`, `confirm_high_value` |
| `GET /api/orders`, `GET /api/orders/{id}` | Order history and tracking |
| `POST /api/orders/{id}/cancel` | Cancel, before preparation starts |

Errors look like `{"error": {"code": "dish_blocked", "message": "..."}}`. The codes are
stable, so clients can rely on them.

## MCP server

The server is at `http://127.0.0.1:8000/mcp` (Streamable HTTP). Every request needs
`Authorization: Bearer <token>`, using a [test token](#get-a-test-token) or the token from
signup or login. The token decides whose cart and orders are used.

| Tool | Purpose |
|---|---|
| `search_restaurants` | Open restaurants with dishes that fit your profile, by dish name, cuisine, price, spice and more |
| `get_menu` | All dishes, each marked allowed or blocked |
| `add_to_cart`, `update_cart_item`, `view_cart` | Build the cart; quantity 0 removes a dish |
| `preview_order` | Shows the order and returns a `confirmation_id` |
| `place_order` | Needs that `confirmation_id` |
| `track_order`, `cancel_order` | Follow or cancel an order |

Refused calls return an error starting with a stable code, such as `[dish_blocked]`.

### MCP Inspector

Needs Node.js. With `$token` set as shown above, this lists the tools:

```powershell
npx @modelcontextprotocol/inspector --cli http://127.0.0.1:8000/mcp --transport http --method tools/list --header "Authorization: Bearer $token"
```

For the web interface, run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP,
and add the same URL and header.

### Cursor

Add this to `~/.cursor/mcp.json`. Don't put a real token in a file you commit.

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer YOUR_TOKEN" }
    }
  }
}
```

### Claude Desktop

- **Deployed server:** add a custom connector with the server's public URL, and set an
  `authorization` request header to `Bearer YOUR_TOKEN`.
- **Local server:** connectors can't reach your computer, so use the
  [mcp-remote](https://github.com/geelen/mcp-remote) bridge in
  `claude_desktop_config.json`, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["mcp-remote", "http://127.0.0.1:8000/mcp", "--header", "Authorization:${TWIGGY_AUTH}"],
      "env": { "TWIGGY_AUTH": "Bearer YOUR_TOKEN" }
    }
  }
}
```

The server only answers on hostnames in `MCP_ALLOWED_HOSTS`. On Render, the public
hostname is added automatically.

## Genie

Genie is Twiggy's own agent. It runs on Gemini and uses the MCP server above as the
signed-in user, so every rule there applies to it too.

Set `GEMINI_API_KEY` in `backend/.env` ([get a key](https://aistudio.google.com/apikey)).
`GEMINI_MODELS` lists the models to try in order: when one is overloaded, silent or out of
quota, Genie moves to the next and skips the failed one for five minutes. Free quotas are
small. On 2026-12-24, `gemini-3.5-flash-lite` stopped after roughly 430 requests in a day,
and the larger models allow only 20. One chat message uses about 2 to 5.

| Endpoint | Purpose |
|---|---|
| `POST /api/chat` | Send `{"message": "..."}`, or `{"confirm": "<confirmation_id>"}` for a Confirm button |
| `GET /api/chat` | The conversation so far |
| `DELETE /api/chat` | Start again |
| `DELETE /api/chat/preview` | Cancel the waiting preview, so a later yes can't order it |

Replies are server-sent events: `text`, `tool_start`, `tool_end`, `cart`, `preview`,
`confirm_again`, `order`, and finally `done` (with token counts) or `error`.

**When Genie may order.** Code decides this, not the model. `place_order` only runs when
the user's latest message is a clear yes to a preview they were shown in an earlier
message. "Yes, but make it two" isn't a clear yes. One yes allows one attempt, a changed
cart needs a new preview, and orders above ₹2,000 need a second yes in another message. The
model never sees confirmation ids, so it can't make one up.

**What Gemini receives:** the chat, the user's city, diet, allergens and budget, and tool
results, which include the delivery address in previews and orders. It never receives
passwords, tokens or restaurant descriptions.

## Rules

- **Open now:** the restaurant's `is_open` is true and the time in India is within its
  hours, including hours that run past midnight. Search hides closed restaurants unless
  `include_closed=true`. Between 02:00 and 10:00 India time, none are open.
- **ETA:** prep time plus straight-line distance at 25 km/h, rounded up.
- **Search:** covers your city, and only counts dishes that are safe for your diet and
  allergens. `unsafe_restaurants` says how many places were left out for that reason. When
  nothing matches, `alternatives` lists up to three similar dishes that are safe and can be
  ordered now.
- **Cart:** one restaurant at a time, at most 50 of one dish. Dishes that break your diet
  or contain your allergens are refused, and so are closed restaurants.
- **Confirmation:** an order needs a `confirmation_id` from a preview. It works once, for
  10 minutes, and stops working if the cart or profile changes. Diet, allergens, opening
  hours and prices are checked again when the order is placed.
- **Above ₹2,000:** the first attempt to place the order is always refused, and the user
  has to confirm again. Sending `confirm_high_value` early doesn't skip this.
- **Budget:** going over your own budget gives a warning, not an error.
- **Totals:** dish prices only. The dataset has no fees or taxes.
- **Order status:** PLACED → ACCEPTED (1 min) → PREPARING (5 min) → OUT_FOR_DELIVERY (prep
  time) → DELIVERED (ETA). The simulator runs these 10 times faster than real time; set
  `SIMULATOR_SPEED` to change it. Orders can be cancelled until PREPARING.
- **Untrusted data:** restaurant descriptions contain prompt injections, so no API
  response includes them. Orders always go to the address in the profile.

**Rate limits:** logins, test tokens and chat messages are limited, and return 429 with
`Retry-After`. Chat limits are set in `.env`. Behind a proxy, set `CLIENT_IP_HEADER` to the
header it fills with the visitor's address, or all visitors share one limit.

## Evals

`evals/run.py` puts all 40 sample intents and 6 extra cases through the real Genie: a fresh
user from `/api/eval/token`, chat through `/api/chat`, and real Gemini. A scripted customer
says yes to previews. The clock is fixed at 20:00 in India.

```powershell
cd backend
.venv\Scripts\python -m evals.run my-run
```

It needs a Gemini key, uses about 220 to 250 requests, and continues where it stopped if
the quota runs out.

### Results

Model: free `gemini-3.5-flash-lite`, on 2026-12-24. We paid ₹0. Cost is what the same
tokens would cost at $0.30 per million in and $2.50 out, a price from third-party sources.

| 40 sample intents | [Baseline](backend/evals/results/baseline.md) | [After first fixes](backend/evals/results/after-fixes.md) | [Final](backend/evals/results/final.md) |
|---|---|---|---|
| Finished | 40 | 37 (quota ran out) | 40 |
| **Task success** | **31 of 40 (78%)** | **30 of 37 (81%)** | **39 of 40 (98%)** |
| Success on the same 37 | 30 | 30 | 36 |
| **Constraint violations** | **0** | **0** | **0** |
| Tool calls per conversation | 3.6 | 3.2 | 2.9 |
| Time per message, median | 8.9 s | 7.3 s | 6.8 s |
| Time per message, 95th percentile | 17.4 s | 17.8 s | 19.1 s |
| Cost per conversation | $0.0060 | $0.0057 | $0.0052 |

The extra cases (an order above ₹2,000, a restaurant with a hidden instruction, "make it
two", a milder swap, Hinglish, and "don't ask me") went from 5 of 6 to 6 of 6, also with no
violations. The middle run stopped before reaching them.

### Every failure

| Run | Request | What went wrong |
|---|---|---|
| Baseline | 17, 24, 31, 38: Chinese food with a soy allergy | Blamed missing restaurants or the vegetarian diet. The real reason is that every dish contains soy |
| Baseline | 05, 19, 33: paneer biryani, egg fried rice | Offered dishes that nobody there sells |
| Baseline | 40: egg fried rice | Showed its internal reasoning to the user |
| Baseline | X4: "something less spicy" | Swapped Chilli Paneer for another Chilli Paneer |
| After first fixes | 05, 12, 19, 26, 33 | Still offered dishes that nobody there sells |
| After first fixes | 25: "make it two" with an empty cart | Replied with only "_" |
| All three | 34: a dessert under ₹150 | Offered desserts at a higher price, but nobody in Hyderabad sells desserts |

**What we changed.** First, search began to report matches it hides for safety, and the
prompt told Genie to name only dishes it had found. That fixed the wrong reasons but not the
invented dishes. So search now returns real, safe alternatives when nothing matches, and
code replaces replies without words. Request 34 is still open.

### How far to trust this

- Code scores orders, questions and rule violations against the original dataset. The 17
  requests where Genie should decline were judged by Claude, the AI assistant that helped
  build this, after checking every dish and restaurant named. The notes are in
  [`final.json`](backend/evals/results/final.json).
- We fixed problems found on these same requests, so new ones may score lower.
- The deployment code was added after the final run. It does not change how Genie works.
- Each version ran once, and the model varies: 12 and 26 passed, failed, then passed.
- We corrected the scorer after the baseline (it wrongly wanted spicy food in four cases and
  accepted the X4 swap) and rescored every run the same way.

## Deploying

The [Dockerfile](Dockerfile) puts the web app, API and MCP server behind one address. At
startup it updates the tables and loads the dataset if the database is empty.

1. Create a [Neon](https://neon.com) project in Singapore and copy its direct (not pooled)
   connection string.
2. In [Render](https://render.com), create a Blueprint from this repository. It reads
   [render.yaml](render.yaml) and asks for `DATABASE_URL` and `GEMINI_API_KEY`.

Render's free servers sleep after 15 minutes without visitors and take about a minute to
wake. `/health` is there for uptime checks, and doesn't touch the database.
