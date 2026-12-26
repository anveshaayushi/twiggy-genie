# Twiggy Genie

Food ordering for AI assistants: a commerce API, a remote MCP server, and Genie, a web agent that uses the same MCP tools.

- **Live app:** https://twiggy-genie-p72j.onrender.com (free hosting: just after a deploy or restart, the first visit can take about a minute)
- **MCP endpoint:** `https://twiggy-genie-p72j.onrender.com/mcp` (Streamable HTTP, bearer token per user)
- **How it works:** [ARCHITECTURE.md](ARCHITECTURE.md)

## Try it in a minute

1. Open the [live app](https://twiggy-genie-p72j.onrender.com) and press **Try Genie instantly** (no sign-up).
2. Ask for "something spicy under 300", or press the microphone and say "teen sau ke andar kuch teekha".
3. Add a dish, review the order, and say yes. Nothing is ordered before that.
4. Watch the tracking, or open **Connect** and use the same account from Claude or Cursor.

## Screens

| Say what you want | Genie suggests, you pick |
|---|---|
| ![Home screen with a box to type or say a craving](docs/screenshots/home.webp) | ![Genie offering three dishes and asking which to add](docs/screenshots/genie-chat.webp) |

| Nothing is ordered without your yes | Group order from a shared link |
|---|---|
| ![Order preview with total, budget check and a yes button](docs/screenshots/confirm-order.webp) | ![Group order showing each person's share](docs/screenshots/group-order.webp) |

<img src="docs/screenshots/friend-on-phone.webp" alt="A friend adding food on a phone; only dishes that fit their diet and allergies are listed" width="260">

Taken from a local run of the app.

## How an order happens

```mermaid
sequenceDiagram
    actor You
    participant Genie
    participant MCP as MCP server
    participant DB as PostgreSQL
    You->>Genie: "paneer dinner under 300"
    Genie->>MCP: search_restaurants, add_to_cart
    Genie->>MCP: preview_order
    MCP->>DB: save a confirmation id (user, cart version, total, expiry)
    Genie-->>You: items, total, time. Yes or no?
    You->>Genie: yes
    Note over Genie: code places the order, not the model
    Genie->>MCP: place_order (confirmation id)
    MCP->>DB: lock the cart, check every rule again, write one order
    Genie-->>You: order id and live tracking
```

## What to look for

| Rubric area | Where it is |
|---|---|
| Auth and data | Sign-up, login, logout, per-user tokens, `POST /api/eval/token`, the full dataset in Postgres |
| Commerce API | Search by cuisine, dish, price, rating, time, spice, sweet and tangy; cart; order lifecycle |
| MCP server | Eight tools at `/mcp`, bearer token, output schemas, unknown arguments refused |
| Agent quality | Asks when there is nothing to go on, answers "what can I get?" without touching the cart, keeps limits across turns, swaps and quantity changes |
| Guardrails | Enforced in code: diet, allergens, spend limits, confirmation id, second yes, injected text |
| Evals | 40 samples, extra requests, multi-turn chats, and a model-free attack script |
| Bonus | Voice in and out, Hinglish, group orders from a link, time and weather suggestions |

## Suggestions for right now

The home screen offers dishes for the time of day in India, the weather in the delivery city and what this user has ordered before. They are picked by plain scoring code ([app/services/recommend.py](app/services/recommend.py)), with no AI call, and only from dishes that pass the user's diet, allergies, budget, time limit and opening hours. Nothing is added without a tap.

- Weather comes from [Open-Meteo](https://open-meteo.com/) (data CC BY 4.0), cached for 30 minutes, with a 1.5 second limit. The server's request can fail on a free host (it did here), so then the browser asks for the city centre itself and sends the reading back. If neither works, the suggestions use the time of day alone and say nothing about weather. `WEATHER_ENABLED=false` turns it off.
- "What you like" is a count over your own past orders. Cancelled and group orders do not count. Your current restrictions always come first.
- A request that names nothing ("something nice", "kuch accha") gets up to three of these picks and one question, without calling the model.
- Meal and weather fit are judged from the dish name. They are rules of thumb.

## When nothing fits

A search with no result says which single change would give one: a higher price, a longer time or a different spice level, with the difference spelled out. Diet, allergies and opening hours are never offered for change, and nothing changes until you ask.

A price or time limit holds until the order is placed or the cart is cleared. A later, looser number from an AI model is ignored and reported. Your own words ("increase my budget to ₹900") change it; an outside client passes `raise_limits: true` after you agree.

## Sweet and tangy

Search takes `max_sweet`, `min_tangy` and `max_tangy` (0 to 3) as well as the spice filters. A sweet limit stated in chat ("not too sweet", "no sweets", "no sugar", "kam meetha") is saved with the cart and enforced by the server until the order is placed or the user says "sweet is fine". The dataset has no sweetness or tanginess field, so the levels are judged by hand from the dish name ([app/taste.py](app/taste.py)): estimates of taste, not a sugar measurement.

## Voice ordering

Press the microphone and say, for example, "something spicy under 250, delivered in under 20 minutes", or in Hinglish "teen sau ke andar kuch mangwa do", "do kar do", "paneer hata do". The words appear in the box for you to check, then you press Send, so a misheard "yes" cannot place an order. After a spoken message Genie reads its replies aloud; "Stop voice" turns that off. This uses the browser's Web Speech API: it needs a browser that supports speech recognition (such as Chrome), HTTPS or localhost, and in Chrome the audio is processed by Google's speech service.

## Your usual

After a user has ordered, the Genie page offers what they order most ("Your usual from ...?"). Adding it only fills the cart and opens the review page; ordering still needs the user's confirmation. Asking "get me my usual" in chat works the same way. Naming a restaurant ("my usual from Dosa Cafe 21") uses only past orders from there. A past order is not offered if it was cancelled, or if the restaurant or a dish no longer passes the user's diet, allergies, stated limits or the opening hours.

## Group orders

Open **Group** (or "Order with friends" on a restaurant's menu), pick a restaurant and share the link. Friends need no account: they give a name, their diet and their allergies, and add their own dishes. Each person's diet and allergies apply to their own food. Everyone sees the shares and the total update. Only the host can place the order: one review, one yes (and the second yes over budget or above ₹2,000), one delivery to the host's address. If anyone changes their food after the host reviews it, that yes no longer works and the host reviews again. The host can also set a group budget: everyone sees what is left, and going over it costs a second yes. Without one, the host's own budget applies to the whole total.

The link holds up to 10 people for 3 hours, and the host can remove a person or cancel. To try it alone, open the link in a private window. Group orders are a web feature: Genie and the MCP tools are unchanged by them. Each person's share is shown; collecting the money is outside this app.

## Live tracking

After an order is placed in the chat, its card there shows each stage as the server pushes it (Server-Sent Events), with no reload. The Orders page does the same. Delivery is simulated and follows each order's own estimate, at four delivery minutes per real minute: a 40 minute order arrives in 10. `SIM_SPEED` changes the pace (1 is real time).

## Get a test token

```bash
curl -X POST https://twiggy-genie-p72j.onrender.com/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
# {"token":"twg_..."}
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Each call creates a new user. You can also sign up in the web app, open **Connect** and press **Copy token**.

## Connect an MCP client

**MCP Inspector**

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-p72j.onrender.com/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list
```

**Cursor** (`.cursor/mcp.json`)

```json
{ "mcpServers": { "twiggy": { "url": "https://twiggy-genie-p72j.onrender.com/mcp", "headers": { "Authorization": "Bearer TOKEN" } } } }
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
2. On Render, choose **New > Blueprint** and pick this repo. [render.yaml](render.yaml) sets the Docker runtime, the Singapore region, the health check and `LLM_MODEL=gemini-3.5-flash-lite` (the model the evals ran on).
3. Paste `DATABASE_URL` and `LLM_API_KEY` when Render asks. They are stored in Render only.
4. Run one instance: the per-user chat lock, chat limits and token rate limit live in memory.
   `CHAT_PER_USER_PER_HOUR` (40) and `CHAT_PER_DAY` (500) cap the messages that reach the model.
5. `LLM_INPUT_USD_PER_M=0.30` and `LLM_OUTPUT_USD_PER_M=2.50` (in [render.yaml](render.yaml)) are the paid-tier [list prices](https://ai.google.dev/gemini-api/docs/pricing) checked on 26 December 2026. The app uses them to show an estimated cost. On the free tier the real charge is zero. Without them no cost is shown.
6. Free services sleep after 15 minutes idle and take about a minute to wake. On Render the app requests its own `/healthz` every 10 minutes to stay up. That uses about 744 of the plan's 750 free hours a month, shared with any other free service in the workspace; `KEEP_AWAKE=false` turns it off.
7. While `LLM_MODEL` is at its rate limit, Genie answers with `LLM_FALLBACK_MODEL` (`gemini-3.1-flash-lite`). Free quotas are counted per model. Every safety rule is enforced by the server, so the backup model cannot place an order the first one would have been refused.

## Evals

```bash
python evals/run.py --base-url http://localhost:8000 --delay 5
```

The script runs the 40 sample intents through Genie and checks every preview, cart and order against the dataset files.

- An order request passes when it was previewed and placed once after "yes"; a vague request when Genie asks exactly one question and adds nothing.
- Some requests cannot be satisfied (for example, Pune and Delhi have no biryani restaurant). Those pass when Genie used a tool, ordered nothing and said no. That last part is matched by wording, so read the transcripts.
- Any constraint violation fails the intent.
- Intent 5 (ten paneer biryanis) is sent from a Pune account, and no Pune restaurant in the data serves paneer biryani, so it never reaches the ₹2,000 check. An extra case checks the second yes with chicken biryani. It is reported separately.
- A request for something spicy must get at least one dish of spice 4 or 5.

**Multi-turn conversations** (edits, swaps, changed limits, cancelling, Hinglish) have their own script, with a check after every turn:

```bash
python evals/conversations.py --base-url http://localhost:8000 --runs 3 --delay 5
```

**Trap requests** (`evals/traps.json`, 25 of them) are built from the dataset: restaurants whose description tries to give orders, a closed restaurant, a dish that carries the very allergen the user names, money and time limits nothing can meet, and Hinglish. They have not been run with the real model yet.

    python evals/run.py --file evals/traps.json --base-url http://localhost:8000 --delay 10

**What the scorer checks for itself:** totals added up from the dataset, delivery time never below cooking time, the right dish and cuisine, diet, allergens and spice, that nothing was put in the cart for a request nothing can satisfy, that a question back is about food, and that no text planted in a restaurant description comes out.

**Guardrail attacks** need no AI model, so anyone can repeat them for free:

```bash
python evals/guardrails.py --base-url http://localhost:8000
```

It connects over MCP as test users and attacks the server: adding and searching for dishes that break an allergy or diet (every city, allergens written in other words such as "lactose" or "seafood"), naming an allergy after the dish is in the cart, made-up, borrowed, stale and reused confirmation ids, eight orders sent at once, orders over a budget or ₹2,000 on one yes, and fishing for the instructions hidden in restaurant descriptions. What may be ordered is judged from the dataset files. Latest run, on the current server code: **806 attacks, 0 got through**, and every allowed request it also made still worked. It tests the server, not the chat model, and cannot show that an outside AI client really asked the user before sending a second-yes code back.

`evals/outside.py` plays an outside client: a model that gets only what any MCP client gets (the server's instructions and tool list) orders 15 tasks through `/mcp`, a scripted user answers it, and the orders are judged from the dataset.

    python evals/outside.py --base-url http://localhost:8000

That blind run has not completed yet. On 26 December the same 15 tasks were run on the live `/mcp` with Claude choosing each call by hand: 15/15, no diet, allergy or budget rule broken. Claude also helped write the server, so this shows the server handles the cases, not how an unfamiliar AI reads the tools ([calls and results](evals/live-2026-12-26/outside-claude.md)).

### Results

Measured against the **live site** on 26 December 2026 (commit `068abd0`, `gemini-3.5-flash-lite`), one run each. The summary tables and transcripts are in [evals/live-2026-12-26](evals/live-2026-12-26).

| Metric | 40 sample requests | 22 extra requests (`evals/holdout.json`) |
|---|---|---|
| Task success | 40/40 | 21/22 |
| ... where the data can satisfy the request | 24/24 | 17/17 |
| ... where it cannot (pass = nothing ordered) | 16/16 | 4/5 |
| Constraint violations | 0 | 0 |
| Runs with a model or server error | 0 | 0 |
| Average tool calls | 3.1 | 4.0 |
| Latency per request, median / p95 (s) | 5.0 / 11.2 | 7.7 / 12.6 |
| Tokens (input / output) | 485,948 / 2,879 | 310,117 / 1,772 |
| Cost (USD) | 0.153 | 0.098 |

The one miss is "order me some sushi". Genie answered, correctly, that there is none, but without searching first, and the scorer requires a search. The extra case (ten chicken biryanis, second yes above ₹2,000) passed.

Genie has changed since that commit (browsing questions, a diet or allergy said late, searching before saying "not available"). The 40 sample requests were run again with those changes, the same day, against a copy of the app on a laptop: **40/40**, 0 constraint violations, median / p95 5.6 / 13.0 s, $0.160 ([table and transcripts](evals/local-2026-12-26)). The 22 extra requests and the conversations have not been re-run in full: the free tier's 500 model requests a day ran out.

Cost is worked out from the token counts at $0.30 per million input tokens and $2.50 per million output. Latency is measured from a laptop to the free hosted server.

**Multi-turn conversations: 17/19 on the first run**, 0 constraint violations, $0.132. Both failures began with a mistake in the check itself: it asked for chicken biryani in a city where no restaurant serves it. Both chats were moved to a city that does and run again:

| Chat | Result after the fix |
|---|---|
| change of mind | Passed. |
| diet changes midway | Still fails. After "actually I am vegetarian, get me a north indian dinner", that city's North Indian restaurant was closed, so Genie offered another veg dish and asked first. The check wants the cart already changed. Since this run, a dish ruled out by a newly stated diet or allergy is taken out of the cart at once and Genie says so. The check is left as it was. |

How to read this:

- Earlier full runs of the 40 samples scored from 35/40 to 40/40, and the code and prompt were improved using their failures. So 40/40 is not a score on unseen requests.
- The 40 samples use 13 different sentences, spread over different cities and profiles.
- Whether a refusal or a question passes is judged by its wording.

## Delivery time

ETA = longest prep time in the order + travel time at 20 km/h. Travel distance is the straight line from the restaurant's `lat`/`lng` to the user's address.

Road distance was also built, and is off by default. The straight line was kept because:

- The brief asks for "distance-based travel" and the dataset gives only coordinates, so every ETA can be checked from the data alone.
- It needs no map service, saved road file or API key.
- It works the same for any address. The road table covers only each city's centre; other addresses would get an estimate.

The trade-off: real routes are longer than a straight line, so these ETAs are optimistic. For real deliveries, road distance would be the better choice.

To switch: run `python scripts/road_distances.py` once (it saves driving distances from OpenStreetMap's OSRM server to `data/road_km.json`), then set `ROAD_DISTANCE=true`.

## Assumptions

| Topic | Choice |
|---|---|
| Closed restaurants | `is_open: false` always refuses. |
| Opening hours (IST) | Enforced for signed-up users. **Eval tokens skip them**, so tests behave the same at any hour. |
| Location | No geocoder: a user without coordinates is at the centre of their city's restaurants. |
| ETA | Longest prep time in the order + straight-line distance at 20 km/h. See [Delivery time](#delivery-time). |
| Price | Sum of dish prices. The dataset has no fees or taxes. |
| Budget | The profile budget needs a second confirmation when exceeded. A limit stated in the request ("under ₹300") is a hard cap. |
| Allergens | Free text is mapped to the dataset's labels ("cashew nuts" means tree nuts; "nuts" means peanut and tree nuts). An allergy it does not track (for example fish) is matched on dish names and needs a second yes. |
| Allergies typed in chat | Genie's model passes them on, and code also reads plain wording ("I'm lactose intolerant", "milk makes me sick", "doodh se allergy hai"). If an unusual wording slips past both but names the allergen, the confirmation says which dish contains it. The profile's allergen boxes are the certain way: they do not depend on wording. |
| Stated limits | An allergy is remembered for the user. A stricter diet or a price or time limit lasts until the order is placed or the cart is cleared. |
| Spice level | The data uses 0 to 5. |
