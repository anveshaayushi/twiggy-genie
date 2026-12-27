// The photos are openly licensed, and most of those licences ask for the author and licence to be named.
const FILES = import.meta.glob("./img/photos/credits.json", { eager: true, import: "default" });
const CREDITS = Object.entries(FILES["./img/photos/credits.json"] ?? {});
const dish = (slug) => slug.replace(/-\d+$/, "").replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase());

export default function Credits() {
  return (
    <main className="page narrow">
      <a className="back" href="#/">Back</a>
      <h1>Photo credits</h1>
      <p className="lead">A photo shows the kind of dish. It is not a picture of any restaurant’s own food, because the menu data has none. Each was cropped and resized.</p>
      {!CREDITS.length && <p className="meta">No photos are in this build.</p>}
      <ul className="card credits">
        {CREDITS.map(([slug, c]) => (
          <li key={slug}>
            <b>{dish(slug)}</b>
            <span>“{c.title}” by {c.author}, {c.licence_url ? <a href={c.licence_url} target="_blank" rel="noreferrer">{c.licence}</a> : c.licence}
              {c.page && <> · <a href={c.page} target="_blank" rel="noreferrer">source</a></>}</span>
          </li>
        ))}
      </ul>
      <p className="fine">Other food artwork is Microsoft Fluent Emoji (MIT licence).</p>
    </main>
  );
}
