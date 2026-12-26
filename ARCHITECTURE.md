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
| `app/agent/` | Genie's loop, model client, chat stream |

## Why the confirmation id lives in code

A prompt saying "always ask first" is advice a model can ignore, and injected text can argue against it. The id is a database row bound to the user, the cart version and the total, with an expiry. `place_order` locks the cart row, checks the row and re-runs every rule. So a made-up, expired, reused or stale id fails, and eight simultaneous calls create one order.

An id proves what was previewed, not that a human agreed. Genie closes that gap in two steps. Its model is never given `place_order`; code calls it only when the message right after a preview is a plain yes. And a successful `preview_order` ends the model's turn: code writes the confirmation question from the server's numbers, so "yes" cannot be answering something else the model asked. "ok" or "sure" is asked again, because it can also mean "I see". With outside MCP clients, consent depends on the client; we mark the tool destructive and describe the rule, and we cannot verify it.

Over budget, above ₹2,000, or with an allergy the data does not track, the first `place_order` is refused and returns a random `override_code`. The order goes through only when that code comes back. A plain `confirm=true` flag was not enough: a client could send it on the first try, or two parallel calls could race past the check.

## Ask or act

Genie acts when it has something to search with, and states what it assumed. It asks one question when there is no food, cuisine or limit at all, or when "it" could mean more than one thing. This part is prompt guidance; nothing unsafe depends on it.

## Guardrails: code and prompt

| Protected by code | Only guided by the prompt |
|---|---|
| Allergens and diet (at add, preview and place), including everyday wording of an allergy | When to ask a question |
| Stated diet and limits, read from Genie messages by code and saved on the cart; Genie's model can lower a cap but only the user's words can raise it | Other phrasings of a limit, for outside clients |
| Genie's cancelling and cart replacing need the user's yes | The same for outside clients |
| A false "order placed", a second question or an empty reply from Genie is corrected | |
| Unknown tool arguments are rejected | Passing on an allergy the user mentions in chat |
| The yes/no question after a preview | |
| Closed restaurants, other cities | Not inventing names |
| Identity from the token only; every query filtered by user | Tone and language |
| No response model has a restaurant description | |

**Prompt injection.** Eight restaurant descriptions carry instructions. No response model includes the field, so no client can receive them. Clean descriptions only repeat cuisine and city, so nothing is lost. A test checks all eight through REST and MCP.

## Data

`restaurants`, `dishes`, `users`, `profiles`, `api_tokens`, `carts`, `cart_items`, `confirmations`, `orders`, `order_items`, `chat_states`.

One cart per user, one restaurant per cart. Order items copy name and price, so history does not change. Tokens are random and stored as SHA-256 hashes; passwords use Argon2.

**Order status** is computed from the time since placing (two minutes per stage), so there is no background worker to die on a sleeping host.

## Load

Each request opens its database session inside the function that uses it, and releases it before the response is built. Holding a connection while waiting for a worker thread deadlocked the pool under 100 simultaneous requests.

## Known limits

- One process: the chat lock, the chat limits and the eval-token rate limit are in memory, so a restart resets the counts.
- Tables are created on start; there are no migrations.
- Password guessing is limited per email: ten tries in ten minutes. Anyone who knows an address can therefore lock it out for that long, and like the chat limits the count is in memory.
- ETA uses straight-line distance, so it is optimistic compared with real roads. Road distance is built in but off (`ROAD_DISTANCE`); the README, under Delivery time, says why.
- A price limit worded unusually ("keep it cheap, three hundred tops") depends on the model passing it on. The message reader skips anything ambiguous, because a wrong limit would block a good order.
- Allergy wording typed in chat is matched by patterns, which cannot cover every sentence. When one is missed but names the allergen, the confirmation warns before the yes; a wording that names no allergen ("paneer upsets me" is read, "white stuff upsets me" is not) depends on the model. A dish ingredient the data does not label and the dish name does not mention cannot be detected.
