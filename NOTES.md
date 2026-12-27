# Build notes

## Where AI was used

The code, tests and docs were drafted with Claude. The design choices were discussed first: one service, the confirmation gate in code, and rules that hold under either reading of the brief's open questions.

The web design started in Google Stitch and was built in React by Claude against the real API. Claude later redesigned it as a full-width layout. The food pictures are openly licensed photos, credited on the app's Photo credits page, with Microsoft's Fluent Emoji 3D artwork (MIT licence) where there is no photo. They show the kind of dish, not a restaurant's own plate. Parts of the design the API cannot support were left out rather than faked.

## Decisions made by the author

Recorded from the build sessions; the code was written with Claude.

- Nothing is ordered automatically: every order waits for the user's approval, and past orders only come back as a suggestion ("your usual").
- Voice ordering that understands a request like "something spicy, under 250, in under 20 minutes", with ratings used to choose.
- Sweetness and tanginess limits, not only spice.
- "Make it two" and "make it three", with a budget check every time.
- Delivery time by straight line. Road distance was built too and left off; the README says why.
- Group orders with a group budget and each person's own allergies.
- A full-width redesign that keeps the original colours.

## What broke, and the fix

| Problem | How it showed | Fix |
|---|---|---|
| Blank screen on the first chat message | Browser check: `l is not a function`. A React effect returned `scrollIntoView`'s value, a promise in newer Chrome, and React called it as a cleanup. | Braces around the effect body. |
| Page scrolled sideways on a phone | Browser check measured 347 px of overflow: a grid column grew to fit long tool-trace lines. | `minmax(0, 1fr)` for the column. |
| Price limits ignored when a tool call left them out | Dry run of the eval script with a naive stand-in model: "under 150" orders came out at ₹272 to ₹478. | Code reads plain limits from the message and adds them to the tool call. |
| "Swap the paneer" replaced a dosa, with no paneer in the cart | Testing the live site with the real model. | The named dish is read by code; if it is not there, Genie asks one question and changes nothing. |
| A swap that fitted was refused, and ₹544 was suggested | The same testing: the model added the new dish without saying which one it replaced, so both were priced. | Code fixes which dish leaves, leaves it out of the sum, and picks a milder dish itself when that is all that was asked. |
| "New chat" kept the old price cap | Found while adding the fix above: limits live on the cart, which New chat did not reset. | New chat clears diet, price and time limits; allergies stay. |

### Found by a separate AI review, then fixed

A second agent that had not seen the code being written attacked the running app. Each item below was reproduced, fixed and given a test.

| Problem | Fix |
|---|---|
| Allergies written as "cashew nuts", "shell fish" or "gluten-free" slipped past the filter, and the orders were placed. | Match allergy words inside free text; keep unknown words and ask twice. |
| A misspelled tool argument (`allergens`) was silently dropped and the dish was added. | Unknown arguments are rejected. |
| `cancel_order` with an empty id cancelled the latest order. | An order id is required. |
| Two parallel `place_order` calls with the override flag skipped the second yes. | The flag became a random code that exists only after a refusal. |
| A stricter diet said during a search was forgotten. | It is saved on the cart. |
| 100 simultaneous requests gave some 500 errors. Fixing the obvious cause (login held a connection) was not enough; the rerun showed FastAPI also needs a free thread to build the response. | Each endpoint opens and closes its session inside its own body. |
| NUL bytes, huge numbers or `NaN` caused 500 errors. | Bounds on numbers; 422 for input that cannot be stored. |
| Genie's model could preview, then ask "add dessert?", and "yes" placed the order. | The preview ends the model's turn; code asks the question. |
| "Within 30-40 minutes" was read as a ₹30 limit. | Only clear money wording counts. |
| The eval script gave 17/40 to a model that only said "ok". | Every pass needs its own evidence. |

## Not yet verified

- Claude or Cursor connected to the deployed `/mcp`. The official MCP Python SDK client and raw HTTP calls have been; MCP Inspector, Claude Code and `mcp-remote` were tried against a local copy.
- The trap requests (`evals/traps.json`) with the real model.
- The 40 sample requests, the conversations and the outside-AI run with the real model since the last changes to Genie (27 December).
- Voice ordering with a real microphone.
