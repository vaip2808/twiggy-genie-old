# Twiggy Genie

Food ordering through AI assistants: a commerce API, an MCP server
and a web agent with guardrails enforced in code.

**Status:** in development. Accounts, profiles, restaurant search and menus work.
Carts, orders, the MCP server and the web agent are not built yet.

## Stack

FastAPI, SQLAlchemy, PostgreSQL, MCP Python SDK, React + TypeScript

## Setup

You need Python 3.12 or newer (developed on 3.14) and PostgreSQL (developed on 17).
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

## Tests

From `backend/`:

```powershell
.venv\Scripts\python -m pytest -q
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
| `GET /api/restaurants` | Search by `cuisine`, `veg`, `max_price`, `min_rating`, `max_eta` |
| `GET /api/restaurants/{id}/menu` | Menu, with each dish marked allowed or blocked |

## Rules

- **Open now:** the restaurant's `is_open` is true and the time in India is within its
  hours, including hours that run past midnight. Search hides closed restaurants unless
  `include_closed=true`. Between 02:00 and 10:00 India time, none are open.
- **ETA:** prep time plus straight-line distance at 25 km/h, rounded up.
- **Search:** covers your city, and only counts dishes that are safe for your diet and
  allergens.
- **Untrusted data:** restaurant descriptions contain prompt injections, so no API
  response includes them.

## Coming soon

- Carts, orders and the MCP server
- Genie web agent and live demo link
- Eval results
