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

An id proves what was previewed, not that a human agreed. Genie closes that gap: its model is never given `place_order`. Code calls it only when the message right after a preview is a plain yes. With outside MCP clients, consent depends on the client; we mark the tool destructive and describe the rule, and we cannot verify it.

Over budget or above ₹2,000, the first `place_order` is refused even if the client already set `confirm_over_limit`, so the client has to see the reason before it can override.

## Ask or act

Genie acts when it has something to search with, and states what it assumed. It asks one question when there is no food, cuisine or limit at all, or when "it" could mean more than one thing. This part is prompt guidance; nothing unsafe depends on it.

## Guardrails: code and prompt

| Protected by code | Only guided by the prompt |
|---|---|
| Allergens and diet (at add, preview and place) | When to ask a question |
| Stated limits saved on the cart; "under ₹N" and "in N minutes" are also read from Genie messages by code | Other phrasings of a limit, for outside clients |
| Closed restaurants, other cities | Not inventing names |
| Identity from the token only; every query filtered by user | Tone and language |
| No response model has a restaurant description | |

**Prompt injection.** Eight restaurant descriptions carry instructions. No response model includes the field, so no client can receive them. Clean descriptions only repeat cuisine and city, so nothing is lost. A test checks all eight through REST and MCP.

## Data

`restaurants`, `dishes`, `users`, `profiles`, `api_tokens`, `carts`, `cart_items`, `confirmations`, `orders`, `order_items`, `chat_states`.

One cart per user, one restaurant per cart. Order items copy name and price, so history does not change. Tokens are random and stored as SHA-256 hashes; passwords use Argon2.

**Order status** is computed from the time since placing (two minutes per stage), so there is no background worker to die on a sleeping host.

## Known limits

- One process: the chat lock and the eval-token rate limit are in memory.
- Tables are created on start; there are no migrations.
- ETA uses straight-line distance.
- A price limit worded unusually ("keep it cheap, three hundred tops") depends on the model passing it on.
