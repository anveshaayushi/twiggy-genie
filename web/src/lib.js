// Words and small rules shared by every screen.

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
export const ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"];
export const DIETS = { veg: "Vegetarian", jain: "Jain", eggetarian: "Eggetarian", nonveg: "Non-vegetarian" };
export const VEG_TYPES = { veg: "Vegetarian", egg: "Contains egg", nonveg: "Non-vegetarian" };
export const STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
export const STATUS = {
  PLACED: "Placed", ACCEPTED: "Accepted", PREPARING: "Preparing", OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered", CANCELLED: "Cancelled",
};

export const rupees = (n) => `₹${Number(n).toLocaleString("en-IN")}`;
/** Server sentences write "₹3272"; the screens write "₹3,272". */
export const amounts = (text) => text.replace(/₹(\d+)/g, (_, n) => rupees(n));
export const words = (label) => label.replaceAll("_", " ");
export const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
export const tracked = (allergen) => ALLERGENS.includes(allergen);
export const clock = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
export const shortId = (id) => `#${id.slice(-6).toUpperCase()}`;
export const without = (list, other) => list.filter((x) => !other.includes(x));
export const itemCount = (cart) => cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;

// Server messages are partly written for AI clients ("pass replace_cart=true"). Say the same thing to a person.
const MESSAGES = {
  different_restaurant: "Your cart has items from another restaurant. One order comes from one restaurant.",
  confirmation_expired: "This preview expired. Review your order again to continue.",
  cart_changed: "Your cart changed since the preview. Review your order again.",
  invalid_confirmation: "That preview is no longer valid. Review your order again.",
  confirmation_already_used: "This order was already placed. You can see it in Orders.",
  extra_confirmation_required: "This order needs a second yes.",
  tool_error: "That step did not work.",
};
export function friendly(data, fallback = "Something went wrong. Please try again.") {
  if (!data) return fallback;
  return MESSAGES[data.error] ?? amounts(data.message || fallback).replace("limit the user stated", "limit you set");
}

/** A sweetness cap (0 to 3, see app/taste.py), in words. */
export const SWEET_LIMITS = ["no sugar", "no sweets", "not too sweet", "any sweetness"];

/** The filters of a search, in words. */
export function filters(args) {
  return [
    args.cuisine, args.dish && `“${args.dish}”`, args.name && `restaurant “${args.name}”`,
    args.diet && DIETS[args.diet], args.min_spice != null && `spice ${args.min_spice} or more`,
    args.max_spice != null && `spice ${args.max_spice} or less`,
    args.max_sweet != null && SWEET_LIMITS[args.max_sweet], args.min_tangy > 0 && "tangy",
    args.max_tangy != null && "not too tangy",
    args.max_price && `up to ${rupees(args.max_price)} a dish`, args.max_eta_minutes && `within ${args.max_eta_minutes} min`,
    args.min_rating && `restaurant rating ${args.min_rating}+`,
    // A model may send one name instead of a list. The step is still shown, so this must not throw.
    ...[].concat(args.exclude_allergens ?? []).map((a) => `no ${words(String(a))}`),
  ].filter(Boolean);
}
