import { useEffect, useRef, useState } from "react";
import { events } from "./api.js";
import { quiet, speak } from "./voice.js";

// One turn = the user's message and everything Genie did about it.
const newTurn = (you) => ({ you, steps: [], text: "", picks: null, preview: null, order: null, second: null, refused: null, error: null, stats: null, done: false });

// Confirmation ids and override codes are for the server, not the screen: they never enter the UI state.
function clean({ confirmation_id, override_code, next_step, ...rest }) {
  return rest;
}

function reduce(turn, event, rev) {
  const steps = turn.steps;
  switch (event.type) {
    case "token":
      // After a preview, order or refusal the server repeats it as text. The cards already say it:
      // anything the numbers alone do not show arrives as the preview's notes.
      return turn.preview || turn.order || turn.second || turn.refused ? turn : { ...turn, text: turn.text + event.text };
    case "notice":
      return { ...turn, notice: event.text };
    case "retract":
      return { ...turn, text: "" };
    case "tool_call":
      return { ...turn, steps: [...steps, { name: event.name, args: clean(event.arguments), ok: undefined }] };
    case "tool_result": {
      const at = steps.findLastIndex((s) => s.name === event.name && s.ok === undefined);
      const result = clean(event.result ?? {});
      const next = { ...turn, steps: steps.map((s, n) => (n === at ? { ...s, ok: event.ok, result } : s)) };
      if (event.name === "place_order" && !event.ok) {
        next[result.error === "extra_confirmation_required" ? "second" : "refused"] = { ...result, rev };
      }
      return next;
    }
    case "preview":
      return { ...turn, preview: { ...clean(event.preview), notes: event.notes ?? [], rev } };
    case "order":
      return { ...turn, order: event.order };
    case "options": // checked ways to get what was asked; `brief` is the reply without its numbered list
      return { ...turn, options: event.options, brief: event.brief ?? turn.brief };
    case "suggestions":
      return { ...turn, picks: event.picks, brief: event.brief };
    case "done": {
      const { type, ...stats } = event; // timings, token counts and the limits applied: nothing secret
      return { ...turn, stats };
    }
    case "error":
      return { ...turn, error: event.message };
    default:
      return turn;
  }
}

const KEY = "genie-chat";
function restore(token) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY));
    if (saved?.owner !== token.slice(-8)) return [];
    return saved.turns.map((t) => (t.done ? t : { ...t, done: true, error: "This reply was interrupted. Check your cart, as some changes may have been saved." }));
  } catch {
    return [];
  }
}

export function useChat({ token, rev, onCart, onOrder, onSettled, onExpired }) {
  const [turns, setTurns] = useState(() => restore(token));
  const [busy, setBusy] = useState(false);
  const working = useRef(false); // state is too slow to stop a double click
  // Replies are read aloud from the first spoken message until the next typed one. Buttons leave it as it is.
  const [aloud, setAloudState] = useState(false);
  const reading = useRef(false);
  const setAloud = (on) => {
    reading.current = on;
    setAloudState(on);
    if (!on) quiet();
  };
  useEffect(() => quiet, []); // signing out stops the voice

  // The server remembers the conversation but cannot list it, so this tab keeps its own copy for a reload.
  useEffect(() => {
    try {
      sessionStorage.setItem(KEY, JSON.stringify({ owner: token.slice(-8), turns }));
    } catch { /* private window or full */ }
  }, [turns, token]);

  const last = (change) => setTurns((list) => [...list.slice(0, -1), change(list.at(-1))]);

  async function send(message, { voice } = {}) {
    const text = message.trim();
    if (!text || working.current) return;
    working.current = true;
    if (voice !== undefined) setAloud(voice);
    quiet();
    let said = ""; // every word of this reply, including the order question the preview card shows
    let notice = ""; // shown apart from the reply, so it is not taken back with it
    setBusy(true);
    setTurns((list) => [...list, newTurn(text)]);
    try {
      await events("/api/chat", {
        token,
        body: { message: text },
        onEvent(event) {
          if (event.type === "tool_result" && event.name === "add_to_cart" && event.ok) onCart(event.result);
          if (event.type === "order") onOrder(event.order);
          if (event.type === "token") said += event.text;
          if (event.type === "notice") notice = `${event.text} `;
          if (event.type === "retract") said = "";
          if (event.type === "error") said += ` ${event.message}`;
          const now = rev.current; // read now: React may run the update later
          last((turn) => reduce(turn, event, now));
        },
      });
    } catch (err) {
      if (err.status === 401) onExpired();
      last((turn) => ({ ...turn, error: "The connection was lost. Check your cart, as some changes may have been saved." }));
    } finally {
      last((turn) => ({ ...turn, done: true }));
      working.current = false;
      setBusy(false);
      if (reading.current) speak(notice + said);
      onSettled();
    }
  }

  function clear() {
    setAloud(false);
    setTurns([]);
  }

  return { turns, busy, send, clear, aloud, mute: () => setAloud(false) };
}
