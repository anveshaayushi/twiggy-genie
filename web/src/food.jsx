// Decorative food artwork (Microsoft Fluent Emoji, MIT: see img/food/LICENSE). The dataset has no dish
// photos, so this is picked from the dish or cuisine name and is never presented as the actual dish.
const FILES = import.meta.glob("./img/food/*.webp", { eager: true, query: "?url", import: "default" });
const url = (name) => FILES[`./img/food/${name}.webp`];

export function Art({ name, className = "" }) {
  return <img className={className} src={url(name)} alt="" width="256" height="256" loading="lazy" draggable="false" />;
}

export const CUISINES = {
  "North Indian": { art: ["flatbread", "pan", "pot"], tint: "#ffe2c4" },
  "South Indian": { art: ["pancake", "donut", "rice"], tint: "#dcefce" },
  "Street Food": { art: ["pita", "wrap", "burger"], tint: "#ffd8d3" },
  Chinese: { art: ["noodles", "momo", "takeout"], tint: "#ffd9de" },
  Biryani: { art: ["curry", "chicken", "rice"], tint: "#fde9b4" },
  Healthy: { art: ["salad", "sandwich", "bento"], tint: "#d3efe0" },
  Seafood: { art: ["crab", "prawn", "fish"], tint: "#d5e8fb" },
  Desserts: { art: ["icecream", "cake", "cupcake"], tint: "#f7dcef" },
};
const OTHER = { art: ["pot"], tint: "#e1e1f2" };
export const cuisineOf = (cuisine) => CUISINES[cuisine] ?? OTHER;

/** One of the cuisine's pictures, the same one every time for the same restaurant. */
export function restaurantArt(restaurant) {
  const { art } = cuisineOf(restaurant.cuisine);
  // FNV-1a. A plain sum of the characters gave every restaurant in a city the same picture.
  const n = [...String(restaurant.restaurant_id)].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0, 2166136261);
  return art[(n >>> 7) % art.length];
}

const DISHES = [
  [/dosa/, "pancake"], [/idli|sambar/, "pot"], [/vada pav|dabeli|burger/, "burger"], [/vada/, "donut"], [/biryani/, "curry"],
  [/salad|sprouts/, "salad"], [/rice|upma/, "rice"], [/paratha|bhature|naan|roti/, "flatbread"], [/noodle/, "noodles"],
  [/manchurian|pani puri|jamun|ladoo/, "balls"], [/bhel|chaat/, "pita"], [/roll|wrap/, "wrap"], [/crab/, "crab"], [/fish/, "fish"],
  [/prawn/, "prawn"], [/thali/, "bento"], [/brownie|chocolate/, "chocolate"], [/chikki/, "cookie"],
  [/custard|rasmalai|kheer|halwa/, "custard"], [/chicken/, "chicken"], [/rogan|mutton/, "meat"], [/paneer/, "pan"],
  [/dal|khichdi|bhaji/, "pot"],
];
export const dishArt = (name) => DISHES.find(([pattern]) => pattern.test(name.toLowerCase()))?.[1] ?? "pot";

/** Food drifting around a plate. Pure decoration. */
export function Feast() {
  return (
    <div className="feast" aria-hidden="true">
      <span className="disc" />
      {["curry", "noodles", "pancake", "burger", "icecream", "momo", "chilli"].map((name, n) => <Art key={name} name={name} className={`f f${n}`} />)}
    </div>
  );
}
