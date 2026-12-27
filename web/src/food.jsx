// Food pictures. The dataset has no dish photos, so these show the kind of dish, never a restaurant's own plate:
// openly licensed photos where we have one (img/photos, credited on the Photo credits page), else artwork from
// Microsoft Fluent Emoji (MIT: see img/food/LICENSE).
const PHOTOS = import.meta.glob("./img/photos/*.webp", { eager: true, query: "?url", import: "default" });
/** "Veg Thali (Coastal)" -> "veg-thali": sizes and styles of a dish share one photo. */
const slug = (name) => name.replace(/\s*\([^)]*\)/g, "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-");
export const dishPhoto = (name) => PHOTOS[`./img/photos/${slug(name)}.webp`];
const photo = (src, className = "") => <img className={`photo ${className}`} src={src} alt="" loading="lazy" draggable="false" />;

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

// Dishes that stand for each cuisine on restaurant cards.
const COVERS = {
  "North Indian": ["butter-chicken", "paneer-butter-masala", "dal-makhani", "chole-bhature", "aloo-paratha", "rogan-josh", "kadai-paneer",
    "butter-chicken-2", "chole-bhature-2", "aloo-paratha-2"],
  "South Indian": ["masala-dosa", "idli-sambar", "medu-vada", "mysore-masala-dosa", "lemon-rice", "rava-upma"],
  "Street Food": ["pani-puri", "pav-bhaji", "bhel-puri", "vada-pav", "dabeli", "chicken-kathi-roll", "dabeli-2"],
  Chinese: ["veg-hakka-noodles", "veg-manchurian", "chilli-paneer", "kung-pao-chicken", "schezwan-fried-rice", "chilli-paneer-2"],
  Biryani: ["hyderabadi-chicken-biryani", "mutton-biryani", "egg-biryani", "paneer-biryani", "veg-dum-biryani"],
  Healthy: ["quinoa-salad", "sprouts-chaat", "grilled-chicken-bowl", "millet-khichdi", "paneer-tikka-salad"],
  Seafood: ["prawn-curry", "fish-fry", "crab-masala", "veg-thali"],
  Desserts: ["gulab-jamun", "rasmalai", "chocolate-brownie", "fruit-custard", "peanut-chikki", "chocolate-brownie-2"],
};
const covers = (cuisine) => (COVERS[cuisine] ?? []).map(dishPhoto).filter(Boolean);

// FNV-1a. A plain sum of the characters gave every restaurant in a city the same picture.
const hash = (id) => [...String(id)].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0, 2166136261) >>> 7;

/** One of the cuisine's pictures, the same one every time for the same restaurant. */
export function RestaurantPicture({ restaurant }) {
  const photos = covers(restaurant.cuisine);
  if (photos.length) return photo(photos[hash(restaurant.restaurant_id) % photos.length]);
  const { art } = cuisineOf(restaurant.cuisine);
  return <Art name={art[hash(restaurant.restaurant_id) % art.length]} />;
}

export function CuisinePicture({ cuisine }) {
  const [first] = covers(cuisine);
  return first ? photo(first) : <Art name={cuisineOf(cuisine).art[0]} />;
}

const DISHES = [
  [/dosa/, "pancake"], [/idli|sambar/, "pot"], [/vada pav|dabeli|burger/, "burger"], [/vada/, "donut"], [/biryani/, "curry"],
  [/salad|sprouts/, "salad"], [/rice|upma/, "rice"], [/paratha|bhature|naan|roti/, "flatbread"], [/noodle/, "noodles"],
  [/manchurian|pani puri|jamun|ladoo/, "balls"], [/bhel|chaat/, "pita"], [/roll|wrap/, "wrap"], [/crab/, "crab"], [/fish/, "fish"],
  [/prawn/, "prawn"], [/thali/, "bento"], [/brownie|chocolate/, "chocolate"], [/chikki/, "cookie"],
  [/custard|rasmalai|kheer|halwa/, "custard"], [/chicken/, "chicken"], [/rogan|mutton/, "meat"], [/paneer/, "pan"],
  [/dal|khichdi|bhaji/, "pot"],
];
const dishArt = (name) => DISHES.find(([pattern]) => pattern.test(name.toLowerCase()))?.[1] ?? "pot";

export function DishPicture({ name }) {
  const src = dishPhoto(name);
  return src ? photo(src) : <Art name={dishArt(name)} />;
}

const FEAST = [
  ["curry", "hyderabadi-chicken-biryani"], ["noodles", "veg-hakka-noodles"], ["pancake", "masala-dosa"], ["burger", "vada-pav"],
  ["icecream", "gulab-jamun"], ["momo", "veg-manchurian"], ["chilli", "paneer-butter-masala"],
];

/** Food drifting around a plate. Pure decoration. */
export function Feast() {
  return (
    <div className="feast" aria-hidden="true">
      <span className="disc" />
      {FEAST.map(([art, dish], n) => (dishPhoto(dish)
        ? <img key={art} className={`f f${n} round`} src={dishPhoto(dish)} alt="" draggable="false" />
        : <Art key={art} name={art} className={`f f${n}`} />))}
    </div>
  );
}
