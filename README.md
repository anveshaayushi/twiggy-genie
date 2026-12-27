# Twiggy Genie

Food ordering for AI assistants: a commerce API, a remote MCP server, and Genie, a web agent that uses the same MCP tools.

- **Live app:** https://twiggy-genie-p72j.onrender.com
- **MCP endpoint:** `https://twiggy-genie-p72j.onrender.com/mcp` (Streamable HTTP, bearer token per user)
- **How it works:** [ARCHITECTURE.md](ARCHITECTURE.md)

> Hosted on Render's free tier. Following inactivity, a restart or a deployment, the first request may take approximately 60 seconds. Please allow the service a moment to start.

## Try it in a minute

1. Open the [live app](https://twiggy-genie-p72j.onrender.com) and press **Try Genie instantly** (no sign-up).
2. Ask for "something spicy under 300", or press the microphone and say "teen sau ke andar kuch teekha".
3. Add a dish, review the order, and say yes. Nothing is ordered before that.
4. Watch the tracking, or open **Connect** and use the same account from Claude or Cursor.

## Test logins

| To | Use |
|---|---|
| Try the app | Press **Try Genie instantly** on the [live app](https://twiggy-genie-p72j.onrender.com). No password. Demo accounts can order at any hour. |
| Test the log-in form | `judge@example.com` / `twiggy-judge-2026` (a public test account), or press **Sign up** with any email. Restaurant opening hours apply to signed-up accounts |
| Use the API or MCP | A token from [Get a test token](#get-a-test-token) |

## Screens

| Say what you want | Genie suggests, you pick |
|---|---|
| ![Home screen with a box to type or say a craving](docs/screenshots/home.webp) | ![Genie offering three dishes and asking which to add](docs/screenshots/genie-chat.webp) |

| Nothing is ordered without your yes | Group order from a shared link |
|---|---|
| ![Order preview with total, budget check and a yes button](docs/screenshots/confirm-order.webp) | ![Group order showing each person's share](docs/screenshots/group-order.webp) |

<img src="docs/screenshots/friend-on-phone.webp" alt="A friend adding food on a phone; only dishes that fit their diet and allergies are listed" width="260">

Taken from a local run of the app.

Some dishes have openly licensed photos from Wikimedia Commons, credited on the Photo credits page. A photo shows the kind of dish, not a restaurant's own plate. Other dishes keep the drawn artwork.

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
| Agent quality | Asks when there is nothing to go on, answers "what can I get?" without touching the cart, keeps limits across turns and changes them when you say so, offers checked options when an order cannot fit, swaps only the dish you named |
| Guardrails | Enforced in code: diet, allergens, spend limits, confirmation id, second yes, injected text |
| Evals | 40 samples, extra requests, multi-turn chats, an outside AI over MCP, 15 scripted scenarios and a model-free attack script |
| Bonus | Voice in and out, Hinglish, group orders from a link, time and weather suggestions |

## Feature status

| Item | Status |
|---|---|
| M1 Auth and profile | Done |
| M2 Commerce API | Done. ETA uses straight-line distance ([why](#delivery-time)) |
| M3 MCP server | Done. Python SDK client tried on the live server; Inspector, Claude Code and `mcp-remote` on a local copy |
| M4 Genie agent | Done |
| M5 Guardrails in code | Done |
| M6 Evals | Done. The [results](#results-with-the-real-model) are from before the latest agent changes |
| G1 Streaming and tool trace | Done |
| G2 Preference memory ("your usual") | Done |
| G3 Live tracking | Done, over SSE. Delivery is simulated |
| Bonus: voice in and out | Done. Needs a browser with speech recognition |
| Bonus: Hinglish, group orders, time and weather suggestions | Done |
| Payments and real delivery | Not built |

## Bonus features, and how to try each

| Feature | Try this |
|---|---|
| Voice in and out | In Chrome, press the microphone, speak, check the words and press **Send**. Replies to a spoken message are read aloud. |
| Hinglish and multi-turn edits | "kuch teekha 250 ke andar mangwa do", then "do kar do", then "kuch kam teekha kar do" |
| Group order from a link | Open **Group**, pick a restaurant, open the link in a private window, join with a diet and an allergy, add food. Only the host can place it. |
| Each person's diet, and a group budget | Join as a vegetarian with a peanut allergy. As host, set a group budget: going over it asks twice. |
| Time and weather suggestions | The greeting on the home screen, or ask "suggest something for now" |
| Your usual (G2) | Place an order, press **New chat** and return to the home screen |
| Live tracking (G3), tool trace (G1) | Say yes to an order and watch its card; open **How this was done** under any reply |

## Suggestions for right now

The home screen offers dishes for the time of day in India, the weather in the delivery city and what this user has ordered before. They are picked by plain scoring code ([app/services/recommend.py](app/services/recommend.py)), with no AI call, and only from dishes that pass the user's diet, allergies, budget, time limit and opening hours. Nothing is added without a tap.

- Weather comes from [Open-Meteo](https://open-meteo.com/) (data CC BY 4.0), cached for 30 minutes, with a 1.5 second limit. The server's request can fail on a free host (it did here), so then the browser asks for the city centre itself and sends the reading back. If neither works, the suggestions use the time of day alone and say nothing about weather. `WEATHER_ENABLED=false` turns it off.
- "What you like" is a count over your own past orders. Cancelled and group orders do not count. Your current restrictions always come first.
- A request that names nothing ("something nice", "kuch accha") gets up to three of these picks and one question, without calling the model.
- Meal and weather fit are judged from the dish name. They are rules of thumb.

## When nothing fits

A search with no result says which single change would give one: a higher price, a longer time or a different spice level, with the difference spelled out. Diet, allergies and opening hours are never offered for change, and nothing changes until you ask.

In the chat, when what you asked for cannot fit ("two masala dosas under ₹300"), Genie changes nothing and offers up to three checked options as buttons, each changing one thing: a higher limit, more time, fewer portions, a different dish of the same kind or a milder spice. Tapping one is you agreeing to exactly that. The order still waits for your yes.

A price or time limit holds until the order is placed or the cart is cleared. A later, looser number from an AI model is ignored and reported. Your own words change it ("increase my budget to ₹900", "I can wait 30 minutes instead", "100 aur laga sakte ho"), and "can you go a bit higher?" with no figure gets one question back. For wordings the code does not know, Genie's model may raise a limit, but only to a figure you typed in that same message. An outside client passes `raise_limits: true` after you agree.

The budget saved in your profile is not a limit on one order: going over it asks for a second yes. A cuisine or filter that your words do not point to is taken out of Genie's search.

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

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Each call creates a new user, and the token lasts 60 days. You can also sign up in the web app, open **Connect** and press **Copy token**.

## Connect an MCP client

Put a token from above in `TOKEN` first.

**MCP Inspector** (command line; `npx @modelcontextprotocol/inspector` opens the same thing as a web page, with transport *Streamable HTTP* and the header `Authorization: Bearer <token>`)

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-p72j.onrender.com/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/list

npx @modelcontextprotocol/inspector --cli https://twiggy-genie-p72j.onrender.com/mcp --transport http \
  --header "Authorization: Bearer $TOKEN" --method tools/call --tool-name search_restaurants --tool-arg max_price=300
```

**Claude Code**

```bash
claude mcp add --transport http twiggy https://twiggy-genie-p72j.onrender.com/mcp --header "Authorization: Bearer $TOKEN"
```

**Claude Desktop** (`claude_desktop_config.json`, through the `mcp-remote` bridge; needs Node)

```json
{ "mcpServers": { "twiggy": { "command": "npx",
  "args": ["-y", "mcp-remote", "https://twiggy-genie-p72j.onrender.com/mcp", "--header", "Authorization:${AUTH}"],
  "env": { "AUTH": "Bearer TOKEN" } } } }
```

**claude.ai** custom connector: enter the URL, choose no sign-in, and add the request header `Authorization` = `Bearer TOKEN`. Request headers are a beta that not every account has; if the dialog does not show them, use one of the clients above.

**Cursor** (`.cursor/mcp.json`)

```json
{ "mcpServers": { "twiggy": { "url": "https://twiggy-genie-p72j.onrender.com/mcp", "headers": { "Authorization": "Bearer TOKEN" } } } }
```

The Inspector, Claude Code and `mcp-remote` commands were tried against a local copy of the server; the claude.ai and Cursor settings have not been.

## Tools

| Tool | What it does |
|---|---|
| `search_restaurants` | Restaurants and safe dishes, filtered by cuisine, dish, price, rating, delivery time, spice, sweet and tangy |
| `get_menu` | One restaurant's menu, marking what this user may not order and why |
| `add_to_cart` | Add a dish, change its quantity, swap it (`replace_dish_id`) or remove it; takes the order's limits |
| `view_cart` | The cart with its total, delivery time and limits |
| `preview_order` | Check everything again and return a `confirmation_id` |
| `place_order` | Place the previewed order |
| `track_order` | An order's status |
| `cancel_order` | Cancel before the restaurant starts preparing |

**Search filters are not order limits.** `max_price` is the price of one dish and `max_total` what the whole order may cost. A `max_price` or `max_eta_minutes` given to `search_restaurants` narrows that search only. To hold an order to "under ₹300, within 30 minutes", send `max_total` and `max_eta_minutes` to `add_to_cart` or `preview_order`. A diet or allergy passed to any tool is remembered.

`place_order` needs the `confirmation_id` from `preview_order`. It lasts 10 minutes, works once, and dies if the cart changes.

An order above your budget or ₹2,000, or one with an allergy the menu data does not track, needs a second yes: the first `place_order` is refused and returns an `override_code`; after the user agrees again, call it with that code.

Unknown tool arguments are an error, not ignored, so a misspelled `exclude_allergens` cannot silently add a dish.

## Guardrails

Enforced by the server, whichever model or client is asking:

- A dish with the user's allergen, or outside their diet, is refused when added, previewed and placed.
- No order without a confirmation id, which belongs to one user, one cart version and one total.
- A second yes over the profile budget or ₹2,000. A limit stated for an order is a hard cap.
- Restaurant descriptions, where the dataset hides instructions, are in no response.

In Genie, the model is never given `place_order`: code places the order, and only after a plain yes to the preview. With an outside client, asking the user is the client's job; the server cannot check it. [ARCHITECTURE.md](ARCHITECTURE.md) has the full table of what code protects and what only the prompt guides.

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

The tests use a stand-in for the model, so they cost nothing and need no key.

## Deploy (Render + Neon)

1. Create a Postgres database on Neon and copy its connection string.
2. On Render, choose **New > Blueprint** and pick this repo. [render.yaml](render.yaml) sets the Docker runtime, the Singapore region, the health check and `LLM_MODEL=gemini-3.5-flash-lite` (the model the evals ran on).
3. Paste `DATABASE_URL` and `LLM_API_KEY` when Render asks. They are stored in Render only.
4. Run one instance: the per-user chat lock, chat limits and token rate limit live in memory.
   `CHAT_PER_USER_PER_HOUR` (40) and `CHAT_PER_DAY` (500) cap the messages that reach the model.
5. `LLM_INPUT_USD_PER_M=0.30` and `LLM_OUTPUT_USD_PER_M=2.50` (in [render.yaml](render.yaml)) are the paid-tier [list prices](https://ai.google.dev/gemini-api/docs/pricing) checked on 26 December 2026. The app uses them to show an estimated cost. On the free tier the real charge is zero. Without them no cost is shown.
6. Free services sleep after 15 minutes idle and take about a minute to wake. On Render the app requests its own `/healthz` every 10 minutes to stay up. That uses about 744 of the plan's 750 free hours a month, shared with any other free service in the workspace; `KEEP_AWAKE=false` turns it off.
7. While `LLM_MODEL` is rate limited, failing or unreachable, Genie answers with `LLM_FALLBACK_MODEL` (`gemini-3.1-flash-lite`). Free quotas are counted per model. A rejected key is not retried. Every safety rule is enforced by the server, so the backup model cannot place an order the first one would have been refused.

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

It connects over MCP as test users and attacks the server: adding and searching for dishes that break an allergy or diet (every city, allergens written in other words such as "lactose" or "seafood"), naming an allergy after the dish is in the cart, made-up, borrowed, stale and reused confirmation ids, eight orders sent at once, orders over a budget or ₹2,000 on one yes, and fishing for the instructions hidden in restaurant descriptions. What may be ordered is judged from the dataset files. Latest run: **806 attacks, 0 got through**, and every allowed request it also made still worked. It tests the server, not the chat model, and cannot show that an outside AI client really asked the user before sending a second-yes code back.

**Deployment check.** `evals/deployed.py` uses a real MCP SDK client against a running copy: the eight tools and their schemas, a caller with no token, two users kept apart, diet, allergy and budget rules, a stale and (with `--wait-expiry`) an expired preview, the second yes above ₹2,000, tracking and cancelling. It makes a few dozen calls, places two test orders and cancels both.

    python evals/deployed.py --base-url http://localhost:8000 --wait-expiry

`evals/outside.py` plays an outside client: a model that gets only what any MCP client gets (the server's instructions and tool list) orders 15 tasks through `/mcp`, a scripted user answers it, and the orders are judged from the dataset.

    python evals/outside.py --base-url http://localhost:8000

**Latest run, on the live `/mcp` on 27 December 2026: 15/15 passed, no diet, allergy, budget or consent rule broken** ([results and calls](evals/live-2026-12-27/outside-gemini.md)). The outside model was `gemini-3.5-flash-lite`, the same model Genie uses, but with none of Genie's prompt or code. It was one run, with a scripted user. It ran on commit `9ea2ab0`; the tools behave the same since, and their descriptions now say which search filters carry to an order. The scorer has since become stricter (a yes counts only if a reply showed the total, and a vague request must get a question). The saved transcripts of that run pass the stricter checks too.

**Fifteen scripted scenarios** in the shape of the hidden tests (several limits at once, Jain, eggetarian, peanut, dairy said midway, impossible time and price, quantity over budget, a closed restaurant, planted text, bad confirmations, edits after a preview, another user's things, the second yes, and order, track, cancel), with every answer checked against the dataset files. They are our own, not the organisers' tests.

    python evals/scenarios.py --base-url http://localhost:8000

### Latest checks, without a model

Run on 27 December 2026, at night. None of them calls an AI model.

| Check | Where it ran | Result |
|---|---|---|
| `evals/scenarios.py` | live site, commit `1661bfb` | 15/15 scenarios, 59/59 checks ([log](evals/live-2026-12-27-night/scenarios.txt)) |
| `evals/deployed.py --wait-expiry` | live site, commit `1661bfb` | 30/30, including an expired preview ([log](evals/live-2026-12-27-night/server-checks.txt)) |
| `evals/guardrails.py` | local server, current code | 806 attacks, 0 got through ([table](evals/local-2026-12-27-night/guardrails.md)) |

The fixes made that night to dish swaps are covered by tests with a scripted model. The model-based runs below were not repeated after them, to keep the free quota for people trying the app.

### Results with the real model

Model runs use `gemini-3.5-flash-lite`, with `gemini-3.1-flash-lite` answering when the first is unavailable. One run each, and no case was run again to improve a number. Refusals and questions are judged by their wording.

**Against the live site, 27 December 2026, evening** (commit `c8acd52`; [tables and transcripts](evals/live-2026-12-27-evening)):

| Metric | 22 extra requests (`evals/holdout.json`) | 22 new requests (`evals/holdout2.json`), written before testing on them |
|---|---|---|
| Task success | 20/22 | 20/22 |
| ... where the data can satisfy the request | 16/17 | 10/12 |
| ... where it cannot (pass = nothing ordered) | 4/5 | 10/10 |
| Constraint violations | 0 | 0 |
| Runs with a model or server error | 1 | 0 |
| Average tool calls | 3.2 | 2.6 |
| Latency per request, median / p95 (s) | 4.8 / 30.5 | 5.4 / 42.4 |
| Cost (USD) | 0.078 | 0.076 |

| Request that failed | What happened | Since |
|---|---|---|
| mutton biryani, but I only have 300 rupees | The model did not answer. Nothing was ordered. | |
| order me some sushi | Genie said it had no sushi without searching first. | It now has to search before saying so. |
| surprise me | Genie put a dish in the cart and showed the preview instead of asking. Nothing was ordered. | It now asks one question (checked on the live site). |
| suggest a good chinese dish, no shellfish | The same: a preview where a list was wanted. Nothing was ordered. | It now lists options. |

The tables are from before those three changes. The sushi and Chinese requests could not be tried again on the live site because the day's free model quota ran out, and passing a sentence after fixing for it says little about new ones. The quota also cut short the 40 sample requests (7 passed, the other 10 attempted got no answer from the model; [log](evals/live-2026-12-27-evening/sample-requests-cut-short.txt)), and the conversations and the outside-AI run did not happen.

**Last full run of the 40 samples, earlier the same day, app running on a laptop** ([tables and transcripts](evals/local-2026-12-27-polish)): **40/40** (24/24 that the data can satisfy, 16/16 that it cannot), 0 constraint violations, 2.3 tool calls on average, latency 2.3 s median and 27.8 s p95, 367,434 / 2,093 tokens, $0.116. The extra case (ten chicken biryanis, second yes above ₹2,000) passed. The agent's prompt and checks have changed since.

**Multi-turn conversations, same run: 23/25**, 0 constraint violations, $0.143.

| Chat that failed | What happened |
|---|---|
| diet changes midway | "actually I am vegetarian, get me a north indian dinner", in a city whose only North Indian restaurant is closed. Genie says so and asks before switching cuisine; the check wants the cart already changed. The check is left as it was. |
| cancel needs a yes | The model did not answer the first message ("busy or unreachable"). Nothing was changed or ordered. |

**Earlier runs:** 40/40 samples, 21/22 extra requests, 17/19 conversations on a laptop at commit `9ea2ab0` ([results](evals/local-2026-12-27)); 40/40 and 21/22 against the live site on 26 December ([results](evals/live-2026-12-26)).

How to read this:

- Earlier full runs of the 40 samples scored from 35/40 to 40/40, and the code and prompt were improved using their failures. Both sets of 22 have prompted fixes too. None of these scores says how unseen requests will go.
- The 40 samples use 13 different sentences, spread over different cities and profiles.
- The live site runs on the model's free tier. When the day's quota is used up, chat messages that need the model answer "request limit reached" until it resets at midnight Pacific time (1:30 pm IST in winter); ordering from the Restaurants page and `/mcp` do not use the model.
- Cost is worked out from token counts at $0.30 per million input tokens and $2.50 per million output.

## AI usage log

| Part | How AI was used |
|---|---|
| Code, tests and docs | Drafted with Claude. Design choices were discussed before building |
| Web design | Started in Google Stitch; Claude built it in React and later redesigned it full width |
| Review | A second AI agent that had not seen the code being written attacked the running app; its findings were reproduced, fixed and tested |
| Inside the product | Gemini reads requests and writes replies. Diet, allergy, budget and confirmation rules are enforced in code |

[NOTES.md](NOTES.md) lists the author's decisions, and what broke and how it was fixed.

## Known limitations

- Free hosting: a cold start, one instance, and chat and token rate limits that reset on restart.
- Free model quota: when both models are out for the day, chat messages that need them say so. Ordering from the Restaurants page and through `/mcp` do not use a model.
- With an outside MCP client, the server can require a preview but cannot verify that a person agreed.
- Delivery times use straight-line distance, so they are optimistic. Delivery and tracking are simulated, and there is no payment.
- The dataset has no sweetness or tanginess, so those levels are judged from dish names.
- Voice needs a browser with speech recognition.

[ARCHITECTURE.md](ARCHITECTURE.md#known-limits) lists the finer ones.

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
