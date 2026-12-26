import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import Credits from "./Credits.jsx";
import Genie from "./Genie.jsx";
import { GroupHome, GroupRoom, GuestGroup } from "./Group.jsx";
import { friendly, itemCount, rupees, words } from "./lib.js";
import { CartPage, ConnectPage, MenuPage, OrdersPage, PreferencesPage, Welcome } from "./pages.jsx";
import { Store } from "./store.js";
import { Dialog, Icon } from "./ui.jsx";
import { useChat } from "./useChat.js";

const KEY = "genie-token";
const SHORT_DIETS = { veg: "Veg", jain: "Jain", eggetarian: "Egg", nonveg: "Non-veg" }; // the header has little room
const stored = () => { try { return localStorage.getItem(KEY); } catch { return null; } };
const store = (value) => { try { value ? localStorage.setItem(KEY, value) : localStorage.removeItem(KEY); } catch { /* private window */ } };

const go = (to, replace) => (replace ? history.replaceState(null, "", `#/${to}`) : (location.hash = `#/${to}`));
const path = () => location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
function useRoute() {
  const [route, setRoute] = useState(path);
  useEffect(() => {
    const change = () => { setRoute(path()); window.scrollTo({ top: 0 }); };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  return route;
}

export default function App() {
  const [token, setToken] = useState(stored);
  const [expired, setExpired] = useState(false);
  const [page, id] = useRoute();
  const signIn = (value) => { store(value); setExpired(false); go(""); setToken(value); };
  const signOut = useCallback((ended = false) => {
    // Also end the token on the server. If the session had already ended there is nothing to end.
    if (!ended && token) api("/api/auth/logout", { token, method: "POST" }).catch(() => {});
    store(null);
    try { sessionStorage.clear(); localStorage.removeItem("genie-name"); } catch { /* private window */ }
    setExpired(ended);
    setToken(null);
  }, [token]);
  if (!token && page === "credits") return <Credits />;
  // A friend with a group link needs no account.
  if (!token && page === "group" && id) return <GuestGroup key={id} code={id} expired={expired} />;
  if (!token) return <Welcome api={api} onToken={signIn} expired={expired} />;
  return <Shell key={token} token={token} signOut={signOut} />;
}

function Shell({ token, signOut }) {
  const [page, id] = useRoute();
  const [profile, setProfile] = useState(null);
  const [cart, setCart] = useState(null);
  const [orders, setOrders] = useState(null);
  const [cuisines, setCuisines] = useState([]);
  const [places, setPlaces] = useState(null); // the restaurants shown on the home screen
  const [opensAt, setOpensAt] = useState(null); // set while everything is closed
  const [changing, setChanging] = useState(false);
  const [toast, setToast] = useState(null);
  const [replacing, setReplacing] = useState(null);

  // Counts changes to the cart or profile. A preview made at an older count is out of date.
  // It starts at the clock so that a preview restored after a reload always asks for a new review.
  const count = useRef(Date.now());
  const [rev, setRev] = useState(count.current);
  const bump = useCallback(() => { count.current += 1; setRev(count.current); }, []);

  const call = useCallback(async (url, options) => {
    try {
      return await api(url, { token, ...options });
    } catch (err) {
      if (err.status === 401) signOut(true);
      throw err;
    }
  }, [token, signOut]);

  const refreshCart = useCallback(() => call("/api/cart").then(setCart).catch(() => {}), [call]);
  const refreshOrders = useCallback(() => call("/api/orders").then(setOrders).catch(() => setOrders((o) => o ?? [])), [call]);
  const updateOrder = useCallback((order) => setOrders((list) => {
    const rest = (list ?? []).filter((o) => o.order_id !== order.order_id);
    return [...rest, order].sort((a, b) => b.placed_at.localeCompare(a.placed_at));
  }), []);
  useEffect(() => { call("/api/profile").then(setProfile).catch(() => {}); refreshCart(); refreshOrders(); }, []);
  // Which cuisines this user can really order: used for suggestions, so none of them leads nowhere.
  useEffect(() => {
    if (profile) call("/api/restaurants?limit=20").then((s) => {
      setPlaces(s.restaurants);
      setCuisines([...new Set(s.restaurants.map((r) => r.cuisine))]);
      setOpensAt(s.opens_at);
    }).catch(() => setPlaces((p) => p ?? []));
  }, [profile]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 6000);
    return () => clearTimeout(timer);
  }, [toast]);

  // Names, prices, cuisines and allergens never change while the app runs, so one lookup per restaurant is enough.
  const menus = useRef({});
  const menuOf = useCallback((restaurant) => (menus.current[restaurant] ??= call(`/api/restaurants/${restaurant}/menu`)
    .then((m) => ({ restaurant: m.restaurant, dishes: Object.fromEntries(m.dishes.map((d) => [d.dish_id, d])) }))
    .catch((err) => { delete menus.current[restaurant]; throw err; })), [call]);

  const chat = useChat({
    token, rev: count,
    onCart: (c) => { setCart(c); bump(); },
    onOrder: (order) => { updateOrder(order); refreshCart(); },
    onSettled: () => { refreshCart(); refreshOrders(); },
    onExpired: () => signOut(true),
  });

  async function changeCart(body) {
    if (chat.busy) return setToast({ kind: "error", text: "Genie is working on your cart. Try again when it is done." });
    setChanging(true);
    try {
      setCart(await call("/api/cart/items", { method: "POST", body }));
      bump();
      if (!body.set_quantity) setToast({ kind: "ok", text: body.replace_dish_id ? "Swapped. Review your order when you are ready." : "Added to your cart." });
      return true;
    } catch (err) {
      if (err.data?.error === "different_restaurant") setReplacing(body);
      else setToast({ kind: "error", text: friendly(err.data, err.message) });
    } finally {
      setChanging(false);
    }
  }
  async function emptyCart() {
    if (chat.busy) return;
    setChanging(true);
    try { setCart(await call("/api/cart", { method: "DELETE" })); bump(); } catch (err) { setToast({ kind: "error", text: friendly(err.data, err.message) }); }
    setChanging(false);
  }
  async function newChat() {
    try {
      await call("/api/chat", { method: "DELETE" });
      chat.clear();
      bump();
      refreshCart();
    } catch (err) { setToast({ kind: "error", text: friendly(err.data, err.message) }); }
  }
  async function saveProfile(body) {
    setProfile(await call("/api/profile", { method: "PUT", body }));
    bump();
    refreshCart();
  }
  function placed(order) {
    updateOrder(order);
    bump();
    refreshCart();
    go(`orders/${order.order_id}`);
  }

  const value = {
    token, profile, cart, orders, cuisines, places, opensAt, chat, changing, call, go, menuOf, signOut,
    changeCart, emptyCart, newChat, saveProfile, placed, refreshCart, refreshOrders, updateOrder,
    rev, revNow: () => count.current,
  };
  const items = itemCount(cart);
  const links = [["", "Genie", "spark"], ["group", "Group", "people"], ["orders", "Orders", "receipt"], ["preferences", "Preferences", "sliders"], ["connect", "Connect", "hub"]];
  const here = { cart: "", menu: "" }[page] ?? page;
  const nav = (withIcon) => links.map(([to, label, icon]) => (
    <a key={to} href={`#/${to}`} aria-current={here === to ? "page" : undefined}>{withIcon && <Icon name={icon} />}{label}</a>
  ));
  return (
    <Store.Provider value={value}>
      <header className="topbar"><div>
        <a className="brand" href="#/"><span className="avatar"><Icon name="spark" /></span><span><span className="first">Twiggy </span>Genie</span></a>
        <nav aria-label="Main">{nav(false)}</nav>
        <span className="right">
          {profile && <a className="pill where" href="#/preferences" aria-label="Your preferences"><Icon name="pin" size={16} />{profile.city}
            <span className="diet">• {SHORT_DIETS[profile.diet]}</span>
            {profile.allergens.length > 0 && <span className="more">• {profile.allergens.slice(0, 2).map((a) => `No ${words(a)}`).join(" • ")}{profile.allergens.length > 2 && ` +${profile.allergens.length - 2}`}</span>}</a>}
          <a className="pill" href="#/cart" aria-label={`Cart, ${items} ${items === 1 ? "item" : "items"}`}><Icon name="bag" size={18} /><b className="count">{items}</b></a>
        </span>
      </div></header>
      {page === "cart" ? <CartPage review={id === "review"} /> : page === "orders" ? <OrdersPage id={id} /> : page === "menu" && id ? <MenuPage id={id} />
        : page === "group" ? (id ? <GroupRoom key={id} code={id} token={token} onPlaced={updateOrder} /> : <GroupHome />)
        : page === "preferences" ? <PreferencesPage /> : page === "connect" ? <ConnectPage /> : page === "credits" ? <Credits /> : <Genie />}
      {here === "" && page !== "cart" && items > 0 && (
        <div className={page === "menu" || !chat.turns.length ? "cartbar wide" : "cartbar"}><div><b>{items} {items === 1 ? "item" : "items"} • {rupees(cart.total)}</b><span className="fine">Nothing is ordered yet</span></div>
          <a className="btn orange" href="#/cart">View cart</a></div>
      )}
      <nav className="bottom" aria-label="Main, mobile">{nav(true)}</nav>
      {toast && <div className={`toast ${toast.kind}`} role="status">{toast.text}</div>}
      {replacing && (
        <Dialog title={`Your cart has items from ${cart?.restaurant_name ?? "another restaurant"}. Start a new cart?`} confirm="Replace cart" cancel="Keep current cart"
          onCancel={() => setReplacing(null)} onConfirm={() => { const body = replacing; setReplacing(null); changeCart({ ...body, replace_cart: true }); }}>
          One order comes from one restaurant, so replacing it removes what is there now.
        </Dialog>
      )}
    </Store.Provider>
  );
}
