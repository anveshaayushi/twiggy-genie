import { useState } from "react";
import { CUISINES, CuisinePicture, RestaurantPicture, cuisineOf } from "./food.jsx";
import { useStore } from "./store.js";
import { Icon } from "./ui.jsx";

const FILTERS = [
  ["top", "Rating 4.3+", (r) => r.rating >= 4.3],
  ["fast", "Under 35 minutes", (r) => r.eta_minutes != null && r.eta_minutes <= 35],
  ["cheap", "Lower prices", (r) => r.price_band === 1],
];
const SORTS = {
  rating: ["Top rated", (a, b) => b.rating - a.rating],
  time: ["Fastest delivery", (a, b) => (a.eta_minutes ?? 999) - (b.eta_minutes ?? 999)],
};

export function Place({ r }) {
  return (
    <a className={r.orderable ? "place" : "place off"} href={`#/menu/${r.restaurant_id}`}>
      <span className="plate" style={{ "--tint": cuisineOf(r.cuisine).tint }}>
        <RestaurantPicture restaurant={r} />
        {r.eta_minutes != null && <span className="eta">{r.eta_minutes} min</span>}
      </span>
      <span className="placename"><b>{r.name}</b><span className="score"><Icon name="star" size={13} />{r.rating}</span></span>
      <span className="meta">{r.cuisine} · <span aria-label={`price level ${r.price_band} of 3`}>{"₹".repeat(r.price_band)}</span></span>
      {!r.orderable && <span className="reason">{r.unavailable_reason}</span>}
    </a>
  );
}

/** The restaurants this user can order from, straight from the menu data: no chat needed. */
export function Browse() {
  const { places, profile } = useStore();
  const [cuisine, setCuisine] = useState("");
  const [on, setOn] = useState([]);
  const [sort, setSort] = useState("rating");
  if (!places) return <section className="wrap band" aria-busy="true"><div className="places">{[0, 1, 2, 3].map((n) => <span key={n} className="ghost" />)}</div></section>;
  const there = Object.keys(CUISINES).filter((c) => places.some((r) => r.cuisine === c));
  const shown = places
    .filter((r) => (!cuisine || r.cuisine === cuisine) && FILTERS.every(([key, , keeps]) => !on.includes(key) || keeps(r)))
    .sort((a, b) => b.orderable - a.orderable || SORTS[sort][1](a, b));
  return (
    <>
      {there.length > 0 && (
        <section className="wrap band" aria-labelledby="mind">
          <h2 id="mind">What’s on your mind?</h2>
          <div className="rail-x">
            {there.map((c) => (
              <button key={c} className="bite" aria-pressed={cuisine === c} onClick={() => setCuisine(cuisine === c ? "" : c)}>
                <span style={{ "--tint": CUISINES[c].tint }}><CuisinePicture cuisine={c} /></span>{c}
              </button>
            ))}
          </div>
        </section>
      )}
      <section className="wrap band" aria-labelledby="near">
        <h2 id="near">{cuisine || "Restaurants"}{profile ? ` in ${profile.city}` : ""}</h2>
        <div className="filters">
          {FILTERS.map(([key, label]) => (
            <button key={key} className="btn small" aria-pressed={on.includes(key)}
              onClick={() => setOn(on.includes(key) ? on.filter((k) => k !== key) : [...on, key])}>{label}</button>
          ))}
          <label className="sort">Sort by
            <select value={sort} onChange={(e) => setSort(e.target.value)}>{Object.entries(SORTS).map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}</select>
          </label>
        </div>
        {shown.length ? <div className="places">{shown.map((r) => <Place key={r.restaurant_id} r={r} />)}</div>
          : <p className="meta">Nothing matches these filters. <button className="link" onClick={() => { setOn([]); setCuisine(""); }}>Show all</button></p>}
      </section>
    </>
  );
}
