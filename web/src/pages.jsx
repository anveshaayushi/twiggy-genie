import { useEffect, useRef, useState } from "react";
import { events } from "./api.js";
import { hostName } from "./Group.jsx";
import { CartCard, PreviewCard, SecondYes } from "./Order.jsx";
import { ALLERGENS, CITIES, DIETS, STAGES, STATUS, clock, friendly, itemCount, rupees, shortId, tracked, without, words } from "./lib.js";
import { Place } from "./Browse.jsx";
import { DishPicture, Feast, RestaurantPicture, cuisineOf } from "./food.jsx";
import { useMenu, useStore } from "./store.js";
import { NAME_KEY, nameFrom } from "./Now.jsx";
import { AllergenPicker, AllergenRow, Copy, CuisineArt, Dialog, Disclaimer, Icon, Notice, VegMark, vegLabel } from "./ui.jsx";

// ---------------------------------------------------------------- Cart and preview

export function CartPage({ review }) {
  const { cart, call, rev, revNow, go, placed, refreshCart, chat } = useStore();
  const [preview, setPreview] = useState(null);
  const [phase, setPhase] = useState("idle"); // idle | reviewing | placing
  const [second, setSecond] = useState(null);
  const [problem, setProblem] = useState(null);
  const secret = useRef({}); // confirmation id and override code: sent back to the server, never shown

  async function startReview() {
    setPhase("reviewing");
    setProblem(null);
    setSecond(null);
    try {
      const { confirmation_id, ...rest } = await call("/api/orders/preview", { method: "POST", body: {} });
      secret.current = { confirmation_id };
      setPreview({ ...rest, rev: revNow() });
    } catch (err) {
      setPreview(null);
      setProblem(friendly(err.data, err.message));
      refreshCart();
    }
    setPhase("idle");
  }

  // "Review order" elsewhere leads here and should not need a second click.
  const wanted = useRef(review);
  useEffect(() => {
    if (wanted.current && cart?.items.length && !chat.busy) {
      wanted.current = false;
      go("cart", true);
      startReview();
    }
  }, [cart, chat.busy]);

  async function place() {
    setPhase("placing");
    setProblem(null);
    try {
      const order = await call("/api/orders", { method: "POST", body: secret.current });
      placed(order);
      return;
    } catch (err) {
      if (err.data?.error === "extra_confirmation_required") {
        secret.current.override_code = err.data.override_code;
        setSecond(err.data.reasons);
      } else if (err.data) {
        setProblem(friendly(err.data));
        setPreview(null);
        setSecond(null);
        refreshCart();
      } else {
        setProblem("The connection was lost, so we cannot tell if the order was placed. Check Orders before trying again.");
        setPreview(null);
        setSecond(null);
      }
    }
    setPhase("idle");
  }

  // On a phone the answer appears below the cart, out of sight.
  const answer = useRef(null);
  useEffect(() => {
    if (preview || second || problem) answer.current.scrollIntoView({ block: "start" });
  }, [preview, second, problem]);

  const stale = preview && preview.rev !== rev;
  return (
    <main className="page">
      <a className="back" href="#/"><Icon name="left" size={16} />Back to Genie</a>
      <h1>Cart and order preview</h1>
      <div className="cols">
        <CartCard onReview={startReview} reviewing={phase === "reviewing"} />
        <div className="stackcol" ref={answer}>
          {problem && <Notice kind="error" title="Not placed.">{problem}</Notice>}
          {second && !stale ? (
            <SecondYes reasons={second} preview={preview} live={phase !== "placing"} placing={phase === "placing"} onYes={place}
              onNo={() => { setSecond(null); setPreview(null); }} />
          ) : preview ? (
            <PreviewCard preview={preview} status={phase === "placing" ? "placing" : stale ? "stale" : "ready"} onYes={place}
              onNo={() => setPreview(null)} onReview={startReview} />
          ) : (
            <section className="card empty dashed">
              <span className="round"><Icon name="receipt" /></span>
              <h2>No preview yet</h2>
              <p className="meta">{itemCount(cart) ? "Choose Review order. We check every dish, limit and the restaurant again, then ask for your yes." : "Add something to your cart first."}</p>
            </section>
          )}
        </div>
      </div>
      <AddMore />
    </main>
  );
}

/** A few more dishes from the cart's restaurant that fit the preferences and what is left of a stated limit. */
function AddMore() {
  const { call, cart, profile, changeCart, changing } = useStore();
  const [menu, setMenu] = useState(null);
  const id = cart?.items.length ? cart.restaurant_id : null;
  useEffect(() => {
    setMenu(null);
    if (id) call(`/api/restaurants/${id}/menu`).then(setMenu).catch(() => {});
  }, [id, profile]);
  if (!id || menu?.restaurant.restaurant_id !== id || !menu.restaurant.orderable) return null;
  const left = cart.max_total == null ? Infinity : cart.max_total - cart.total;
  const inCart = new Set(cart.items.map((i) => baseName(i.name)));
  const best = new Map();
  for (const d of [...menu.dishes].sort((a, b) => b.rating - a.rating || a.price - b.price)) {
    if (d.allowed && d.price <= left && !inCart.has(baseName(d.name)) && !best.has(baseName(d.name))) best.set(baseName(d.name), d);
  }
  const picks = [...best.values()].slice(0, 3);
  if (!picks.length) return null;
  return (
    <section className="addmore">
      <h2>Add more from {menu.restaurant.name}</h2>
      <div className="dishes">
        {picks.map((d) => (
          <article key={d.dish_id} className="card dishcard">
            <div className="dishtop">
              <div><h3 className="dish"><VegMark type={d.veg_type} />{d.name}</h3><span className="money big">{rupees(d.price)}</span>
                <p className="meta">spice {d.spice_level} of 5 · rated {d.rating}</p></div>
              <span className="thumb" style={{ "--tint": cuisineOf(menu.restaurant.cuisine).tint }}><DishPicture name={d.name} /></span>
            </div>
            <AllergenRow dish={d} excluded={cart.allergens_excluded} />
            <button className="btn add" disabled={changing} onClick={() => changeCart({ dish_id: d.dish_id })}>Add to cart</button>
          </article>
        ))}
      </div>
      <Disclaimer />
    </section>
  );
}

// ---------------------------------------------------------------- Orders

export const HEADINGS = {
  PLACED: (o) => `Order placed with ${o.restaurant_name}`,
  ACCEPTED: (o) => `${o.restaurant_name} accepted your order`,
  PREPARING: (o) => `${o.restaurant_name} is preparing your order`,
  OUT_FOR_DELIVERY: (o) => `Your order is on the way to ${o.delivery_address}`,
  DELIVERED: (o) => `Delivered to ${o.delivery_address}`,
  CANCELLED: () => "This order was cancelled",
};
const over = (order) => order.status === "DELIVERED" || order.status === "CANCELLED";

/** Live status: the server pushes a message at every change. Reconnects if the connection drops. */
export function useLive(order) {
  const { token, updateOrder } = useStore();
  const [lost, setLost] = useState(false);
  const id = order && !over(order) ? order.order_id : null;
  useEffect(() => {
    if (!id) return;
    const stop = new AbortController();
    let timer;
    let finished = false;
    async function listen() {
      try {
        await events(`/api/orders/${id}/events`, {
          token, signal: stop.signal,
          onEvent(o) { setLost(false); finished = over(o); updateOrder(o); },
        });
      } catch { /* retried below */ }
      if (!stop.signal.aborted && !finished) { setLost(true); timer = setTimeout(listen, 3000); }
    }
    listen();
    return () => { stop.abort(); clearTimeout(timer); };
  }, [id, token]);
  return lost && id;
}

function Tracker({ order }) {
  const { call, updateOrder } = useStore();
  const menu = useMenu(order.restaurant_id);
  const lost = useLive(order);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const at = STAGES.indexOf(order.status);

  async function cancel() {
    setAsking(false);
    setError("");
    try {
      updateOrder(await call(`/api/orders/${order.order_id}/cancel`, { method: "POST" }));
    } catch (err) {
      setError(err.data?.error === "too_late_to_cancel" ? "The restaurant has started preparing this, so it can no longer be cancelled." : friendly(err.data, err.message));
    }
  }

  return (
    <div className="cols wide">
      <section className="card">
        <div className="between top">
          <div>
            <span className="chips"><span className="mono navy">{shortId(order.order_id)}</span>
              <span className={`tag ${order.status === "DELIVERED" ? "green" : order.status === "CANCELLED" ? "red" : "peach"}`}>{STATUS[order.status]}</span></span>
            <h2 aria-live="polite">{HEADINGS[order.status](order)}</h2>
            <p className="meta">Placed at {clock(order.placed_at)} • estimated {order.eta_minutes} min when ordered</p>
          </div>
          <span className="money big">{rupees(order.total)}</span>
        </div>
        {order.status !== "CANCELLED" && (
          <ol className="stages">
            {STAGES.map((s, n) => (
              <li key={s} className={n < at ? "past" : n === at ? "past now" : ""} aria-current={n === at ? "step" : undefined}><i />{STATUS[s]}</li>
            ))}
          </ol>
        )}
        {!over(order) && <p className="fine">Simulated tracking: it follows the estimate, running faster than the clock.</p>}
        {lost && <Notice kind="warn">Live updates paused. Reconnecting…</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
        {order.can_cancel && <div className="between foot"><span className="meta">You can cancel until the restaurant starts preparing.</span>
          <button className="btn danger-line" onClick={() => setAsking(true)}>Cancel order</button></div>}
        {(order.status === "PREPARING" || order.status === "OUT_FOR_DELIVERY") && !error && (
          <p className="meta foot">The restaurant has started preparing this, so it can no longer be cancelled.</p>
        )}
      </section>
      <aside className="card">
        <div className="rest"><CuisineArt cuisine={menu?.restaurant.cuisine} /><div><h3>{order.restaurant_name}</h3><a href={`#/menu/${order.restaurant_id}`}>View menu</a></div></div>
        <ul className="lines">
          {order.items.map((i) => {
            const dish = menu?.dishes[i.dish_id];
            return (
              <li key={i.dish_id}>
                <div><span className="dish">{dish && <VegMark type={dish.veg_type} />}{i.quantity} × {i.name}</span>
                  {dish && <p className="fine">{vegLabel(dish.veg_type)} • {dish.allergens.length ? `Lists: ${dish.allergens.map(words).join(", ")}` : "No tracked allergens listed"}</p>}</div>
                <span className="money">{rupees(i.line_total)}</span>
              </li>
            );
          })}
          <li className="total"><span>Dish total</span><span className="money big">{rupees(order.total)}</span></li>
        </ul>
        <p className="meta">Delivering to {order.delivery_address}</p>
        <Disclaimer />
      </aside>
      {asking && (
        <Dialog title={`Cancel order ${shortId(order.order_id)}?`} confirm="Yes, cancel" cancel="Keep order" danger onConfirm={cancel} onCancel={() => setAsking(false)}>
          This stops your order with {order.restaurant_name}.
        </Dialog>
      )}
    </div>
  );
}

export function OrdersPage({ id }) {
  const { orders, refreshOrders, places } = useStore();
  useEffect(() => { refreshOrders(); }, []);
  if (!orders) return <main className="page"><h1>Orders</h1><p className="meta">Loading your orders…</p></main>;
  const shown = orders.find((o) => o.order_id === id) ?? orders.find((o) => !over(o)) ?? orders[0];
  const others = orders.filter((o) => o !== shown);
  const more = (places ?? []).filter((r) => r.orderable && r.restaurant_id !== shown?.restaurant_id).slice(0, 4);
  return (
    <main className="page">
      <h1>Orders</h1>
      {!shown && (
        <section className="card empty"><span className="round"><Icon name="receipt" /></span><h2>No orders yet</h2>
          <p className="meta">Tell Genie what you’re craving. Nothing is ordered until you say yes.</p>
          <a className="btn primary" href="#/">Ask Genie</a></section>
      )}
      {shown && <Tracker key={shown.order_id} order={shown} />}
      {others.length > 0 && (
        <section className="recent"><h2>Recent orders</h2>
          {others.map((o) => (
            <a key={o.order_id} className="card row" href={`#/orders/${o.order_id}`}>
              <div><span className="chips"><span className="mono">{shortId(o.order_id)}</span><span className={`tag ${o.status === "DELIVERED" ? "green" : o.status === "CANCELLED" ? "red" : "peach"}`}>{STATUS[o.status]}</span></span>
                <b>{o.restaurant_name}</b><span className="meta">{o.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</span></div>
              <span className="money">{rupees(o.total)}</span>
            </a>
          ))}
        </section>
      )}
      {more.length > 0 && (
        <section className="addmore"><h2>{shown ? "Order something else" : "Popular near you"}</h2>
          <div className="places">{more.map((r) => <Place key={r.restaurant_id} r={r} />)}</div>
        </section>
      )}
    </main>
  );
}

// ---------------------------------------------------------------- Restaurant menu

// Menus list one dish several times, as sizes or at different prices. They are shown as one card with options.
const baseName = (name) => name.replace(/\s*\([^)]*\)\s*$/, "");
const sizeOf = (name) => /\(([^)]*)\)\s*$/.exec(name)?.[1] ?? "Standard";
function grouped(dishes) {
  const groups = new Map();
  for (const d of dishes) {
    // Only options that are the same food, with the same allergens, share a card.
    const key = [baseName(d.name), d.veg_type, [...d.allergens].sort()].join("|");
    groups.set(key, [...(groups.get(key) ?? []), d]);
  }
  return [...groups.values()].map((options) => [...options].sort((a, b) => a.price - b.price));
}

export function MenuPage({ id }) {
  const { call, cart, changeCart, changing, profile, go } = useStore();
  const [menu, setMenu] = useState(null);
  const [error, setError] = useState("");
  // Loaded fresh, not from the lookup cache: what is allowed depends on the current preferences.
  useEffect(() => {
    setMenu(null);
    call(`/api/restaurants/${encodeURIComponent(id)}/menu`).then(setMenu).catch((err) => setError(friendly(err.data, err.message)));
  }, [id, profile]);
  async function withFriends() {
    try {
      const group = await call("/api/groups", { method: "POST", body: { restaurant_id: id, name: hostName() } });
      go(`group/${group.code}`);
    } catch (err) {
      setError(friendly(err.data, err.message));
    }
  }
  if (error) return <main className="page narrow"><Notice kind="error">{error}</Notice></main>;
  if (!menu) return <main className="page narrow"><p className="meta">Loading the menu…</p></main>;
  const r = menu.restaurant;
  const excluded = cart?.allergens_excluded ?? profile?.allergens ?? [];
  const fits = menu.dishes.filter((d) => d.allowed);
  const not = menu.dishes.filter((d) => !d.allowed);
  return (
    <main className="menupage">
      <section className="banner" style={{ "--tint": cuisineOf(r.cuisine).tint }}>
        <div className="wrap">
          <div>
            <a className="back" href="#/"><Icon name="left" size={16} />All restaurants</a>
            <h1>{r.name}</h1>
            <p>{r.cuisine} · open {r.open_hours.replace("-", " to ")} · {r.city}</p>
            <span className="chips">
              <span className="score"><Icon name="star" size={13} />{r.rating}</span>
              {r.eta_minutes != null && <span className="tag line">{r.eta_minutes} min</span>}
              <span className={`tag ${r.orderable ? "green" : "red"}`}>{r.orderable ? "Taking orders" : "Not available"}</span>
              {r.orderable && <button className="btn small" onClick={withFriends}>Order with friends</button>}
            </span>
          </div>
          <RestaurantPicture restaurant={r} />
        </div>
      </section>
      <div className="wrap band">
        {!r.orderable && <Notice kind="warn" title={r.unavailable_reason} />}
        <h2>Fits your preferences ({fits.length})</h2>
        <Disclaimer />
        <p className="fine">Pictures show the kind of dish, not this kitchen’s plate. <a href="#/credits">Photo credits</a></p>
        {!fits.length && <p className="meta">No dish here fits your diet and allergen settings.</p>}
        <div className="dishes">
          {grouped(fits).map((options) => {
            const [d] = options;
            const one = options.length === 1;
            const inCart = (dish) => cart?.items.find((i) => i.dish_id === dish.dish_id)?.quantity;
            const facts = (dish) => `spice ${dish.spice_level} of 5 · rated ${dish.rating}${dish.jain_friendly ? " · Jain-friendly" : ""}${dish.eta_minutes != null ? ` · ${dish.eta_minutes} min` : ""}`;
            const add = (dish) => changeCart({ dish_id: dish.dish_id });
            return (
              <article key={d.dish_id} className="card dishcard">
                <div className="dishtop">
                  <div><h3 className="dish"><VegMark type={d.veg_type} />{one ? d.name : baseName(d.name)}</h3>
                    {one && <span className="money big">{rupees(d.price)}</span>}
                    <p className="meta">{vegLabel(d.veg_type)} · {one ? facts(d) : `${options.length} options`}</p></div>
                  <span className="thumb" style={{ "--tint": cuisineOf(r.cuisine).tint }}><DishPicture name={d.name} /></span>
                </div>
                <AllergenRow dish={d} excluded={excluded} />
                {!one && <ul className="options">{options.map((o) => (
                  <li key={o.dish_id}>
                    <div><b className="money">{rupees(o.price)}</b> <span>{sizeOf(o.name)}</span><p className="fine">{facts(o)}</p></div>
                    {r.orderable && <button className={inCart(o) ? "btn primary small" : "btn add small"} aria-label={`Add ${o.name}, ${rupees(o.price)}`} disabled={changing} onClick={() => add(o)}>{inCart(o) ? `Add (${inCart(o)})` : "Add"}</button>}
                  </li>))}</ul>}
                {one && r.orderable && <button className={inCart(d) ? "btn primary" : "btn add"} disabled={changing} onClick={() => add(d)}>{inCart(d) ? `Add another (${inCart(d)} in cart)` : "Add to cart"}</button>}
              </article>
            );
          })}
        </div>
        {not.length > 0 && <>
          <h2>Excluded by your preferences ({not.length})</h2>
          <div className="dishes">
            {[...new Map(not.map((d) => [`${baseName(d.name)}|${d.blocked_reason}`, d])).values()].map((d) => (
              <article key={d.dish_id} className="card dishcard off">
                <h3 className="dish"><VegMark type={d.veg_type} />{baseName(d.name)}</h3>
                <p className="reason">{baseName(d.name)} {words(d.blocked_reason).replace(/ \((egg|nonveg)\)$/, "")}</p>
              </article>
            ))}
          </div></>}
      </div>
    </main>
  );
}

// ---------------------------------------------------------------- Preferences and sign-in

const blank = { diet: "veg", city: "Bengaluru", budget: "500", address: "", allergens: [], other: "" };
const toForm = (p) => ({ diet: p.diet, city: p.city, budget: p.budget ?? "", address: p.address, allergens: p.allergens.filter(tracked), other: p.allergens.filter((a) => !tracked(a)).join(", ") });
function toProfile(f) {
  // "Central <city>" is what the server fills in, so an untouched one must follow the city.
  const address = CITIES.some((c) => f.address.trim() === `Central ${c}`) ? "" : f.address.trim();
  return {
    diet: f.diet, city: f.city, budget: f.budget === "" ? null : Number(f.budget), address: address || null,
    allergens: [...f.allergens, ...f.other.split(",").map((s) => s.trim()).filter(Boolean)],
  };
}

function ProfileFields({ form, set }) {
  const field = (key) => ({ value: form[key], onChange: (e) => set({ ...form, [key]: e.target.value }) });
  return (
    <>
      <fieldset><legend>Dietary preference</legend>
        <div className="diets">
          {Object.entries(DIETS).map(([key, label]) => (
            <label key={key} className={`pick ${form.diet === key ? "on" : ""}`}>
              <input type="radio" name="diet" checked={form.diet === key} onChange={() => set({ ...form, diet: key })} />
              <VegMark type={{ eggetarian: "egg", nonveg: "nonveg" }[key] ?? "veg"} />{label}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset><legend>Allergens to exclude</legend>
        <AllergenPicker options={ALLERGENS} value={form.allergens} onChange={(allergens) => set({ ...form, allergens })} />
        <label className="field">Anything else to avoid<input {...field("other")} placeholder="For example fish, sesame" maxLength={200} />
          <small>The menu data does not track these, so we can only check dish names. Orders then need a second yes.</small></label>
      </fieldset>
      <div className="three">
        <label className="field">City<select {...field("city")}>{CITIES.map((c) => <option key={c}>{c}</option>)}</select></label>
        <label className="field">Delivery address (optional)<input {...field("address")} placeholder={`Central ${form.city}`} maxLength={300} />
          <small>Shown on your order. Delivery time is estimated from the city centre.</small></label>
        <label className="field">Budget in ₹ (optional)<input {...field("budget")} type="number" min="0" max="1000000" step="1" />
          <small>Orders over this need a second yes. A limit you type in chat is strict.</small></label>
      </div>
    </>
  );
}

export function PreferencesPage() {
  const { profile, saveProfile, cart, signOut } = useStore();
  const [form, setForm] = useState(null);
  const [state, setState] = useState({});
  useEffect(() => { if (profile) setForm(toForm(profile)); }, [profile]);
  if (!form) return <main className="page narrow"><h1>Preferences</h1><p className="meta">Loading…</p></main>;
  const heard = cart ? without(cart.allergens_excluded, profile.allergens) : [];

  async function save(e) {
    e.preventDefault();
    setState({ busy: true });
    try {
      await saveProfile(toProfile(form));
      setState({ saved: true });
    } catch (err) {
      setState({ error: friendly(err.data, err.message) });
    }
    window.scrollTo({ top: 0 });
  }
  return (
    <main className="page narrow">
      <h1>Preferences</h1>
      <p className="lead">Genie applies these to every search, cart and order preview.</p>
      {state.saved && <Notice kind="ok" title="Preferences saved.">Any open order preview is now out of date.</Notice>}
      {state.error && <Notice kind="error" title="Not saved.">{state.error}</Notice>}
      {heard.length > 0 && (
        <Notice kind="warn" title={`Mentioned in chat: ${heard.map(words).join(", ")}.`}>Still applied to your orders. For your safety, an allergy you mention in chat cannot be switched off here.</Notice>
      )}
      <form className="card form" onSubmit={save}>
        <ProfileFields form={form} set={(f) => { setForm(f); setState({}); }} />
        <div className="between foot"><span className="meta">Saving makes any open preview out of date.</span>
          <button className="btn primary" disabled={state.busy}>{state.busy ? "Saving…" : "Save preferences"}</button></div>
      </form>
      <div className="between"><span className="meta">Signed in on this browser.</span><button className="btn" onClick={() => signOut()}>Log out</button></div>
    </main>
  );
}

const remember = (name) => { try { name ? localStorage.setItem(NAME_KEY, name) : localStorage.removeItem(NAME_KEY); } catch { /* private window */ } };

export function Welcome({ api, onToken, expired }) {
  const [mode, setMode] = useState(expired ? "login" : "demo");
  const [form, setForm] = useState(blank);
  const [login, setLogin] = useState({ email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    const [path, body] = {
      demo: ["/api/eval/token", toProfile(form)],
      signup: ["/api/auth/signup", { ...login, profile: toProfile(form) }],
      login: ["/api/auth/login", login],
    }[mode];
    try {
      const { token } = await api(path, { method: "POST", body });
      remember(mode === "demo" ? "" : nameFrom(login.email));
      onToken(token);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }
  const field = (key) => ({ value: login[key], required: true, onChange: (e) => setLogin({ ...login, [key]: e.target.value }) });
  // One click to a working account with everyday settings. They can be changed on the Preferences screen.
  async function instant() {
    setError("");
    setBusy(true);
    try {
      remember("");
      onToken((await api("/api/eval/token", { method: "POST", body: { diet: "nonveg", allergens: [], city: "Bengaluru", budget: 500 } })).token);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }
  return (
    <main className="welcome">
      <aside className="intro">
        <span className="brand"><span className="avatar"><Icon name="spark" /></span>Twiggy Genie</span>
        <div><h1>Say what you’re craving. Genie sorts dinner.</h1><p>Nothing is ever ordered until you say yes.</p></div>
        <Feast />
      </aside>
      <section className="start"><div className="form">
        <h2>Get started</h2>
        {expired && <Notice kind="warn" title="Your session ended.">Log in again, or start a new demo.</Notice>}
        <button type="button" className="btn orange full" disabled={busy} onClick={instant}>Try Genie instantly<Icon name="right" size={18} /></button>
        <p className="hint">No sign-up: Bengaluru, everything on the menu, ₹500 budget. Or set your own below.</p>
        <p className="fine">Hosted on Render’s free tier: after a restart or a quiet spell, the first request can take about 60 seconds.</p>
        <div className="tabs" role="group" aria-label="How to start">
          {[["demo", "Try a demo"], ["signup", "Sign up"], ["login", "Log in"]].map(([key, label]) => (
            <button key={key} type="button" aria-pressed={mode === key} onClick={() => { setMode(key); setError(""); }}>{label}</button>
          ))}
        </div>
        <p className="hint">Demo accounts can order at any hour. Signed-up accounts follow restaurant opening hours.</p>
        <form onSubmit={submit}>
          {mode !== "demo" && (
            <div className="two">
              <label className="field">Email<input type="email" autoComplete="email" {...field("email")} /></label>
              <label className="field">Password<input type="password" minLength={8} autoComplete={mode === "login" ? "current-password" : "new-password"} {...field("password")} />
                {mode === "signup" && <small>At least 8 characters.</small>}</label>
            </div>
          )}
          {mode === "signup" && <ProfileFields form={form} set={setForm} />}
          {mode === "demo" && (
            <details className="customise">
              <summary>Choose your diet, city, budget and allergies</summary>
              <ProfileFields form={form} set={setForm} />
            </details>
          )}
          {error && <Notice kind="error">{error}</Notice>}
          <button className="btn primary full" disabled={busy}>{busy ? "One moment…" : { demo: `Start demo in ${form.city}`, signup: "Create account", login: "Log in" }[mode]}<Icon name="right" size={18} /></button>
        </form>
        <p className="fine"><a href="#/credits">Photo credits</a></p>
      </div></section>
    </main>
  );
}

// ---------------------------------------------------------------- Connect

export function ConnectPage() {
  const { token } = useStore();
  const url = `${location.origin}/mcp`;
  const local = ["localhost", "127.0.0.1"].includes(location.hostname);
  return (
    <main className="page narrow">
      <h1>Connect your AI</h1>
      <p className="lead">Use Twiggy Genie from Claude, Cursor or any other MCP client, with your saved preferences.</p>
      <Notice kind="warn" title="Anyone with this token can order as you." />
      <section className="card">
        <div className="field"><span>MCP server URL</span><div className="copyrow"><code>{url}</code><Copy value={url} label="Copy URL" /></div></div>
        <div className="field"><span>Your access token</span><div className="copyrow"><code>{token.slice(0, 4)}••••••••••••{token.slice(-4)}</code><Copy value={token} label="Copy token" /></div></div>
        {local && <p className="fine">This address works only for apps on this computer. claude.ai needs a public address.</p>}
      </section>
      <div className="two">
        <section className="card"><h2>Set it up</h2>
          <ol className="howto">
            <li>Open the MCP or connector settings of your assistant.</li>
            <li>Add the server URL above (Streamable HTTP).</li>
            <li>Add a request header named <code>Authorization</code> with the value <code>Bearer</code>, a space, then your token.</li>
          </ol></section>
        <section className="card"><h2>What it can do</h2>
          <div className="chips">{["Search restaurants", "View a menu", "Update the cart", "View the cart", "Preview an order", "Place an order", "Track an order", "Cancel an order"].map((t) => <span key={t} className="tag">{t}</span>)}</div>
          <p className="fine">Placing an order always needs a fresh preview first. Your diet and allergen rules apply here too.</p></section>
      </div>
    </main>
  );
}
