import { useState } from "react";
import { api } from "./api.js";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"];

export default function Auth({ onToken }) {
  const [mode, setMode] = useState("demo");
  const [form, setForm] = useState({
    email: "", password: "", diet: "veg", city: "Bengaluru", budget: 500, address: "", allergens: [],
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const toggle = (a) =>
    setForm({
      ...form,
      allergens: form.allergens.includes(a) ? form.allergens.filter((x) => x !== a) : [...form.allergens, a],
    });

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    const { email, password, diet, city, budget, address, allergens } = form;
    const profile = { diet, city, allergens, budget: budget === "" ? null : Number(budget), address: address || null };
    const request = {
      demo: ["/api/eval/token", profile],
      signup: ["/api/auth/signup", { email, password, profile }],
      login: ["/api/auth/login", { email, password }],
    }[mode];
    try {
      onToken((await api(request[0], { method: "POST", body: request[1] })).token);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <h1>Twiggy Genie</h1>
      <p className="muted">Tell Genie what you feel like eating.</p>
      <div className="tabs">
        {[["demo", "Try a demo"], ["signup", "Sign up"], ["login", "Log in"]].map(([key, label]) => (
          <button key={key} type="button" className={mode === key ? "on" : ""} onClick={() => setMode(key)}>
            {label}
          </button>
        ))}
      </div>
      <form onSubmit={submit}>
        {mode !== "demo" && (
          <>
            <label>Email<input type="email" required value={form.email} onChange={set("email")} /></label>
            <label>Password<input type="password" required minLength={8} value={form.password} onChange={set("password")} /></label>
          </>
        )}
        {mode !== "login" && (
          <>
            <div className="row">
              <label>City<select value={form.city} onChange={set("city")}>{CITIES.map((c) => <option key={c}>{c}</option>)}</select></label>
              <label>Diet
                <select value={form.diet} onChange={set("diet")}>
                  <option value="veg">Vegetarian</option>
                  <option value="jain">Jain</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="nonveg">Non-vegetarian</option>
                </select>
              </label>
              <label>Budget (₹)<input type="number" min="0" value={form.budget} onChange={set("budget")} /></label>
            </div>
            <label>Address (optional)<input value={form.address} onChange={set("address")} /></label>
            <fieldset>
              <legend>Allergies</legend>
              {ALLERGENS.map((a) => (
                <label key={a} className="chip">
                  <input type="checkbox" checked={form.allergens.includes(a)} onChange={() => toggle(a)} />
                  {a.replace("_", " ")}
                </label>
              ))}
            </fieldset>
          </>
        )}
        {mode === "demo" && <p className="muted small">Demo accounts can order at any hour. Signed-up accounts follow restaurant opening hours.</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{mode === "login" ? "Log in" : mode === "signup" ? "Create account" : "Start demo"}</button>
      </form>
    </main>
  );
}
