# Build notes

## Where AI was used

The code, tests and docs were drafted with Claude. The design choices were discussed first: one service, the confirmation gate in code, and rules that hold under either reading of the brief's open questions.

_Add here, in your own words: what you checked yourself, what you changed, and what you rejected._

## What broke, and the fix

| Problem | How it showed | Fix |
|---|---|---|
| Blank screen on the first chat message | Browser check: `l is not a function`. A React effect returned `scrollIntoView`'s value, a promise in newer Chrome, and React called it as a cleanup. | Braces around the effect body. |
| Page scrolled sideways on a phone | Browser check measured 347 px of overflow: a grid column grew to fit long tool-trace lines. | `minmax(0, 1fr)` for the column. |
| Price limits ignored when a tool call left them out | Dry run of the eval script with a naive stand-in model: "under 150" orders came out at ₹272 to ₹478. | Code reads plain limits from the message and adds them to the tool call. |
| "New chat" kept the old price cap | Found while adding the fix above: limits live on the cart, which New chat did not reset. | New chat clears diet, price and time limits; allergies stay. |

## Not yet verified

- Genie with a real model (tests use a scripted one).
- The Docker image build.
- The deployed app, and Claude or Cursor connected to it.
