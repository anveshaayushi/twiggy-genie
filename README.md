# Twiggy Genie

Food ordering for AI assistants: a commerce API, a remote MCP server, and Genie, a web agent that uses the same MCP tools.

- **Live app:** _add your URL_
- **MCP endpoint:** `_your URL_/mcp` (Streamable HTTP, bearer token per user)
- **How it works:** [ARCHITECTURE.md](ARCHITECTURE.md)

## Get a test token

```bash
curl -X POST https://YOUR-APP/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
# {"token":"twg_..."}
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Each call creates a new user. You can also sign up in the web app and press **Copy token**.

## Connect an MCP client

**MCP Inspector**

```bash
npx @modelcontextprotocol/inspector --cli https://YOUR-APP/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list
```

**Cursor** (`.cursor/mcp.json`)

```json
{ "mcpServers": { "twiggy": { "url": "https://YOUR-APP/mcp", "headers": { "Authorization": "Bearer TOKEN" } } } }
```

**Claude** (Desktop or claude.ai): add a custom connector with the URL above, no sign-in, and a request header `authorization` = `Bearer TOKEN`.

## Tools

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

`place_order` needs the `confirmation_id` from `preview_order`. It lasts 10 minutes, works once, and dies if the cart changes. Above your budget or ₹2,000 the first call is refused; after the user agrees again, call it with `confirm_over_limit=true`.

## Run locally

With Docker:

```bash
LLM_API_KEY=your-key docker compose up --build    # http://localhost:8000
```

Without Docker (Python 3.13, Node 22, a Postgres database):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                              # fill in DATABASE_URL and LLM_API_KEY
(cd web && npm ci && npm run build)
uvicorn app.main:app --reload                     # creates tables and loads the dataset on first start
```

Tests use their own database, which they wipe: set `TEST_DATABASE_URL`, or create a local `twiggy_test`.

```bash
pytest
```

## Deploy (Render + Neon)

1. Create a Postgres database on Neon and copy its connection string.
2. On Render, create a **Web Service** from this repo with the Docker runtime.
3. Set `DATABASE_URL`, `LLM_API_KEY`, `LLM_MODEL=gemini-3.8-flash`, and health check path `/healthz`.
4. Run one instance: the per-user chat lock and token rate limit live in memory.
5. Free services sleep after 15 minutes idle and take about a minute to wake. Ping `/healthz` every 10 minutes from a cron service, or use a paid instance.

## Evals

```bash
python evals/run.py --base-url http://localhost:8000 --delay 5
```

The script runs the 40 sample intents through Genie and checks every preview, cart and order against the dataset files.

- A request the data can satisfy passes when the expected behaviour happens: an order after "yes", or a clarifying question.
- Some requests cannot be satisfied (for example, Pune and Delhi have no biryani restaurant). Those pass when nothing is ordered. Read their transcripts to check Genie said so honestly.
- Any constraint violation fails the intent.

### Results

_Not run yet. Paste the table from `evals/results/` here, with the model name and date._

## Assumptions

| Topic | Choice |
|---|---|
| Closed restaurants | `is_open: false` always refuses. |
| Opening hours (IST) | Enforced for signed-up users. **Eval tokens skip them**, so tests behave the same at any hour. |
| Location | No geocoder: a user without coordinates is at the centre of their city's restaurants. |
| ETA | Longest prep time in the order + straight-line distance at 20 km/h. |
| Price | Sum of dish prices. The dataset has no fees or taxes. |
| Budget | The profile budget needs a second confirmation when exceeded. A limit stated in the request ("under ₹300") is a hard cap. |
| Allergens | The dataset's labels are trusted. An allergen it does not track (for example fish) is matched on dish names, with a warning. |
| Spice level | The data uses 0 to 5. |
