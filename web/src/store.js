import { createContext, useContext, useEffect, useState } from "react";

/** Everything the screens share: who is signed in, the cart, orders, and the actions on them. See App.jsx. */
export const Store = createContext(null);
export const useStore = () => useContext(Store);

/** Restaurant details and dishes by id. Carts and orders carry only names and prices, so look the rest up. */
export function useMenu(restaurantId) {
  const { menuOf } = useStore();
  const [menu, setMenu] = useState(null);
  useEffect(() => {
    let live = true;
    setMenu(null);
    if (restaurantId) menuOf(restaurantId).then((m) => live && setMenu(m)).catch(() => {});
    return () => { live = false; };
  }, [restaurantId]);
  return menu;
}

/** True once the moment has passed; re-renders exactly then. */
export function useExpired(iso) {
  const [, tick] = useState(0);
  const left = iso ? new Date(iso) - Date.now() : 1;
  useEffect(() => {
    if (!iso || left <= 0) return;
    const timer = setTimeout(() => tick((n) => n + 1), left + 250);
    return () => clearTimeout(timer);
  }, [iso]);
  return left <= 0;
}
