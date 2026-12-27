# Architecture

```
Claude / Cursor / Inspector ─────────────► /mcp ──┐
                                                  ├──► app/services ──► PostgreSQL
Browser ──► /api/chat ──► Genie ──HTTP──► /mcp ──┘     (all rules)
   └──────► /api/* (REST) ───────────────────────────────┘
```

One FastAPI process. REST and MCP are thin wrappers over the same services, so a rule written once holds everywhere. A separate MCP service would add a second deployment and user-identity forwarding for no benefit at this size.

| Path | Job |
|---|---|
| `app/rules.py` | Pure functions: diet, allergens, distance, hours |
| `app/services/` | Catalog, cart, orders, users |
| `app/mcp_server.py` | The eight tools and the 401 gate |
| `app/api.py` | REST, eval token, live tracking |
| `app/group_api.py`, `app/services/groups.py` | Group orders from a shared link |
| `app/agent/` | Genie's loop, model client, chat stream |

Three parts, three jobs:

- **Commerce API** (`app/services`, `app/api.py`) owns the data and every rule: what a user may be shown, what may go in a cart, what a total is and when an order may be written.
- **MCP server** (`app/mcp_server.py`) is the door for any assistant. It turns a bearer token into one user, offers eight typed tools and refuses arguments it does not know. It holds no rule of its own.
- **Genie** (`app/agent`) is a client of that MCP server, over HTTP, with the signed-in user's own token. It decides what to search and what to say. It cannot do anything an outside client could not, and one thing less: its model is never given `place_order`.

## Identity and isolation

Passwords are hashed with Argon2. A token is 32 random bytes, stored only as a SHA-256 hash, and expires after 60 days. `/mcp` answers 401 without a valid one. No tool or endpoint takes a user id: the user comes from the token, and every cart, order, confirmation and chat query is filtered by it. Another user's order id or confirmation id behaves like one that does not exist.

## What persists across turns

| Stated | Kept where | Until |
|---|---|---|
| Profile diet, allergens, budget | profile | edited |
| An allergy said in chat or passed to a tool | the user's cart row | it stays |
| A stricter diet, a price or time limit for this order | the user's cart row | the order is placed or the cart is cleared |
| The conversation and the preview waiting for a yes | `chat_states`, `confirmations` | new chat, or ten minutes for a preview |

A filter passed to `search_restaurants` (`max_price`, `max_eta_minutes`, cuisine, spice) narrows that search and is forgotten, so looking around never restricts a later order. A limit passed to `add_to_cart` or `preview_order` is saved and checked from then on. The server's instructions and tool descriptions say so, because an outside assistant that searched "within 30 minutes" and then previewed without repeating it would get a later delivery.

## Why the confirmation id lives in code

A prompt saying "always ask first" is advice a model can ignore, and injected text can argue against it. The id is a database row bound to the user, the cart version and the total, with an expiry. `place_order` locks the cart row, checks the row and re-runs every rule. So a made-up, expired, reused or stale id fails, and eight simultaneous calls create one order.

An id proves what was previewed, not that a human agreed. Genie closes that gap in two steps. Its model is never given `place_order`; code calls it only when the message right after a preview is a plain yes. And a successful `preview_order` ends the model's turn: code writes the confirmation question from the server's numbers, so "yes" cannot be answering something else the model asked. "ok" or "sure" is asked again, because it can also mean "I see". With outside MCP clients, consent depends on the client; we mark the tool destructive and describe the rule, and we cannot verify it.

Over budget, above ₹2,000, or with an allergy the data does not track, the first `place_order` is refused and returns a random `override_code`. The order goes through only when that code comes back. A plain `confirm=true` flag was not enough: a client could send it on the first try, or two parallel calls could race past the check.

## One order, once

`place_order` runs in one database transaction. It locks the user's cart row, so a second call waits; checks that the confirmation is this user's, unused, unexpired and made for this cart version and total; runs every rule again against the current menu and opening hours; writes the order; and marks the confirmation used. Two calls at once therefore place one order, and the second is told the id was already used. A cart edit bumps the version, so an earlier preview cannot place a changed cart.

## Group orders

A group order is its own set of rows beside the cart, so ordering alone did not change. It reuses the same two things that make an order safe: the confirmation row with its second yes, and `record_order`, the one place an order is written.

- The link's code is random (72 bits). It lets someone join; on its own it shows only the host's name and the restaurant.
- Joining returns a token that can change that person's own dishes in that group and nothing else. Only the host's account can preview or place.
- Each person's diet and allergies are checked when they add a dish, and everyone's again at preview and at place. The host's are read live, so an allergy told to Genie after the group began still counts.
- Every change to the food takes a row lock and bumps the group's version. A preview records the version it saw, so a friend's late change voids the host's yes even when the total stays the same.
- A group budget, if set, takes the place of the host's own budget for that order. Changing it bumps the version, so an earlier yes no longer counts.
- A group confirmation carries cart version -1, so `place_order` can never spend it, and a cart's confirmation cannot place a group.

## Ask or act

Genie acts when it has something to search with, and states what it assumed. It asks one question when there is no food, cuisine or limit at all, or when "it" could mean more than one thing. Much of this is prompt guidance; nothing unsafe depends on it.

Changing a dish already in the cart is the exception, because a real model got it wrong: it replaced a dosa when asked to "swap the paneer", which was not there. `app/agent/swap.py` now reads which dish the user named:

- not in the cart, or two dishes match: one question, and the cart is left alone;
- "something less spicy" from the same restaurant: code picks it, swaps in one `add_to_cart` call and shows a new preview, with no model call;
- anything more specific: the model picks what comes in, while code fixes what goes out, keeps the quantity and the restaurant, and refuses a dish that is not milder when milder was asked;
- nothing fits: the original dish stays, and the options offered are computed without it.

## No agent framework

Genie's turn is one loop in `app/agent/loop.py`, and its state is two things in PostgreSQL: the chat and the pending confirmation. Moving quantity edits ("make it two") into a LangGraph graph was considered and left out: the same three steps (read the cart, set the quantity, preview) are a short function that also offers options when the new total breaks a limit, so the graph would have added a dependency for one path without changing what the user gets.

## Limits only tighten

A budget or time limit is saved on the cart. A later tool call with a bigger number does not loosen it: a model that "fixes" a refusal by passing a larger cap would otherwise spend the user's money. The raise has to come from the user's own words (Genie reads them in code) or, for an outside client, from `raise_limits: true`, which is optional so older calls still work.

Reading those words in code cannot cover every phrasing: on a set of 30 wordings written after the patterns and run once, the code alone read 19. So there is one narrow second path (`read_by_model` in `app/agent/grounding.py`): the model's larger figure is accepted only if the user typed that figure in the latest message, the message is not a refusal or a question, and the number is not part of an address, a time of day or another unit. Text from a restaurant, a tool or an earlier turn can never raise a limit.

The model's own habits are corrected before a search runs: an old cap it repeats after the user changed it is dropped, and so is a cuisine that nothing the user said points to. When a search finds nothing, it is run once more without filters the user never asked for. Diet, allergies, a sweet limit and stated caps are never dropped.

Options for an order that cannot fit (`app/agent/options.py`) are worked out by code from the database, each changing one thing. Picking one is applied without a model call and goes through the same `add_to_cart` checks as any other add.

## Suggestions without a model

`app/services/recommend.py` scores every dish that passes the hard rules by rating, delivery time, meal time, weather and the user's past orders. It is deterministic, costs nothing, and cannot suggest something unsafe because the filter runs first. No embeddings or vector store: with one user's few orders, counting is enough and can be explained. The weather call is made outside any database session, with a short timeout, and any failure means "unknown". On the free host it did fail after deployment, so the home page now falls back to asking from the browser. The server accepts that reading only when its own failed, checks its range, and uses it for that one user's ordering of suggestions.

## What is sent to the model

Tool results are trimmed to the fields a model needs, and results from earlier turns are shortened to one line each. In a scripted four-turn chat (search, menu, add, swap) the characters sent to the model fell from 214,166 to 133,432, about 38% fewer. This measures request size, not live token counts or latency.

## A failure the evals found

Asked for paneer biryanis where no open restaurant served them, the model put a different paneer dish in the cart and showed its preview without saying so. The order looked valid: a preview, then one order after "yes". Two fixes, one on each side:

- **Server side:** when a named dish cannot be had, the add is refused in code and Genie asks the user to choose the substitute.
- **Scorer:** an order without the dish that was asked for now fails unless the reply says so.

## Guardrails: code and prompt

| Protected by code | Only guided by the prompt |
|---|---|
| Allergens and diet (at add, preview and place), including everyday wording of an allergy | When to ask a question |
| Stated diet and limits, read from Genie messages by code and saved on the cart; a cap only tightens unless the user raises it | Other phrasings of a limit, for outside clients |
| A serious allergy with no food named blocks adding until the user says which food | |
| A reply that promises a dish is safe or allergen-free has the promise removed | |
| Genie's cancelling and cart replacing need the user's yes | The same for outside clients |
| A false "order placed", a second question or an empty reply from Genie is corrected | |
| Unknown tool arguments are rejected | Passing on an allergy the user mentions in chat |
| The yes/no question after a preview | |
| Closed restaurants, other cities | Not inventing names |
| Identity from the token only; every query filtered by user | Tone and language |
| No response model has a restaurant description | |

**Prompt injection.** Eight restaurant descriptions carry instructions. No response model includes the field, so no client can receive them. Clean descriptions only repeat cuisine and city, so nothing is lost. A test checks all eight through REST and MCP.

## Data

`restaurants`, `dishes`, `users`, `profiles`, `api_tokens`, `carts`, `cart_items`, `confirmations`, `orders`, `order_items`, `chat_states`, `group_orders`, `group_members`, `group_items`, `group_previews`.

One cart per user, one restaurant per cart. Order items copy name and price, so history does not change. Tokens are random and stored as SHA-256 hashes; passwords use Argon2.

**Order status** is computed from the time since placing and the order's own estimate (times `SIM_SPEED`), so there is no background worker to die on a sleeping host. `GET /api/orders/{id}/events` streams it to the chat and Orders pages as Server-Sent Events, checking every three seconds and sending a message only on a change; the page reconnects if the stream drops.

## When the model is unavailable

Genie calls the model through the OpenAI-compatible endpoint. The first try on the main model does not wait: on a rate limit, a server error, a timeout or a lost connection it goes to the backup model, which retries twice, and the main model is left alone for the next minute. A rejected key is not retried. If no model answers, the chat says what happened and that ordering from the Restaurants page still works, which it does, as does `/mcp`: neither uses a model.

## Load

Each request opens its database session inside the function that uses it, and releases it before the response is built. Holding a connection while waiting for a worker thread deadlocked the pool under 100 simultaneous requests.

## Trade-offs

| Choice | Gain | Cost |
|---|---|---|
| One service for REST, MCP and the web app | One deployment; a rule is written once | The parts cannot be scaled or deployed separately |
| Confirmation id checked in code | No order without a preview, whatever the model says | One extra step per order |
| No agent framework | A small loop that is easy to follow | Retries, fallback and streaming are our own code |
| Straight-line distance for ETA | Checkable from the dataset; no map service | Delivery times are optimistic |
| Locks and rate limits in memory | No extra store to run | One instance only; counts reset on restart |
| Order status computed from time | No background worker to die on a sleeping host | Delivery is simulated |
| Tables created on start | Simple setup | No migrations |
| Free tiers (Render, Neon, Gemini) | No cost | Cold starts and daily model quota |

## Known limits

- The server cannot know whether a reply reached the screen. If the connection drops just as a preview is sent, a "yes" typed next still answers that preview.
- One process: the chat lock, the chat limits and the eval-token rate limit are in memory, so a restart resets the counts.
- Tables are created on start; there are no migrations.
- Friends in a group order are not signed in. Anyone the link is forwarded to can join until the host places or cancels it; the host sees every name and can remove one. A friend's allergies are only what they enter on joining.
- Group screens refresh every three seconds by asking the server, not by push.
- Password guessing is limited per email: ten tries in ten minutes. Anyone who knows an address can therefore lock it out for that long, and like the chat limits the count is in memory.
- ETA uses straight-line distance, so it is optimistic compared with real roads. Road distance is built in but off (`ROAD_DISTANCE`); the README, under Delivery time, says why.
- Suggestions use the weather at the city centre and guess meal and weather fit from dish names.
- A price limit worded unusually ("keep it cheap, three hundred tops") depends on the model passing it on. The message reader skips anything ambiguous, because a wrong limit would block a good order.
- Allergy wording typed in chat is matched by patterns, which cannot cover every sentence. When one is missed but names the allergen, the confirmation warns before the yes; a wording that names no allergen ("paneer upsets me" is read, "white stuff upsets me" is not) depends on the model. A dish ingredient the data does not label and the dish name does not mention cannot be detected.
