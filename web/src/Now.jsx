// What to eat right now: the time, the weather and past orders, scored by the server without any AI.
import { useEffect, useState } from "react";
import { AddButton, DishCard } from "./Genie.jsx";
import { DIETS, rupees, words } from "./lib.js";
import { useStore } from "./store.js";

export const NAME_KEY = "genie-name";
/** "anvesha.ayushi22@…" -> "Anvesha". Nothing if the address does not start with a name. */
export const nameFrom = (email) => {
  const first = email.split("@")[0].match(/^[a-z]{3,}/i)?.[0] ?? "";
  return first && first[0].toUpperCase() + first.slice(1).toLowerCase();
};
const savedName = () => { try { return localStorage.getItem(NAME_KEY); } catch { return null; } };

export function ForNow() {
  const { call, profile, rev } = useStore();
  const [now, setNow] = useState(null);
  useEffect(() => {
    if (!profile) return;
    let stale = false;
    const show = (data) => { if (!stale) setNow(data); };
    (async () => {
      const first = await call("/api/recommendations");
      show(first);
      if (!first.weather_url) return;
      // The server could not get the weather, so ask from here. Only the city centre is sent, never your location.
      const { current: sky } = await (await fetch(first.weather_url, { signal: AbortSignal.timeout(4000) })).json();
      const reading = new URLSearchParams({ temp_c: sky.temperature_2m, weather_code: sky.weather_code, precipitation: sky.precipitation ?? 0 });
      show(await call(`/api/recommendations?${reading}`));
    })().catch(() => {}); // the page works without it
    return () => { stale = true; };
  }, [profile, rev]);
  if (!now?.picks.length) return null;
  const name = savedName();
  const facts = [
    now.city,
    now.weather && `${now.weather.temp_c}°C, ${now.weather.condition}`,
    DIETS[now.diet_applied],
    ...now.allergens_excluded.map((a) => `No ${words(a)}`),
    now.budget != null && `up to ${rupees(now.budget)}`,
  ].filter(Boolean);
  return (
    <section className="wrap band fornow" aria-label="Suggestions for right now">
      <h2>{now.greeting}{name ? `, ${name}` : ""}.</h2>
      <p className="meta">{facts.join(" · ")}</p>
      {now.favourite_cuisine && (
        <p className="fine">Shaped by your {now.past_orders} past {now.past_orders === 1 ? "order" : "orders"}, mostly {now.favourite_cuisine}.</p>
      )}
      <div className="picks">
        {now.picks.map((p) => (
          <DishCard key={p.dish.dish_id} dish={p.dish} restaurantId={p.restaurant_id} restaurantName={p.restaurant_name}
            cuisine={p.cuisine} note={p.reasons.join(" · ")} action={<AddButton dishId={p.dish.dish_id} swappable={false} />} />
        ))}
      </div>
      {now.weather && <p className="fine">Weather data by <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo.com</a>.</p>}
    </section>
  );
}
