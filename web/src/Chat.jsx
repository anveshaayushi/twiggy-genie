import { useEffect, useRef, useState } from "react";
import { api, events } from "./api.js";

const IDEAS = [
  "Something spicy under ₹300 in 30 minutes, no peanuts",
  "A light Jain lunch",
  "Chicken biryani for two",
];

function Trace({ item }) {
  const state = item.ok === undefined ? "…" : item.ok ? "✓" : "✕";
  return (
    <details className={`trace ${item.ok === false ? "failed" : ""}`}>
      <summary>
        <span>{state}</span> <code>{item.name}</code>{" "}
        <span className="muted">{item.ok === false ? item.result?.message : JSON.stringify(item.arguments)}</span>
      </summary>
      <pre>{JSON.stringify(item.result ?? "running", null, 2)}</pre>
    </details>
  );
}

function Preview({ preview, live, onAnswer }) {
  const { cart } = preview;
  return (
    <div className="card">
      <h3>Order preview · {cart.restaurant_name}</h3>
      <ul className="lines">
        {cart.items.map((i) => (
          <li key={i.dish_id}><span>{i.quantity} × {i.name}</span><span>₹{i.line_total}</span></li>
        ))}
        <li className="total"><span>Total</span><span>₹{preview.total}</span></li>
      </ul>
      <p className="muted small">About {cart.eta_minutes} min to {preview.delivery_address}</p>
      {cart.warnings.map((w) => <p key={w} className="warn">{w}</p>)}
      {live && (
        <div className="row">
          <button className="primary" onClick={() => onAnswer("yes")}>Yes, place it</button>
          <button onClick={() => onAnswer("no")}>No</button>
        </div>
      )}
    </div>
  );
}

export default function Chat({ token, onChange, onOrder }) {
  const [items, setItems] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  // Braces matter: newer Chrome returns a promise from scrollIntoView, and React would call it as a cleanup.
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [items]);

  function handle(event) {
    if (event.type === "token") {
      setItems((list) => {
        const last = list.at(-1);
        return last?.kind === "genie"
          ? [...list.slice(0, -1), { ...last, text: last.text + event.text }]
          : [...list, { kind: "genie", text: event.text }];
      });
    } else if (event.type === "retract") {
      // The server withdrew what the model wrote this turn: only its own yes/no question may follow.
      setItems((list) => {
        const mine = list.findLastIndex((i) => i.kind === "you");
        return list.filter((i, n) => n <= mine || i.kind !== "genie");
      });
    } else if (event.type === "tool_call") {
      setItems((list) => [...list, { kind: "tool", name: event.name, arguments: event.arguments }]);
    } else if (event.type === "tool_result") {
      setItems((list) => {
        const at = list.findLastIndex((i) => i.kind === "tool" && i.name === event.name && i.ok === undefined);
        return list.map((i, n) => (n === at ? { ...i, ok: event.ok, result: event.result } : i));
      });
      onChange();
    } else if (event.type === "preview") {
      setItems((list) => [...list, { kind: "preview", preview: event.preview }]);
    } else if (event.type === "order") {
      onOrder(event.order);
    } else if (event.type === "error") {
      setItems((list) => [...list, { kind: "error", text: event.message }]);
    }
  }

  async function send(message) {
    if (!message.trim() || busy) return;
    setText("");
    setBusy(true);
    setItems((list) => [...list, { kind: "you", text: message }]);
    try {
      await events("/api/chat", { token, body: { message }, onEvent: handle });
    } catch (err) {
      setItems((list) => [...list, { kind: "error", text: err.message }]);
    } finally {
      setBusy(false);
      onChange();
    }
  }

  async function newChat() {
    await api("/api/chat", { token, method: "DELETE" });
    setItems([]);
  }

  const lastUser = items.findLastIndex((i) => i.kind === "you");
  return (
    <section className="chat">
      <div className="log" aria-live="polite">
        {items.length === 0 && (
          <div className="empty">
            <h2>What are you in the mood for?</h2>
            {IDEAS.map((idea) => <button key={idea} onClick={() => send(idea)}>{idea}</button>)}
          </div>
        )}
        {items.map((item, n) => {
          if (item.kind === "tool") return <Trace key={n} item={item} />;
          if (item.kind === "preview")
            return <Preview key={n} preview={item.preview} live={!busy && n > lastUser} onAnswer={send} />;
          return <div key={n} className={`bubble ${item.kind}`}>{item.text}</div>;
        })}
        {busy && <p className="muted small">Genie is working…</p>}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <button type="button" onClick={newChat} disabled={busy}>New chat</button>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Message Genie" aria-label="Message Genie" />
        <button className="primary" disabled={busy || !text.trim()}>Send</button>
      </form>
    </section>
  );
}
