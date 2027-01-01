import { useEffect, useRef, type CSSProperties } from "react";
import { Icon } from "../../../components/Icon";
import { schemaHref } from "../../../lib/schemaAddress";
import { CHECKS, GROUP_NAMES, inHolder, missingText, type SchemaCard } from "./crate";
import { countOf } from "./tables";
import { GAP } from "../../../lib/gap";

/** Five cards, one in front with its details, the next four behind it. A card keeps its element while it moves, so the browser can move it. */
export function CardHolder({ cards, front, onPick }: { cards: SchemaCard[]; front: number; onPick: (card: SchemaCard) => void }) {
  const holder = useRef<HTMLElement>(null);
  const takeFocus = useRef(false);
  const id = cards[front].id;
  useEffect(() => {
    if (takeFocus.current) holder.current?.querySelector<HTMLElement>('[data-depth="0"]')?.focus({ preventScroll: true });
    takeFocus.current = false;
    // On a phone the holder stands above the crate and may be out of view.
    if (holder.current && holder.current.getBoundingClientRect().top < 0) holder.current.scrollIntoView({ block: "start" });
  }, [id]);
  const turn = (by: number) => onPick(cards[(front + by + cards.length) % cards.length]);
  const held = inHolder(cards, front);
  return (
    <section className="holder" aria-labelledby="holder-title" ref={holder}>
      <div className="crate-head">
        <h2 id="holder-title">Card holder</h2><span aria-live="polite">{front + 1} of {cards.length}</span>
        <div className="holder-turn">
          <button type="button" className="secondary" aria-label="Previous card" title="Previous card" onClick={() => turn(-1)}><Icon name="Back" /></button>
          <button type="button" className="secondary" aria-label="Next card" title="Next card" onClick={() => turn(1)}><Icon name="Next" /></button>
        </div>
      </div>
      <div className="holder-stack" style={{ "--behind": Math.min(4, cards.length - 1) } as CSSProperties}>
        {held.map(({ card, depth }) => (
          <article key={card.id} className="holder-card" data-depth={depth} tabIndex={depth === 0 ? -1 : undefined} inert={depth < 0} aria-label={card.name} style={{ "--depth": depth } as CSSProperties}>
            {depth > 0 ? (
              <button type="button" className="holder-behind" onClick={() => { takeFocus.current = true; onPick(card); }}><span>{card.name}</span><span>{card.fields}</span></button>
            ) : <Details card={card} />}
          </article>
        ))}
      </div>
    </section>
  );
}

function Details({ card }: { card: SchemaCard }) {
  return (
    <>
      <p className="holder-group">{GROUP_NAMES[card.group]}</p>
      <h3>{card.name}</h3>
      {card.schema_id && <code>{card.schema_id}</code>}
      {card.version === null ? <p className="muted">{missingText(card)}</p> : (
        <>
          <dl className="holder-sizes">
            {(["fields", "numbers", "groups"] as const).map((what) => <div key={what}><dt>{what}</dt><dd>{card[what]}</dd></div>)}
          </dl>
          <ul className="holder-levels">
            {CHECKS.map(({ key, level, says }) => <li key={key} data-level={level}><b>Level {level}, {countOf(card[key]!, "field")}</b>{says}</li>)}
          </ul>
          <div className="holder-foot">
            <span>{card.released ? "Released" : "Draft"}{GAP}v{card.version}{card.with_gaps! > 0 && <span className="swb-missing">{countOf(card.with_gaps!, "field")} {card.with_gaps === 1 ? "has" : "have"} gaps</span>}</span>
            <a className="button-link" href={schemaHref(card.id)}>Open schema</a>
          </div>
        </>
      )}
    </>
  );
}
