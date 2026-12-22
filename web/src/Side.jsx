import { useEffect, useState } from "react";
import { api, events } from "./api.js";

const STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

function Tracker({ token, initial }) {
  const [order, setOrder] = useState(initial);
  const [error, setError] = useState("");

  // Live tracking: the server pushes a message whenever the status changes.
  useEffect(() => {
    const stop = new AbortController();
    events(`/api/orders/${initial.order_id}/events`, { token, signal: stop.signal, onEvent: setOrder }).catch(() => {});
    return () => stop.abort();
  }, [token, initial.order_id]);

  async function cancel() {
    try {
      setOrder(await api(`/api/orders/${order.order_id}/cancel`, { token, method: "POST" }));
    } catch (err) {
      setError(err.message);
    }
  }

  const at = STAGES.indexOf(order.status);
  return (
    <div className="card">
      <h3>{order.restaurant_name} · ₹{order.total}</h3>
      {order.status === "CANCELLED" ? (
        <p className="warn">Cancelled</p>
      ) : (
        <ol className="stages">
          {STAGES.map((s, n) => <li key={s} className={n <= at ? "done" : ""}>{s.replaceAll("_", " ").toLowerCase()}</li>)}
        </ol>
      )}
      {order.can_cancel && <button onClick={cancel}>Cancel order</button>}
      {error && <p className="error">{error}</p>}
    </div>
  );
}

export default function Side({ token, version, order, profile, onLogout }) {
  const [cart, setCart] = useState(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    api("/api/cart", { token }).then(setCart).catch(() => {});
  }, [token, version]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
    } catch {
      window.prompt("Copy your token", token);
    }
  }

  return (
    <aside>
      <h2>Cart</h2>
      {!cart?.items.length && <p className="muted">Nothing yet.</p>}
      {cart?.items.length > 0 && (
        <div className="card">
          <h3>{cart.restaurant_name}</h3>
          <ul className="lines">
            {cart.items.map((i) => (
              <li key={i.dish_id}><span>{i.quantity} × {i.name}</span><span>₹{i.line_total}</span></li>
            ))}
            <li className="total"><span>Total</span><span>₹{cart.total}</span></li>
          </ul>
          <p className="muted small">About {cart.eta_minutes} min</p>
          {cart.warnings.map((w) => <p key={w} className="warn">{w}</p>)}
        </div>
      )}
      {order && <><h2>Latest order</h2><Tracker key={order.order_id} token={token} initial={order} /></>}
      {profile && (
        <>
          <h2>Your profile</h2>
          <p className="muted small">
            {profile.diet} · {profile.city}
            {profile.budget != null && ` · budget ₹${profile.budget}`}
            {profile.allergens.length > 0 && ` · no ${profile.allergens.join(", ").replaceAll("_", " ")}`}
          </p>
        </>
      )}
      <h2>Use from Claude or Cursor</h2>
      <p className="muted small">MCP URL: <code>{location.origin}/mcp</code><br />Send your token as a bearer header.</p>
      <div className="row">
        <button onClick={copy}>{copied ? "Copied" : "Copy token"}</button>
        <button onClick={onLogout}>Log out</button>
      </div>
    </aside>
  );
}
