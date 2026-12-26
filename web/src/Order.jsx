// The order preview, the second yes, and the cart: used by both the conversation and the cart page.
import { DIETS, SWEET_LIMITS, amounts, clock, itemCount, rupees, words } from "./lib.js";
import { useExpired, useMenu, useStore } from "./store.js";
import { AllergenRow, Disclaimer, Icon, Notice, VegMark, vegLabel } from "./ui.jsx";

const applied = (cart) => [DIETS[cart.diet_applied], ...cart.allergens_excluded.map((a) => `No ${words(a)}`)].join(" • ");

/** "Within your ₹500 budget, ₹128 left": shown whenever the order fits. Going over is spelled out separately. */
function budgetCheck({ budget, total, cart }) {
  const limits = [budget, cart.max_total].filter((x) => x != null);
  const cap = Math.min(...limits);
  return limits.length && total <= cap ? `Budget check: within your ${rupees(cap)} budget, ${rupees(cap - total)} left.` : null;
}

export function Summary({ preview }) {
  const { cart } = preview;
  const menu = useMenu(cart.restaurant_id);
  const budget = budgetCheck(preview);
  return (
    <>
      {preview.notes?.map((note) => <Notice key={note} kind="warn">{amounts(note)}</Notice>)}
      <ul className="lines">
        {cart.items.map((i) => {
          const dish = menu?.dishes[i.dish_id];
          return (
            <li key={i.dish_id}>
              <div>
                <span className="dish">{dish && <VegMark type={dish.veg_type} />}{i.quantity} × {i.name}</span>
                {dish && <AllergenRow dish={dish} excluded={cart.allergens_excluded} />}
              </div>
              <span className="money">{rupees(i.line_total)}</span>
            </li>
          );
        })}
        <li className="total"><span>Total</span><span className="money big">{rupees(preview.total)}</span></li>
      </ul>
      {budget && <p className="fine">{budget}</p>}
      <p className="meta">{preview.delivery_address} • about {cart.eta_minutes} min • {applied(cart)}</p>
      <Disclaimer />
    </>
  );
}

/** status: ready | placing | stale | second | placed | replaced */
export function PreviewCard({ preview, status, onYes, onNo, onReview }) {
  const expired = useExpired(status === "ready" ? preview.expires_at : null);
  if (status === "replaced") {
    return (
      <div className="collapsed">
        <span>{preview.cart.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")} • {rupees(preview.total)}</span>
        <span className="tag">Not ordered</span>
      </div>
    );
  }
  const ready = status === "ready" && !expired;
  return (
    <section className={`preview ${ready || status === "placing" ? "" : "dim"}`} aria-label="Order preview">
      <div className="between">
        <div><span className="eyebrow">Order preview • locked summary</span><h3>{preview.cart.restaurant_name}</h3></div>
        {ready && <span className="tag mono">Valid until {clock(preview.expires_at)}</span>}
        {status === "second" && <span className="tag amber">Needs a second yes</span>}
        {status === "placed" && <span className="tag green">Placed</span>}
      </div>
      <Summary preview={preview} />
      {ready && preview.requires_extra_confirmation && (
        <Notice kind="warn" title="You will be asked once more">{amounts(preview.extra_confirmation_reasons.join(" "))}</Notice>
      )}
      {status === "stale" && <Notice kind="warn" title="Your cart or preferences changed.">Review the order again before placing it.</Notice>}
      {expired && <Notice kind="warn" title="This preview expired.">Review the order again to continue.</Notice>}
      {(status === "stale" || expired) && <button className="btn primary" onClick={onReview}>Review order again</button>}
      {(ready || status === "placing") && (
        <div className="actions">
          <button className="btn primary grow" disabled={!ready} onClick={onYes}>
            {status === "placing" ? "Placing your order…" : `Yes, place order • ${rupees(preview.total)}`}
          </button>
          <button className="btn" disabled={!ready} onClick={onNo}>Keep editing</button>
        </div>
      )}
    </section>
  );
}

/** The server refused the first yes on purpose. A normal step, not an error. */
export function SecondYes({ reasons, preview, live, placing, onYes, onNo }) {
  return (
    <section className="second" aria-label="Second confirmation">
      <div className="secondhead">
        <Icon name="warn" size={24} />
        <div>
          <span className="eyebrow">Second confirmation</span>
          <h3>One more check. Not placed yet.</h3>
          <ul>{reasons.map((r) => <li key={r}>{amounts(r)}</li>)}</ul>
        </div>
      </div>
      {preview && <div className="secondbody"><h3>{preview.cart.restaurant_name}</h3><Summary preview={preview} /></div>}
      {(live || placing) && (
        <div className="actions">
          <button className="btn primary grow" disabled={placing} onClick={onYes}>
            {placing ? "Placing your order…" : `Yes, place it anyway${preview ? ` • ${rupees(preview.total)}` : ""}`}
          </button>
          <button className="btn" disabled={placing} onClick={onNo}>Keep editing</button>
        </div>
      )}
    </section>
  );
}

export function CartCard({ onReview, reviewing }) {
  const { cart, profile, changeCart, emptyCart, go, changing } = useStore();
  const menu = useMenu(cart?.restaurant_id);
  if (!cart) return <section className="card"><p className="meta">Loading your cart…</p></section>;
  if (!cart.items.length) {
    return (
      <section className="card empty">
        <span className="round"><Icon name="bag" /></span>
        <h2>Your cart is empty</h2>
        <p className="meta">Ask Genie for a craving, and it will fill this for you.</p>
      </section>
    );
  }
  const set = (item, quantity) => changeCart({ dish_id: item.dish_id, quantity, set_quantity: true });
  return (
    <section className="card cart" aria-label="Cart">
      <div className="between">
        <div>
          <span className="eyebrow orange">Cart • {itemCount(cart)} {itemCount(cart) === 1 ? "item" : "items"}</span>
          <h2><a href={`#/menu/${cart.restaurant_id}`}>{cart.restaurant_name}</a></h2>
        </div>
        <span className="mono meta">about {cart.eta_minutes} min</span>
      </div>
      <ul className="lines">
        {cart.items.map((i) => {
          const dish = menu?.dishes[i.dish_id];
          return (
            <li key={i.dish_id} className="stack">
              <div className="between">
                <span className="dish">{dish && <VegMark type={dish.veg_type} />}{i.name}</span>
                <span className="money">{rupees(i.line_total)}</span>
              </div>
              {dish && <p className="fine">{vegLabel(dish.veg_type)} • spice {dish.spice_level} of 5 • {rupees(i.unit_price)} each</p>}
              <AllergenRow dish={dish} excluded={cart.allergens_excluded} />
              <div className="between">
                <span className="stepper">
                  <button aria-label={`One less ${i.name}`} disabled={changing || i.quantity <= 1} onClick={() => set(i, i.quantity - 1)}><Icon name="minus" size={16} /></button>
                  <b aria-live="polite">{i.quantity}</b>
                  <button aria-label={`One more ${i.name}`} disabled={changing || i.quantity >= 50} onClick={() => set(i, i.quantity + 1)}><Icon name="plus" size={16} /></button>
                </span>
                <button className="link red" disabled={changing} onClick={() => set(i, 0)}>Remove</button>
              </div>
            </li>
          );
        })}
        <li className="total"><span>Dish total</span><span className="money big">{rupees(cart.total)}</span></li>
      </ul>
      {(cart.max_total != null || cart.max_eta_minutes != null || cart.max_sweet != null
        || cart.diet_applied !== profile?.diet) && (
        <p className="fine">
          Limits on this order: {[
            cart.max_total != null && `up to ${rupees(cart.max_total)}`,
            cart.max_eta_minutes != null && `within ${cart.max_eta_minutes} min`,
            cart.max_sweet != null && SWEET_LIMITS[cart.max_sweet],
            profile && cart.diet_applied !== profile.diet && DIETS[cart.diet_applied],
          ].filter(Boolean).join(", ")}
        </p>
      )}
      {cart.warnings.length > 0 && <Notice kind="warn" title="Check before you order">{amounts(cart.warnings.join(" "))}</Notice>}
      <button className="btn orange" disabled={changing || reviewing} onClick={onReview ?? (() => go("cart/review"))}>
        {reviewing ? "Checking your order…" : "Review order"}
      </button>
      <div className="between">
        <span className="fine">Nothing is ordered yet.</span>
        <button className="link" disabled={changing} onClick={emptyCart}>Empty cart and limits</button>
      </div>
    </section>
  );
}
