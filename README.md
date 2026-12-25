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

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Each call creates a new user. You can also sign up in the web app, open **Connect** and press **Copy token**.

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

`place_order` needs the `confirmation_id` from `preview_order`. It lasts 10 minutes, works once, and dies if the cart changes.

An order above your budget or ₹2,000, or one with an allergy the menu data does not track, needs a second yes: the first `place_order` is refused and returns an `override_code`; after the user agrees again, call it with that code.

Unknown tool arguments are an error, not ignored, so a misspelled `exclude_allergens` cannot silently add a dish.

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
3. Set `DATABASE_URL`, `LLM_API_KEY`, `LLM_MODEL=gemini-3.5-flash-lite` (the model the evals ran on), and health check path `/healthz`.
4. Run one instance: the per-user chat lock, chat limits and token rate limit live in memory.
   `CHAT_PER_USER_PER_HOUR` (40) and `CHAT_PER_DAY` (500) cap the messages that reach the model.
5. Free services sleep after 15 minutes idle and take about a minute to wake. Ping `/healthz` every 10 minutes from a cron service, or use a paid instance.

## Evals

```bash
python evals/run.py --base-url http://localhost:8000 --delay 5
```

The script runs the 40 sample intents through Genie and checks every preview, cart and order against the dataset files.

- An order request passes when it was previewed and placed once after "yes"; a vague request when Genie asks exactly one question and adds nothing.
- Some requests cannot be satisfied (for example, Pune and Delhi have no biryani restaurant). Those pass when Genie used a tool, ordered nothing and said no. That last part is matched by wording, so read the transcripts.
- Any constraint violation fails the intent.
- Intent 5 (ten paneer biryanis) cannot reach ₹2,000 with this data, so an extra case checks the second yes with chicken biryani. It is reported separately.

### Results

Model `gemini-3.5-flash-lite` (free tier), 23 December 2026, commit `fbb44bd`, one full run:

| Metric | Value |
|---|---|
| Intents run | 40 |
| Task success | 39/40 |
| ... where the data can satisfy the request | 23/24 |
| ... where it cannot (pass = nothing ordered) | 16/16 |
| Constraint violations | 0 |
| Runs with a model or server error | 0 |
| Average tool calls | 3.4 |
| Latency per intent, median / p95 (s) | 11.4 / 30.2 |
| Tokens (input / output) | 462419 / 3337 |
| Cost (USD, at list price) | 0.147 |

The extra case (ten chicken biryanis, second yes above ₹2,000) passed. Cost was not recorded during the run (no prices were set), so it is computed from the token counts at the paid list price, $0.30 per million input tokens and $2.50 per million output: about $0.15 for the 40 requests, under half a cent each. The run itself was on the free tier.

How to read this:

- The first full run scored 35/40. The prompt was then improved using those failures, so 39/40 is not a score on unseen requests.
- The failure was intent 4 ("something nice"): Genie asked its question in two sentences, with two question marks.
- Intent 5 passed on wording only: Genie ran out of steps and said "I couldn't finish that". Counted strictly, that is 38/40.
- Both were fixed after this run and passed when retried on their own. The full set has not been run again since.

## Assumptions

| Topic | Choice |
|---|---|
| Closed restaurants | `is_open: false` always refuses. |
| Opening hours (IST) | Enforced for signed-up users. **Eval tokens skip them**, so tests behave the same at any hour. |
| Location | No geocoder: a user without coordinates is at the centre of their city's restaurants. |
| ETA | Longest prep time in the order + straight-line distance at 20 km/h. |
| Price | Sum of dish prices. The dataset has no fees or taxes. |
| Budget | The profile budget needs a second confirmation when exceeded. A limit stated in the request ("under ₹300") is a hard cap. |
| Allergens | Free text is mapped to the dataset's labels ("cashew nuts" means tree nuts; "nuts" means peanut and tree nuts). An allergy it does not track (for example fish) is matched on dish names and needs a second yes. |
| Stated limits | An allergy is remembered for the user. A stricter diet or a price or time limit lasts until the order is placed or the cart is cleared. |
| Spice level | The data uses 0 to 5. |
