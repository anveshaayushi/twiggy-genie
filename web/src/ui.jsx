import { useEffect, useRef, useState } from "react";
import north from "./img/north_indian.webp";
import south from "./img/south_indian.webp";
import street from "./img/street_food.webp";
import { VEG_TYPES, capital, tracked, words } from "./lib.js";

const PATHS = {
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20a6 6 0 0 1 12 0M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.5a6 6 0 0 1 3 5.5",
  spark: "M12 3l1.9 5.6L19.5 10.5 13.9 12.4 12 18l-1.9-5.6L4.5 10.5l5.6-1.9zM19 16v4M17 18h4",
  right: "M5 12h14M13 6l6 6-6 6",
  left: "M19 12H5M11 6l-6 6 6 6",
  up: "M12 19V5M6 11l6-6 6 6",
  bag: "M5 8h14l-1 12H6zM9 8a3 3 0 0 1 6 0",
  pin: "M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11zM12 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6",
  sliders: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  hub: "M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5",
  plus: "M12 5v14M5 12h14",
  mic: "M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zM5 11a7 7 0 0 0 14 0M12 18v3",
  minus: "M5 12h14",
  check: "M5 12.5l4.5 4.5L19 7.5",
  close: "M6 6l12 12M18 6L6 18",
  warn: "M12 4l9 16H3zM12 10v4M12 17v.5",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8v.5",
  key: "M8 15a4 4 0 1 1 3.5-6H21v3h-2v3h-3v-3h-4.5A4 4 0 0 1 8 15z",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
};
export function Icon({ name, size = 20 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

/** The mark printed on Indian food packs. Always shown next to its name, never colour alone. */
export function VegMark({ type }) {
  return <span className={`vegmark ${type}`} aria-hidden="true"><i /></span>;
}

export const vegLabel = (type) => VEG_TYPES[type] ?? type;

const PICTURES = { "North Indian": north, "South Indian": south, "Street Food": street };
const INK = { stroke: "#3b2a1e", strokeWidth: 1.4, strokeLinejoin: "round" };
const DRAWN = {
  Chinese: (
    <>
      <path d="M95 120h130a65 50 0 0 1-130 0z" fill="#1e40af" {...INK} />
      <path d="M100 118c5-34 25-10 32-30s26 8 34-6 22 14 30 6 20 14 24 30z" fill="#e9b45c" {...INK} />
      <path d="M118 112c12-16 22 4 34-10M160 110c10-14 24 2 36-8" fill="none" {...INK} />
      <circle cx="140" cy="94" r="8" fill="#9c4400" {...INK} /><circle cx="182" cy="96" r="8" fill="#9c4400" {...INK} />
      <path d="M210 40l-34 58M224 46l-38 56" {...INK} strokeWidth="4" />
    </>
  ),
  Healthy: (
    <>
      <circle cx="160" cy="112" r="66" fill="#1e40af" {...INK} /><circle cx="160" cy="112" r="50" fill="#fffdf6" {...INK} />
      <path d="M160 112V62a50 50 0 0 1 43 75z" fill="#7a9a4a" {...INK} />
      <path d="M160 112l43 25a50 50 0 0 1-86 0z" fill="#e9b45c" {...INK} />
      <circle cx="136" cy="92" r="9" fill="#c8442b" {...INK} /><circle cx="145" cy="112" r="7" fill="#c8442b" {...INK} />
    </>
  ),
  Seafood: (
    <>
      <ellipse cx="160" cy="118" rx="92" ry="52" fill="#1e40af" {...INK} /><ellipse cx="160" cy="116" rx="76" ry="40" fill="#d9772b" {...INK} />
      <path d="M100 114c24-32 66-32 92 0l24-16v34l-24-16c-26 30-68 30-92-2z" fill="#f3e3c3" {...INK} />
      <circle cx="120" cy="110" r="3.5" fill="#3b2a1e" /><path d="M142 100c8 8 8 20 0 28M160 98c8 10 8 22 0 32" fill="none" {...INK} />
    </>
  ),
  Biryani: (
    <>
      <path d="M92 104h136c6 60-22 74-68 74s-74-14-68-74z" fill="#b8692e" {...INK} />
      <ellipse cx="160" cy="104" rx="72" ry="24" fill="#f3d58b" {...INK} />
      <path d="M118 102l10-5M140 110l12-3M164 96l11 4M186 106l12-4M150 95l8-4" {...INK} strokeWidth="3" />
      <circle cx="136" cy="98" r="7" fill="#9c4400" {...INK} /><path d="M176 108c6-10 16-8 18-2-6 6-12 6-18 2z" fill="#4f7a3a" {...INK} />
      <path d="M84 122c-12 0-12 20 4 20M236 122c12 0 12 20-4 20" fill="none" {...INK} strokeWidth="5" />
    </>
  ),
  Desserts: (
    <>
      <path d="M86 112h148a74 56 0 0 1-148 0z" fill="#1e40af" {...INK} /><ellipse cx="160" cy="112" rx="74" ry="18" fill="#e9b45c" {...INK} />
      <circle cx="132" cy="100" r="19" fill="#7a3413" {...INK} /><circle cx="186" cy="100" r="19" fill="#7a3413" {...INK} />
      <circle cx="159" cy="88" r="19" fill="#8f4119" {...INK} /><path d="M154 80l9 3M128 92l8 2M182 92l8 2" stroke="#cfe0a8" strokeWidth="4" strokeLinecap="round" />
    </>
  ),
};
/** One drawing per cuisine. The data has no dish photos, so nothing here claims to be the actual dish. */
export function CuisineArt({ cuisine, className = "" }) {
  const label = cuisine ? `${cuisine} cuisine illustration` : "";
  if (PICTURES[cuisine]) return <img className={`art ${className}`} src={PICTURES[cuisine]} alt={label} />;
  return (
    <svg className={`art ${className}`} viewBox="40 10 240 190" role="img" aria-label={label} preserveAspectRatio="xMidYMid slice">
      <rect width="400" height="300" fill="#f9f6ee" />{DRAWN[cuisine] ?? DRAWN.Healthy}
    </svg>
  );
}

/** What the menu data says about allergens. It never says "safe" or "free from": the data cannot prove that. */
export function AllergenRow({ dish, excluded }) {
  if (!dish) return null;
  return (
    <div className="chips">
      <span className="tag">{dish.allergens.length ? `Lists: ${dish.allergens.map(words).join(", ")}` : "No tracked allergens listed"}</span>
      {excluded.map((a) => {
        if (!tracked(a)) return <span key={a} className="tag amber">{capital(words(a))} is not tracked by the menu</span>;
        const has = dish.allergens.includes(a);
        return <span key={a} className={`tag ${has ? "red" : ""}`}>{capital(words(a))} {has ? "is listed" : "not listed"}</span>;
      })}
    </div>
  );
}

export const Disclaimer = () => <p className="fine">Based on menu data. Kitchens may handle other allergens.</p>;

export function Notice({ kind = "info", title, children, action }) {
  return (
    <div className={`notice ${kind}`} role={kind === "error" ? "alert" : undefined}>
      <Icon name={kind === "info" ? "info" : kind === "ok" ? "check" : "warn"} />
      <div>{title && <strong>{title}</strong>}{children && <p>{children}</p>}{action}</div>
    </div>
  );
}

export function Dialog({ title, children, confirm, cancel, danger, onConfirm, onCancel }) {
  const ref = useRef(null);
  useEffect(() => { ref.current.showModal(); }, []);
  return (
    <dialog ref={ref} onCancel={(e) => { e.preventDefault(); onCancel(); }} aria-labelledby="dialog-title">
      <h2 id="dialog-title">{title}</h2>
      <p>{children}</p>
      <div className="actions">
        <button className="btn" onClick={onCancel}>{cancel}</button>
        <button className={`btn ${danger ? "danger" : "primary"}`} onClick={onConfirm}>{confirm}</button>
      </div>
    </dialog>
  );
}

export function AllergenPicker({ value, onChange, options }) {
  return (
    <div className="chips">
      {options.map((a) => {
        const on = value.includes(a);
        return (
          <label key={a} className={`pick ${on ? "on" : ""}`}>
            <input type="checkbox" checked={on} onChange={() => onChange(on ? value.filter((x) => x !== a) : [...value, a])} />
            {capital(words(a))}
          </label>
        );
      })}
    </div>
  );
}

export function Copy({ value, label }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      window.prompt("Copy this", value);
    }
  }
  return <button className="btn small" onClick={copy}><Icon name={copied ? "check" : "copy"} size={16} />{copied ? "Copied" : label}</button>;
}
