// Group orders: friends add their own dishes from a shared link, and the host checks out once.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import { ALLERGENS, DIETS, STATUS, amounts, clock, friendly, rupees, tracked } from "./lib.js";
import { useStore } from "./store.js";
import { RestaurantPicture, cuisineOf } from "./food.jsx";
import { AllergenPicker, AllergenRow, Copy, Dialog, Disclaimer, Icon, Notice, VegMark, vegLabel } from "./ui.jsx";

const read = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const keep = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private window */ } };
const passKey = (code) => `genie-group-${code}`;
const NAME = "genie-name";

/** What the host calls themselves, remembered from last time. */
export const hostName = () => read(NAME)?.trim() || "Host";

// ---------------------------------------------------------------- Start one (signed in)

export function GroupHome() {
  const { call, go, profile } = useStore();
  const [name, setName] = useState(() => read(NAME) ?? "");
  const [places, setPlaces] = useState(null);
  const [mine, setMine] = useState([]);
  const [problem, setProblem] = useState("");
  const [starting, setStarting] = useState(false);
  useEffect(() => {
    call("/api/restaurants?limit=20").then((s) => setPlaces(s.restaurants)).catch(() => setPlaces([]));
    call("/api/groups").then(setMine).catch(() => {});
  }, [profile]);
  async function start(restaurant_id) {
    setStarting(true);
    setProblem("");
    try {
      const group = await call("/api/groups", { method: "POST", body: { restaurant_id, name: name.trim() || "Host" } });
      go(`group/${group.code}`);
    } catch (err) {
      setProblem(friendly(err.data, err.message));
      setStarting(false);
    }
  }
  return (
    <main className="page">
      <h1>Order with friends</h1>
      <p className="lead">Pick a restaurant and share the link. Everyone adds their own food, you confirm once, and the bill is split by person.</p>
      {mine.length > 0 && (
        <section className="recent"><h2>Your open group orders</h2>
          {mine.map((g) => (
            <a key={g.code} className="card row" href={`#/group/${g.code}`}>
              <div><b>{g.restaurant_name}</b><span className="meta">{g.joined} {g.joined === 1 ? "person" : "people"}</span></div>
              <span className="money">{rupees(g.total)}</span>
            </a>
          ))}
        </section>
      )}
      <label className="field short">Your name, as friends will see it
        <input value={name} maxLength={30} placeholder="Host" onChange={(e) => { setName(e.target.value); keep(NAME, e.target.value); }} /></label>
      {problem && <Notice kind="error">{problem}</Notice>}
      {!places && <p className="meta">Loading restaurants…</p>}
      {places?.length === 0 && <Notice kind="warn">No restaurant can take an order from you right now.</Notice>}
      <div className="places">
        {places?.map((r) => (
          <article key={r.restaurant_id} className="place">
            <span className="plate" style={{ "--tint": cuisineOf(r.cuisine).tint }}><RestaurantPicture restaurant={r} /><span className="eta">{r.eta_minutes} min</span></span>
            <span className="placename"><b>{r.name}</b><span className="score"><Icon name="star" size={12} />{r.rating}</span></span>
            <span className="meta">{r.cuisine}</span>
            <button className="btn primary" disabled={starting} onClick={() => start(r.restaurant_id)}>Start group order</button>
          </article>
        ))}
      </div>
    </main>
  );
}

// ---------------------------------------------------------------- One group order

/** The page for someone who opened a link without an account. */
export function GuestGroup({ code, expired }) {
  return (
    <>
      <header className="topbar"><div>
        <a className="brand" href="#/"><span className="avatar"><Icon name="spark" /></span>Twiggy Genie</a>
        <span className="right"><a className="pill" href="#/">Get your own Genie</a></span>
      </div></header>
      {expired && (
        <div className="page narrow">
          <Notice kind="warn" title="Your sign-in ended." action={<a className="btn small" href="#/">Sign in</a>}>
            If you started this group order, sign in again. It is listed under Group.
          </Notice>
        </div>
      )}
      <GroupRoom code={code} />
    </>
  );
}

export function GroupRoom({ code, token, onPlaced }) {
  const [pass, setPass] = useState(() => read(passKey(code)));
  const [group, setGroup] = useState(null);
  const [menu, setMenu] = useState(null);
  const [failed, setFailed] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(null); // what the host is about to remove or cancel
  const summary = useRef(null);

  const call = useCallback((path = "", options = {}) => api(`/api/groups/${encodeURIComponent(code)}${path}`,
    { token, ...options, headers: pass ? { "X-Group-Member": pass } : undefined }), [code, token, pass]);
  // An answer that left earlier can arrive later: never go back to an older version.
  const show = useCallback((next) => setGroup((old) => (old && next.version < old.version ? old : next)), []);
  const refresh = useCallback(() => call().then((g) => { show(g); setFailed(""); })
    .catch((err) => setFailed(friendly(err.data, err.message))), [call]);
  useEffect(() => { refresh(); }, [refresh]);

  const open = group?.status === "open";
  const moving = group?.status === "placed" && !["DELIVERED", "CANCELLED"].includes(group.order_status);
  useEffect(() => {
    if (group && !open && !moving) return;
    const timer = setInterval(() => { if (!document.hidden) refresh(); }, 3000);
    return () => clearInterval(timer);
  }, [open, moving, refresh, !group]);
  useEffect(() => {
    if (group?.you && open) call("/menu").then(setMenu).catch((err) => setProblem(friendly(err.data, err.message)));
  }, [group?.you, open, call]);

  async function change(request) {
    setBusy(true);
    setProblem("");
    try {
      const next = await request();
      if (next) show(next);
    } catch (err) {
      setProblem(friendly(err.data, err.message));
      refresh();
    }
    setBusy(false);
  }
  const setQuantity = (dish_id, quantity) => change(() => call("/items", { method: "PUT", body: { dish_id, quantity } }));
  function leave() {
    const what = leaving;
    setLeaving(null);
    change(what.member_id ? () => call(`/members/${what.member_id}`, { method: "DELETE" })
      : async () => { await call("", { method: "DELETE" }); await refresh(); });
  }
  function joined(memberToken) {
    keep(passKey(code), memberToken);
    setPass(memberToken);
  }

  if (!group) return <main className="page narrow">{failed ? <Notice kind="error">{failed}</Notice> : <p className="meta">Opening the group order…</p>}</main>;

  const title = (
    <div>
      <span className="eyebrow orange">Group order • started by {group.host_name}</span>
      <h1>{group.restaurant_name}</h1>
    </div>
  );
  const over = group.status === "cancelled" ? "The host cancelled this group order."
    : group.status === "expired" ? "This group order has expired. Ask the host for a new link." : null;

  if (!group.you) {
    return (
      <main className="page narrow">
        {title}
        {over && <Notice kind="warn">{over}</Notice>}
        {group.status === "placed" && <Notice kind="ok">This group order has already been placed.</Notice>}
        {open && <Join code={code} token={token} group={group} onJoin={joined} />}
      </main>
    );
  }

  const me = group.members.find((m) => m.member_id === group.you);
  const have = Object.fromEntries(me.items.map((i) => [i.dish_id, i.quantity]));
  const link = `${location.origin}/#/group/${group.code}`;
  const fits = menu?.filter((d) => d.allowed) ?? [];
  const not = menu?.filter((d) => !d.allowed) ?? [];

  const everyone = (
    <section className="card" aria-label="Everyone's order">
      <h2>Everyone’s order</h2>
      <ul className="lines">
        {group.members.map((m) => (
          <li key={m.member_id} className="stack">
            <div className="between">
              <span className="dish">{m.name}{m.member_id === group.you && " (you)"}{m.is_host && <span className="tag">Host</span>}</span>
              <span className="money">{rupees(m.subtotal)}</span>
            </div>
            <p className="fine">{m.items.length ? m.items.map((i) => `${i.quantity} × ${i.name}`).join(", ") : "Nothing yet"}</p>
            {group.is_host && !m.is_host && open && <button className="link red" disabled={busy} onClick={() => setLeaving(m)}>Remove {m.name}</button>}
          </li>
        ))}
        <li className="total"><span>Total</span><span className="money big">{rupees(group.total)}</span></li>
      </ul>
      {open && group.budget != null && (group.total <= group.budget
        ? <p className="meta">{rupees(group.budget - group.total)} left of the {rupees(group.budget)} group budget.</p>
        : <Notice kind="warn">{rupees(group.total - group.budget)} over the {rupees(group.budget)} group budget.{!group.is_host && " The host will be asked to confirm again."}</Notice>)}
      {open && group.eta_minutes != null && <p className="meta">About {group.eta_minutes} min once ordered.</p>}
      {open && !group.is_host && <p className="fine">{group.host_name} places the order. You can change your food until then.</p>}
    </section>
  );

  return (
    <main className="page">
      {title}
      {over && <Notice kind="warn">{over}</Notice>}
      {group.status === "placed" && (
        <Notice kind="ok" title={`Group order: ${STATUS[group.order_status].toLowerCase()}`}
          action={group.order_id && <a className="btn small" href={`#/orders/${group.order_id}`}>Track order</a>}>
          Each person’s share is listed below.
        </Notice>
      )}
      {open && group.unavailable_reason && <Notice kind="warn">{group.unavailable_reason}</Notice>}
      {open && group.is_host && (
        <section className="card">
          <div className="field"><span>Share this link</span><div className="copyrow"><code>{link}</code><Copy value={link} label="Copy link" /></div></div>
          <p className="fine">Friends add their own food, no account needed. Each person’s diet and allergies apply to their own dishes. To try it as a friend, open the link in a private window.</p>
        </section>
      )}
      {problem && <Notice kind="error">{problem}</Notice>}
      {!open ? everyone : (
        <div className="cols wide">
          <div className="stackcol">
            <h2>Add your food</h2>
            {!menu && <p className="meta">Loading the menu…</p>}
            {menu && !fits.length && <p className="meta">No dish here fits your diet and allergen settings.</p>}
            <Disclaimer />
            <div className="grid2">
              {fits.map((d) => (
                <article key={d.dish_id} className="card dishcard">
                  <div className="between top"><h3 className="dish"><VegMark type={d.veg_type} />{d.name}</h3><span className="money">{rupees(d.price)}</span></div>
                  <p className="meta">{vegLabel(d.veg_type)} • spice {d.spice_level} of 5 • rated {d.rating}</p>
                  <AllergenRow dish={d} excluded={[]} />
                  {have[d.dish_id] ? (
                    <span className="stepper">
                      <button aria-label={`One less ${d.name}`} disabled={busy} onClick={() => setQuantity(d.dish_id, have[d.dish_id] - 1)}><Icon name="minus" size={16} /></button>
                      <b aria-live="polite">{have[d.dish_id]}</b>
                      <button aria-label={`One more ${d.name}`} disabled={busy || have[d.dish_id] >= 10} onClick={() => setQuantity(d.dish_id, have[d.dish_id] + 1)}><Icon name="plus" size={16} /></button>
                    </span>
                  ) : <button className="btn primary" disabled={busy} onClick={() => setQuantity(d.dish_id, 1)}>Add</button>}
                </article>
              ))}
            </div>
            {not.length > 0 && (
              <details className="hint"><summary>Not for you ({not.length})</summary>
                <ul>{not.map((d) => <li key={d.dish_id}>{d.name}: {d.blocked_reason}</li>)}</ul></details>
            )}
          </div>
          <div className="stackcol" ref={summary}>
            {everyone}
            {group.is_host && <Budget value={group.budget} busy={busy} onSave={(budget) => change(() => call("/budget", { method: "PUT", body: { budget } }))} />}
            {group.is_host && <Checkout group={group} call={call} refresh={refresh} onPlaced={onPlaced} />}
            {group.is_host && <button className="link red" disabled={busy} onClick={() => setLeaving({})}>Cancel this group order</button>}
          </div>
        </div>
      )}
      {open && (
        <div className={`cartbar groupbar ${token ? "" : "alone"}`}>
          <div><b>Group total {rupees(group.total)}{group.budget != null && ` of ${rupees(group.budget)}`}</b><span className="fine">{group.joined} {group.joined === 1 ? "person" : "people"} • not ordered yet</span></div>
          <button className="btn orange" onClick={() => summary.current?.scrollIntoView({ behavior: "smooth" })}>{group.is_host ? "Review order" : "See everyone’s"}</button>
        </div>
      )}
      {leaving && (
        <Dialog title={leaving.member_id ? `Remove ${leaving.name} and their food?` : "Cancel this group order?"}
          confirm={leaving.member_id ? "Remove" : "Yes, cancel"} cancel="Keep" danger onCancel={() => setLeaving(null)} onConfirm={leave}>
          {leaving.member_id ? "They can join again with the link." : "The link stops working and nothing is ordered."}
        </Dialog>
      )}
    </main>
  );
}

// ---------------------------------------------------------------- Join

function Join({ code, token, group, onJoin }) {
  const [form, setForm] = useState({ name: "", diet: "veg", allergens: [], other: "" });
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  // Someone with an account starts from their saved diet and allergies.
  useEffect(() => {
    if (token) api("/api/profile", { token }).then((p) => setForm((f) => ({
      ...f, diet: p.diet, allergens: p.allergens.filter(tracked), other: p.allergens.filter((a) => !tracked(a)).join(", "),
    }))).catch(() => {});
  }, [token]);
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setProblem("");
    const allergens = [...form.allergens, ...form.other.split(",").map((s) => s.trim()).filter(Boolean)];
    try {
      const out = await api(`/api/groups/${encodeURIComponent(code)}/join`, { method: "POST", body: { name: form.name, diet: form.diet, allergens } });
      onJoin(out.member_token);
    } catch (err) {
      setProblem(friendly(err.data, err.message));
      setBusy(false);
    }
  }
  const field = (key) => ({ value: form[key], onChange: (e) => setForm({ ...form, [key]: e.target.value }) });
  return (
    <form className="card form" onSubmit={submit}>
      <p className="lead">{group.joined} {group.joined === 1 ? "person is" : "people are"} in. Join to add your own food; {group.host_name} places the order.</p>
      <label className="field">Your name<input required maxLength={30} autoFocus {...field("name")} /></label>
      <fieldset><legend>Dietary preference</legend>
        <div className="diets">
          {Object.entries(DIETS).map(([key, label]) => (
            <label key={key} className={`pick ${form.diet === key ? "on" : ""}`}>
              <input type="radio" name="diet" checked={form.diet === key} onChange={() => setForm({ ...form, diet: key })} />
              <VegMark type={{ eggetarian: "egg", nonveg: "nonveg" }[key] ?? "veg"} />{label}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset><legend>Allergens to exclude</legend>
        <AllergenPicker options={ALLERGENS} value={form.allergens} onChange={(allergens) => setForm({ ...form, allergens })} />
        <label className="field">Anything else to avoid<input maxLength={200} placeholder="For example fish, sesame" {...field("other")} />
          <small>The menu data does not track these, so only dish names are checked.</small></label>
      </fieldset>
      <p className="fine">The others see your name and what you add, not your diet or allergies.</p>
      {problem && <Notice kind="error">{problem}</Notice>}
      <button className="btn primary full" disabled={busy || !form.name.trim()}>{busy ? "Joining…" : "Join the order"}</button>
    </form>
  );
}

// ---------------------------------------------------------------- Group budget (host)

function Budget({ value, busy, onSave }) {
  const [text, setText] = useState(value ?? "");
  useEffect(() => { setText(value ?? ""); }, [value]);
  const next = text === "" ? null : Number(text);
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); onSave(next); }}>
      <label className="field">Group budget in ₹ (optional)
        <input type="number" inputMode="numeric" min="1" step="1" max="1000000" value={text} placeholder="For example 1500" onChange={(e) => setText(e.target.value)} /></label>
      <button className="btn small" disabled={busy || next === value}>{next === null && value != null ? "Remove budget" : "Set budget"}</button>
      <p className="fine">Everyone sees what is left. Going over is allowed, but you are asked to confirm twice.</p>
    </form>
  );
}

// ---------------------------------------------------------------- Checkout (host)

function Checkout({ group, call, refresh, onPlaced }) {
  const [preview, setPreview] = useState(null);
  const [second, setSecond] = useState(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const secret = useRef({}); // confirmation id and override code: sent back to the server, never shown

  const stop = (message) => { setPreview(null); setSecond(null); setProblem(message); refresh(); };
  async function review() {
    setBusy(true);
    setProblem("");
    setSecond(null);
    try {
      const { confirmation_id, ...rest } = await call("/preview", { method: "POST" });
      secret.current = { confirmation_id };
      setPreview(rest);
    } catch (err) {
      stop(friendly(err.data, err.message));
    }
    setBusy(false);
  }
  async function place() {
    setBusy(true);
    try {
      const order = await call("/place", { method: "POST", body: secret.current });
      onPlaced?.(order);
      await refresh();
    } catch (err) {
      if (err.data?.error === "extra_confirmation_required") {
        secret.current.override_code = err.data.override_code;
        setSecond(err.data.reasons);
      } else {
        stop(err.data ? friendly(err.data) : "The connection was lost, so we cannot tell if the order was placed. Check Orders before trying again.");
      }
    }
    setBusy(false);
  }

  const stale = preview && preview.version !== group.version;
  if (!preview || stale) {
    return (
      <>
        {problem && <Notice kind="error" title="Not placed.">{problem}</Notice>}
        {stale && <Notice kind="warn" title="The order or budget changed.">Review it again before placing it.</Notice>}
        <button className="btn orange" disabled={busy || !group.total} onClick={review}>{busy ? "Checking everyone’s food…" : "Review group order"}</button>
      </>
    );
  }
  const reasons = second ?? preview.extra_confirmation_reasons;
  return (
    <section className={second ? "second" : "preview"} aria-label="Group order preview">
      <div>
        <span className="eyebrow">{second ? "Second confirmation • not placed yet" : "Order preview • locked summary"}</span>
        <h3>{preview.restaurant_name}</h3>
      </div>
      {reasons.length > 0 && <Notice kind="warn" title={second ? "One more check" : "You will be asked once more"}>{amounts(reasons.join(" "))}</Notice>}
      <ul className="lines">
        {preview.members.map((m) => (
          <li key={m.member_id}>
            <div><span className="dish">{m.name}</span><span className="fine">{m.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</span></div>
            <span className="money">{rupees(m.subtotal)}</span>
          </li>
        ))}
        <li className="total"><span>Total</span><span className="money big">{rupees(preview.total)}</span></li>
      </ul>
      {preview.budget != null && preview.total <= preview.budget && <p className="fine">Budget check: within {group.budget != null ? "the group" : "your"} budget of {rupees(preview.budget)}, {rupees(preview.budget - preview.total)} left.</p>}
      <p className="meta">{preview.delivery_address} • about {preview.eta_minutes} min • valid until {clock(preview.expires_at)}</p>
      <Disclaimer />
      <div className="actions">
        <button className="btn primary grow" disabled={busy} onClick={place}>
          {busy ? "Placing your order…" : `${second ? "Yes, place it anyway" : "Yes, place order"} • ${rupees(preview.total)}`}
        </button>
        <button className="btn" disabled={busy} onClick={() => { setPreview(null); setSecond(null); }}>Keep editing</button>
      </div>
    </section>
  );
}
