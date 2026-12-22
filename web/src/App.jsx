import { useEffect, useState } from "react";
import { api } from "./api.js";
import Auth from "./Auth.jsx";
import Chat from "./Chat.jsx";
import Side from "./Side.jsx";

const KEY = "genie-token";
const stored = () => { try { return localStorage.getItem(KEY); } catch { return null; } };
const store = (value) => { try { value ? localStorage.setItem(KEY, value) : localStorage.removeItem(KEY); } catch { /* private window */ } };

export default function App() {
  const [token, setToken] = useState(stored);
  const [profile, setProfile] = useState(null);
  const [version, setVersion] = useState(0); // bump to reload the cart
  const [order, setOrder] = useState(null);

  function signIn(value) {
    store(value);
    setProfile(null);
    setOrder(null);
    setToken(value);
  }

  useEffect(() => {
    if (!token) return;
    api("/api/profile", { token }).then(setProfile).catch((err) => err.status === 401 && signIn(null));
    api("/api/orders", { token }).then((list) => setOrder(list[0] ?? null)).catch(() => {});
  }, [token]);

  if (!token) return <Auth onToken={signIn} />;
  return (
    <div className="layout">
      <header>Twiggy Genie</header>
      <Chat key={token} token={token} onChange={() => setVersion((v) => v + 1)} onOrder={setOrder} />
      <Side token={token} version={version} order={order} profile={profile} onLogout={() => signIn(null)} />
    </div>
  );
}
