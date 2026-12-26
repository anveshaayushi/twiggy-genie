import { useEffect, useRef, useState } from "react";
import { CartCard, PreviewCard, SecondYes } from "./Order.jsx";
import { DIETS, STAGES, STATUS, SWEET_LIMITS, capital, filters, friendly, itemCount, rupees, shortId, tracked, without, words } from "./lib.js";
import { HEADINGS, useLive } from "./pages.jsx";
import { useMenu, useStore } from "./store.js";
import { canListen, listen, quiet } from "./voice.js";
import { Browse } from "./Browse.jsx";
import { Art, Feast, cuisineOf, dishArt } from "./food.jsx";
import { AllergenRow, CuisineArt, Disclaimer, Icon, Notice, VegMark, vegLabel } from "./ui.jsx";

const FAILED_ON_PURPOSE = "extra_confirmation_required";

/** One tool call in plain words: [title, detail]. */
function describe({ name, args, ok, result }, city) {
  const said = ok === false ? friendly(result) : null;
  if (name === "search_restaurants") {
    const used = filters(args);
    const places = result?.restaurants?.length ?? 0;
    const dishes = (result?.restaurants ?? []).reduce((n, r) => n + r.matching_dishes, 0);
    const found = !result ? "" : places ? `${dishes} matching ${dishes === 1 ? "dish" : "dishes"} at ${places} ${places === 1 ? "restaurant" : "restaurants"}.` : "Nothing matched.";
    return [`Searching ${city} restaurants`, said ?? `${used.length ? `Looked for: ${used.join(", ")}.` : "No filters beyond your preferences."} ${found}`];
  }
  if (name === "get_menu") return [`Reading ${result?.restaurant?.name ? `the ${result.restaurant.name} menu` : "a menu"}`, said ?? "Checked which dishes fit your preferences."];
  if (name === "add_to_cart") {
    const item = result?.items?.find((i) => i.dish_id === args.dish_id?.trim().toUpperCase());
    if (ok === false) return ["Not added to your cart", said];
    if (!ok) return ["Updating your cart", ""];
    if (!item) return ["Removed a dish from your cart", `Cart total ${rupees(result.total)}.`];
    const title = args.replace_dish_id ? `Swapped to ${item.name}` : args.set_quantity ? `Set ${item.name} to ${item.quantity}` : `Added ${item.name} to your cart`;
    return [title, `${item.quantity} × ${item.name} from ${result.restaurant_name}. Cart total ${rupees(result.total)}.`];
  }
  if (name === "view_cart") return ["Checking your cart", said ?? (result ? `Total ${rupees(result.total)}.` : "")];
  if (name === "preview_order") return ["Preparing your preview", said ?? "Checked every dish, limit and the restaurant again."];
  if (name === "place_order") {
    if (result?.error === FAILED_ON_PURPOSE) return ["Waiting for a second yes", "Nothing was ordered."];
    return [ok ? "Order placed" : ok === false ? "Order not placed" : "Placing your order", said ?? ""];
  }
  if (name === "track_order") return ["Checking your order", said ?? (result ? `${shortId(result.order_id)}: ${STATUS[result.status]}.` : "")];
  if (name === "cancel_order") return ["Cancelling your order", said ?? (result ? `${shortId(result.order_id)}: ${STATUS[result.status]}.` : "")];
  return [capital(words(name)), said ?? ""];
}

function Steps({ steps }) {
  const { profile } = useStore();
  if (!steps.length) return null;
  return (
    <div className="steps">
      {steps.map((step, n) => {
        const [title, detail] = describe(step, profile?.city ?? "nearby");
        // A slip Genie recovered from on its own is not bad news.
        const retried = step.ok === false && steps.slice(n + 1).some((s) => s.name === step.name && s.ok);
        const state = retried ? "retried" : step.ok === undefined ? "running" : step.ok ? "done" : step.result?.error === FAILED_ON_PURPOSE ? "wait" : "failed";
        return (
          <details key={n} className={state}>
            <summary>
              {state === "running" ? <i className="pulse" /> : <Icon name={state === "done" ? "check" : state === "wait" || retried ? "info" : "close"} size={16} />}
              <span>{title} <code>{step.name}</code></span>
              <small>{{ running: "Working", done: "Done", wait: "Your turn", failed: "Could not do this", retried: "Tried again" }[state]}</small>
            </summary>
            {detail && <p>{detail}</p>}
            <pre>{`${step.name} ${JSON.stringify(step.args)}\n→ ${step.result ? JSON.stringify(step.result, null, 1) : "running"}`}</pre>
          </details>
        );
      })}
    </div>
  );
}

function Pick({ dish, restaurant, cart, search }) {
  const { profile } = useStore();
  const menu = useMenu(cart.restaurant_id);
  const cuisine = restaurant?.cuisine ?? menu?.restaurant.cuisine;
  const line = cart.items.find((i) => i.dish_id === dish.dish_id);
  const why = [
    profile && cart.diet_applied !== "nonveg" && (cart.diet_applied === "jain" ? "Marked Jain-friendly" : `Fits ${DIETS[cart.diet_applied].toLowerCase()}`),
    search?.cuisine && cuisine,
    search?.min_spice > 0 && `Spice ${dish.spice_level} of 5`,
    search?.min_tangy > 0 && `Tangy ${dish.tangy_level} of 3`,
    cart.max_total != null && `${rupees(cart.total)}, within your ${rupees(cart.max_total)} limit`,
    cart.max_eta_minutes != null && `About ${cart.eta_minutes} min, within ${cart.max_eta_minutes}`,
    ...cart.allergens_excluded.filter((a) => tracked(a)).map((a) => `${capital(words(a))} not listed`),
  ].filter(Boolean);
  return (
    <article className="pickcard">
      <CuisineArt cuisine={cuisine} />
      <div>
        <div className="between">
          <div>
            <span className="eyebrow">Genie’s pick</span>
            <h3>{dish.name}</h3>
            <a href={`#/menu/${cart.restaurant_id}`}>{cart.restaurant_name}</a>
          </div>
          <span className="money big">{rupees(line?.unit_price ?? dish.price)}</span>
        </div>
        <p className="meta facts">
          <span className="dish"><VegMark type={dish.veg_type} />{vegLabel(dish.veg_type)}</span>
          <span>Dish rating {dish.rating}</span><span>Spice {dish.spice_level} of 5</span><span>About {cart.eta_minutes} min</span>
        </p>
        <AllergenRow dish={dish} excluded={cart.allergens_excluded} />
        {why.length > 0 && <div className="why"><b>Why it matches</b><ul>{why.map((w) => <li key={w}>{w}</li>)}</ul></div>}
        <Disclaimer />
      </div>
    </article>
  );
}

function Matches({ search, picked, live }) {
  const { cart, changeCart, changing } = useStore();
  const seen = new Set(picked ? [picked.name] : []);
  // The best dish of each restaurant, without repeating a dish name while there are others.
  const best = search.restaurants.map((r) => ({ r, d: r.dishes.find((d) => !seen.has(d.name)) ?? r.dishes[0] })).filter(({ d }) => d && d.dish_id !== picked?.dish_id);
  const list = best.slice(0, 4);
  if (!list.length) return null;
  const inCart = (id) => cart?.items.some((i) => i.dish_id === id);
  // Swap Genie's pick, or the only dish in the cart. With more dishes it is not clear which to replace, so add.
  const swap = picked && inCart(picked.dish_id) ? picked.dish_id : cart?.items.length === 1 ? cart.items[0].dish_id : null;
  return (
    <div className="matches">
      <h4>{picked ? "Other matches" : "What I found"}</h4>
      <div className="grid2">
        {list.map(({ r, d }) => (
          <article key={d.dish_id} className="match">
            <span className="thumb" style={{ "--tint": cuisineOf(r.cuisine).tint }}><Art name={dishArt(d.name)} /></span>
            <div>
              <span className="dish"><VegMark type={d.veg_type} />{d.name}</span>
              <p className="fine"><a href={`#/menu/${r.restaurant_id}`}>{r.name}</a> • rated {d.rating} • from {r.eta_minutes} min</p>
              <p className="fine">{vegLabel(d.veg_type)} • spice {d.spice_level} of 5 • {d.allergens.length ? `Lists: ${d.allergens.map(words).join(", ")}` : "No tracked allergens listed"}</p>
            </div>
            <div className="side">
              <span className="money">{rupees(d.price)}</span>
              {live && inCart(d.dish_id) && <span className="tag green">In cart</span>}
              {live && !inCart(d.dish_id) && (
                <button className="btn small" disabled={changing} onClick={() => changeCart(swap ? { dish_id: d.dish_id, replace_dish_id: swap } : { dish_id: d.dish_id })}>
                  {swap ? "Swap" : "Add"}
                </button>
              )}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

/** Genie sometimes writes **bold**. Everything else stays plain text. */
const rich = (text) => text.trim().split(/\*\*(.+?)\*\*/g).map((part, n) => (n % 2 ? <b key={n}>{part}</b> : part));

function Turn({ turn, index, turns, busy }) {
  const { rev, chat, go } = useStore();
  const isLast = index === turns.length - 1;
  const next = turns[index + 1];
  const live = isLast && !busy;
  const search = turn.steps.findLast((s) => s.name === "search_restaurants" && s.ok);
  const added = turn.steps.findLast((s) => s.name === "add_to_cart" && s.ok);
  // Details of the added dish come from any search or menu in this turn.
  const addedId = added?.args.dish_id?.trim().toUpperCase();
  const seen = turn.steps.flatMap((s) => (s.ok && s.name === "search_restaurants" ? s.result.restaurants.flatMap((r) => r.dishes) : s.ok && s.name === "get_menu" ? s.result.dishes : []));
  const picked = added && added.result.items.some((i) => i.dish_id === addedId) ? seen.find((d) => d.dish_id === addedId) : null;
  const restaurant = search?.result.restaurants.find((r) => r.restaurant_id === added?.result.restaurant_id);
  const asksOpenly = live && !turn.preview && !turn.error && /[?？]/.test(turn.text) && (!search || !filters(search.args).length);

  let status = "replaced";
  if (turn.preview) {
    if (next?.order) status = "placed";
    else if (next?.second) status = "second";
    else if (next && !next.done && next.you.toLowerCase() === "yes") status = "placing";
    else if (isLast) status = turn.preview.rev === rev ? "ready" : "stale";
  }
  const before = turns[index - 1];

  return (
    <>
      <div className="you"><p>{turn.you}</p></div>
      <div className="genie">
        <span className="avatar"><Icon name="spark" size={18} /></span>
        <div className="blocks">
          <Steps steps={turn.steps} />
          {turn.text.trim() && <p className="say">{rich(turn.text)}</p>}
          {picked && <Pick dish={picked} restaurant={restaurant} cart={added.result} search={search?.args} />}
          {search && !turn.order && turn.done && <Matches search={search.result} picked={picked} live={live} />}
          {asksOpenly && <QuickReplies />}
          {turn.preview && (
            <PreviewCard preview={turn.preview} status={status} onYes={() => chat.send("yes")} onNo={() => chat.send("no")} onReview={() => go("cart/review")} />
          )}
          {turn.second && (
            <SecondYes reasons={turn.second.reasons ?? []} preview={before?.preview} live={live && turn.second.rev === rev}
              placing={Boolean(next && !next.done && next.you.toLowerCase() === "yes")} onYes={() => chat.send("yes")} onNo={() => chat.send("no")} />
          )}
          {turn.refused && (
            <Notice kind="warn" title="Not placed." action={live && <button className="btn small" onClick={() => go("cart/review")}>Review order</button>}>{friendly(turn.refused)}</Notice>
          )}
          {turn.order && <Placed order={turn.order} latest={!turns.slice(index + 1).some((t) => t.order)} />}
          {turn.error && (
            <Notice kind="error" title="Genie could not finish." action={live && <button className="btn small" onClick={() => chat.send(turn.you)}>Try again</button>}>{turn.error}</Notice>
          )}
          {!turn.done && <Waiting turn={turn} />}
        </div>
      </div>
    </>
  );
}

/** The order Genie placed, kept up to date in the conversation: the server pushes each change.
    Only the newest order keeps a connection open, so a long chat does not hold many. */
function Placed({ order, latest }) {
  const { orders } = useStore();
  const now = orders?.find((o) => o.order_id === order.order_id) ?? order;
  const lost = useLive(latest ? now : null);
  const at = STAGES.indexOf(now.status);
  return (
    <Notice kind={now.status === "CANCELLED" ? "warn" : "ok"}
      title={now.status === "PLACED" ? "Order placed." : `${HEADINGS[now.status](now)}.`}
      action={(
        <>
          {latest && now.status !== "CANCELLED" && (
            <ol className="stages" aria-live="polite">
              {STAGES.map((s, n) => (
                <li key={s} className={n < at ? "past" : n === at ? "past now" : ""} aria-current={n === at ? "step" : undefined}><i />{STATUS[s]}</li>
              ))}
            </ol>
          )}
          {lost && <span className="fine">Live updates paused. Reconnecting… </span>}
          <a className="btn small" href={`#/orders/${now.order_id}`}>Track order</a>
        </>
      )}>
      {now.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")} from {now.restaurant_name}, {rupees(now.total)}.
    </Notice>
  );
}

function Waiting({ turn }) {
  if (turn.steps.at(-1)?.ok === undefined && turn.steps.length) return null; // the running step already shows it
  return (
    <div className="waiting" role="status">
      <i className="pulse" />
      <div><b>{turn.steps.length ? "Deciding what to do next" : "Reading your request"}</b><span>This usually takes a few seconds.</span></div>
    </div>
  );
}

function QuickReplies() {
  const { cuisines, chat } = useStore();
  if (!cuisines.length) return null;
  return <div className="chips">{cuisines.map((c) => <button key={c} className="btn small" onClick={() => chat.send(c)}>{c}</button>)}</div>;
}

function mode(turns, busy, rev) {
  const turn = turns.at(-1);
  if (busy) {
    const step = turn?.steps.at(-1);
    if (step && step.ok === undefined) {
      return { add_to_cart: "Updating your cart", preview_order: "Preparing your preview", place_order: "Placing your order", search_restaurants: "Searching", get_menu: "Reading a menu" }[step.name] ?? "Working";
    }
    return "Thinking";
  }
  if (turn?.second?.rev === rev) return "Waiting for your second yes";
  if (turn?.preview?.rev === rev) return "Waiting for your yes";
  return "Ready";
}

function Limits() {
  const { profile, cart } = useStore();
  if (!profile) return null;
  const heard = cart ? without(cart.allergens_excluded, profile.allergens) : [];
  const order = cart ? [
    cart.diet_applied !== profile.diet && DIETS[cart.diet_applied],
    cart.max_total != null && `Up to ${rupees(cart.max_total)}`,
    cart.max_eta_minutes != null && `Within ${cart.max_eta_minutes} min`,
    cart.max_sweet != null && capital(SWEET_LIMITS[cart.max_sweet]),
    ...heard.map((a) => `No ${words(a)}`),
  ].filter(Boolean) : [];
  return (
    <div className="limits">
      <div className="chips">
        <span className="fine">From your profile</span>
        <span className="tag line">{DIETS[profile.diet]}</span>
        {profile.allergens.map((a) => <span key={a} className="tag line">No {words(a)}</span>)}
        {profile.budget != null && <span className="tag line mono">Budget {rupees(profile.budget)}</span>}
      </div>
      {order.length > 0 && (
        <div className="chips">
          <span className="fine navy">This order</span>
          {order.map((x) => <span key={x} className="tag line navy">{x}</span>)}
          <span className="fine">Tell Genie to change a price or time limit.</span>
        </div>
      )}
    </div>
  );
}

function Composer({ big }) {
  const { chat } = useStore();
  const [text, setText] = useState("");
  const [listening, setListening] = useState(false);
  const [problem, setProblem] = useState("");
  const dictated = useRef(false);
  const stop = useRef(null);
  useEffect(() => () => stop.current?.(), []);
  const hush = () => { stop.current?.(); stop.current = null; setListening(false); };
  // Spoken words only fill the box. The user reads them and presses Send, so a misheard "yes" orders nothing.
  const talk = () => {
    if (listening) return hush();
    quiet();
    setProblem("");
    const mine = () => stop.current === abort;
    const abort = listen({
      onText: (heard) => { if (mine()) { dictated.current = true; setText(heard.slice(0, 1000)); } },
      onError: (why) => mine() && setProblem(why),
      onEnd: () => mine() && setListening(false),
    });
    stop.current = abort;
    setListening(true);
  };
  const submit = (e) => {
    e?.preventDefault();
    if (chat.busy || !text.trim()) return;
    hush();
    chat.send(text, { voice: dictated.current });
    dictated.current = false;
    setText("");
  };
  const box = {
    value: text, maxLength: 1000, "aria-label": "Message Genie",
    onChange: (e) => { if (!e.target.value) dictated.current = false; setText(e.target.value); },
  };
  const mic = canListen && (
    <button type="button" className={listening ? "mic on" : "mic"} onClick={talk} disabled={chat.busy}
      aria-pressed={listening} aria-label={listening ? "Stop listening" : "Speak your order"} title={listening ? "Stop listening" : "Speak your order"}>
      <Icon name="mic" />
    </button>
  );
  const craving = useCraving();
  const note = (listening || problem) && <p className="fine voicenote" role="status">{problem || "Listening. Check the words, then send."}</p>;
  if (big) {
    return (
      <form className="hero-box" onSubmit={submit}>
        <div><Icon name="spark" size={24} />
          <textarea {...box} rows="2" autoFocus placeholder={craving}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e); }} />
        </div>
        {note}
        <div className="between"><span className="fine">Nothing is ordered until you say yes.</span>
          <span className="pair">{mic}<button className="btn primary" disabled={!text.trim()}>Ask Genie <Icon name="right" size={18} /></button></span></div>
      </form>
    );
  }
  return (
    <form className="composer" onSubmit={submit}>
      {note}
      <input {...box} disabled={chat.busy} placeholder={chat.busy ? "Genie is working…" : "Tell Genie what to change or ask for"} />
      {mic}
      <button className="send" aria-label="Send" disabled={chat.busy || !text.trim()}><Icon name="up" /></button>
    </form>
  );
}

/** A popup offering what this user orders most. It only fills the cart and opens the review page. */
function Usual() {
  const { call, cart, changeCart, go } = useStore();
  const [usual, setUsual] = useState(null);
  const [closed, setClosed] = useState(() => { try { return sessionStorage.getItem("genie-usual-closed") === "yes"; } catch { return false; } });
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    if (!closed) call("/api/usual").then((list) => setUsual(list[0] ?? null)).catch(() => {});
  }, []);
  if (closed || !usual || !cart || itemCount(cart) > 0 && !adding) return null;
  const close = () => {
    try { sessionStorage.setItem("genie-usual-closed", "yes"); } catch { /* private window */ }
    setClosed(true);
  };
  const add = async () => {
    setAdding(true);
    for (const item of usual.items) {
      if (!(await changeCart({ dish_id: item.dish_id, quantity: item.quantity }))) return setAdding(false); // a message says why
    }
    go("cart/review");
  };
  const often = usual.times_ordered > 1;
  return (
    <aside className="usual" aria-label="Order suggestion">
      <button className="shut" onClick={close} aria-label="Close suggestion"><Icon name="close" size={16} /></button>
      <span className="eyebrow">{often ? `Ordered ${usual.times_ordered} times` : "Ordered last time"}</span>
      <h3>{often ? "Your usual" : "Again"} from {usual.restaurant_name}?</h3>
      <p>{usual.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</p>
      <p className="fine">{rupees(usual.total)} • about {usual.eta_minutes} min</p>
      <span className="pair">
        <button className="btn primary small" disabled={adding} onClick={add}>Add to cart</button>
        <button className="btn small" onClick={close}>Not now</button>
      </span>
      <p className="fine">Nothing is ordered until you confirm.</p>
    </aside>
  );
}

/** Example requests that take turns in the empty ask box. */
const CRAVINGS = ["Something spicy under ₹300 in 30 minutes", "Paneer for two, not too oily", "Kuch meetha under ₹150", "A light dinner that arrives fast"];

function useCraving() {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const timer = setInterval(() => setN((i) => (i + 1) % CRAVINGS.length), 3500);
    return () => clearInterval(timer);
  }, []);
  return CRAVINGS[n];
}

function Home() {
  const { profile, cuisines, opensAt, chat } = useStore();
  const ideas = ["Something spicy under ₹300 in 45 minutes",
    cuisines.includes("North Indian") ? "Chole bhature for two" : "Biryani for two",
    cuisines.includes("Desserts") ? "A dessert under ₹150" : "Something light and healthy"];
  return (
    <main className="home">
      <section className="hero">
        <div className="wrap">
          <div className="pitch">
            <h1>What are you craving{profile ? ` in ${profile.city}` : ""}?</h1>
            <p className="sub">Say it or type it. Genie finds the dish, fills your cart, and orders only after your yes.</p>
            <Composer big />
            <div className="ideas chips">{ideas.map((i) => <button key={i} className="btn small" onClick={() => chat.send(i)}>{i}</button>)}</div>
            {profile && (
              <div className="yours chips">
                <span>Your settings:</span>
                <span className="tag">{DIETS[profile.diet]}</span>
                {profile.allergens.map((a) => <span key={a} className="tag">No {words(a)}</span>)}
                {profile.budget != null && <span className="tag">Budget {rupees(profile.budget)}</span>}
                <span className="tag">{profile.address}</span>
                <a href="#/preferences">Edit</a>
              </div>
            )}
          </div>
          <Feast />
        </div>
      </section>
      {opensAt && profile && (
        <div className="wrap band"><Notice kind="warn" title={`Restaurants in ${profile.city} are closed right now`}>
          Ordering starts again at {opensAt} IST.
        </Notice></div>
      )}
      <Browse />
      <section className="wrap band">
        <div className="together">
          <div>
            <h2>Ordering with friends?</h2>
            <p>Share one link. Everyone adds their own food, with their own allergies checked.</p>
            <a className="btn orange" href="#/group">Start a group order<Icon name="right" size={18} /></a>
          </div>
          <span aria-hidden="true"><Art name="pizza" /><Art name="cupcake" /><Art name="drink" /></span>
        </div>
      </section>
      <Usual />
    </main>
  );
}

export default function Genie() {
  const { chat, rev, newChat } = useStore();
  const { turns, busy } = chat;
  const pinned = useRef(true);
  useEffect(() => {
    const onScroll = () => { pinned.current = window.innerHeight + window.scrollY > document.body.scrollHeight - 160; };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  // A new message always scrolls down; later updates only if the reader has not scrolled away.
  useEffect(() => { pinned.current = true; }, [turns.length]);
  useEffect(() => {
    if (pinned.current && turns.length) window.scrollTo({ top: document.body.scrollHeight });
  }, [turns]);

  if (!turns.length) return <Home />;
  const now = mode(turns, busy, rev);
  return (
    <main className="page split">
      <section className="talk">
        <div className="bar">
          <span className="mode" role="status"><i className={busy ? "pulse" : now.startsWith("Waiting") ? "dot orange" : "dot"} />{now}</span>
          <span className="pair">
            {chat.aloud && <button className="btn small" onClick={chat.mute}>Stop voice</button>}
            <button className="btn small" disabled={busy} onClick={newChat}><Icon name="plus" size={16} />New chat</button>
          </span>
        </div>
        <Limits />
        <div className="thread">
          {turns.map((turn, n) => <Turn key={n} turn={turn} index={n} turns={turns} busy={busy} />)}
        </div>
        <Composer />
      </section>
      <aside className="rail"><CartCard /></aside>
    </main>
  );
}
