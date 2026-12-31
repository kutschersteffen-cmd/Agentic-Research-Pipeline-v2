import { useEffect, useRef, type CSSProperties } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { LoadError } from "../../../components/LoadError";
import { crateHref } from "../../../lib/schemaAddress";
import { CardHolder } from "./CardHolder";
import { cardsShown, CHECKS, GROUPS, GROUP_NAMES, missingText, type Group, type SchemaCard } from "./crate";
import { cardsQuery } from "./queries";
import "./schemaCrate.css";

/** The side `Crate`: every schema as a card at the left, a card holder with five of them at the right (spec schema-crate). The chosen group
 * and card stand in the address, so going back from a schema shows the same card. */
export function SchemaCrate({ search, group, chosen }: { search: string; group: Group | null; chosen: string | null }) {
  const navigate = useNavigate();
  const cards = useQuery(cardsQuery);
  const show = (nextGroup: Group | null, card: string | null) => void navigate(crateHref(nextGroup, card).slice(1), { replace: true });
  if (cards.isError) return <LoadError what="The schemas" error={cards.error} />;
  if (!cards.data) return <p className="muted loading" role="status">Loading…</p>;
  const all = cards.data;
  const shown = cardsShown(all, group, search);
  const front = Math.max(0, shown.findIndex((c) => c.id === chosen));
  const pick = (card: SchemaCard) => show(group, card.id);
  const groups = GROUPS.map((g) => ({ g, n: all.filter((c) => c.group === g).length })).filter(({ n }) => n > 0);
  return (
    <div className="swb-below crate-page">
      <div className="chips" role="group" aria-label="Group">
        <button type="button" aria-pressed={!group} onClick={() => show(null, chosen)}>All <span>{all.length}</span></button>
        {groups.map(({ g, n }) => <button key={g} type="button" aria-pressed={group === g} onClick={() => show(g, chosen)}>{GROUP_NAMES[g]} <span>{n}</span></button>)}
      </div>
      <div className="crate-split">
        {shown.length > 0 && <CardHolder cards={shown} front={front} onPick={pick} />}
        <Crate cards={shown} front={shown[front]?.id} onPick={pick} />
      </div>
    </div>
  );
}

function Crate({ cards, front, onPick }: { cards: SchemaCard[]; front?: string; onPick: (card: SchemaCard) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const chosen = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    // Not scrollIntoView: that would also move the page.
    const [view, card] = [box.current, chosen.current];
    if (!view || !card) return;
    const [top, bottom] = [card.offsetTop - 16, card.offsetTop + card.offsetHeight + 16];
    if (top < view.scrollTop) view.scrollTop = top;
    else if (bottom > view.scrollTop + view.clientHeight) view.scrollTop = bottom - view.clientHeight;
  }, [front, cards.length]);
  return (
    <section className="crate" aria-labelledby="crate-title">
      <div className="crate-head"><h2 id="crate-title">Schema crate</h2><span>{cards.length} shown</span></div>
      <div className="crate-window" ref={box}>
        {cards.map((card) => (
          <button key={card.id} type="button" className="crate-card" aria-pressed={card.id === front} ref={card.id === front ? chosen : undefined} onClick={() => onPick(card)}>
            <span className="crate-line"><span>{GROUP_NAMES[card.group]}</span><b>{card.fields}</b></span>
            <strong>{card.name}</strong>
            {card.schema_id && <code>{card.schema_id}</code>}
            {card.fields === null ? <span className="crate-line">{missingText(card)}</span> : (
              <span className="crate-bars">
                {CHECKS.map(({ key, level, word }) => (
                  <span key={key} data-level={level}>{word}<i style={{ "--share": card[key]! / Math.max(1, card.fields!) } as CSSProperties} /><span>{card[key]}</span></span>
                ))}
              </span>
            )}
          </button>
        ))}
        {!cards.length && <p className="muted">No match</p>}
      </div>
    </section>
  );
}
