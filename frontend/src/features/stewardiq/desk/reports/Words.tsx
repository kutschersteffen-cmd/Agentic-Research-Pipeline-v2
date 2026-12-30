import { useState } from "react";
import { Icon } from "../../../../components/Icon";
import { detailOf } from "../../../../lib/board";
import { useReportWords, useWordsChange } from "./api";

/** The house's own words to avoid; ARP marks them in every text. */
export function Words({ mayChange }: { mayChange: boolean }) {
  const stored = useReportWords();
  const words = stored.data?.words ?? [];
  const save = useWordsChange();
  const [word, setWord] = useState("");
  return (
    <section>
      <h3>Words to avoid</h3>
      <p className="muted">ARP marks them in the text, beside its own list of risky claims.</p>
      {words.length > 0 && (
        <ul className="uk-words scroll-box">
          {words.map((w) => <li key={w}>{w}{mayChange && <button type="button" className="link-button" disabled={save.isPending} aria-label={`Remove ${w}`} onClick={() => save.mutate(words.filter((x) => x !== w))}>Remove</button>}</li>)}
        </ul>
      )}
      {stored.isError && <p className="error-text" role="alert">The list could not be loaded. <button type="button" className="link-button" onClick={() => void stored.refetch()}>Try again</button></p>}
      {mayChange && stored.data && ( // the whole list is sent, so nothing is added to a list that is not known
        <form className="uk-eligible" onSubmit={(e) => { e.preventDefault(); save.mutate([...words, word], { onSuccess: () => setWord("") }); }}>
          <label>Word or phrase <input type="text" required maxLength={80} value={word} onChange={(e) => setWord(e.target.value)} /></label>
          <button type="submit" className="wg-button" disabled={save.isPending}><Icon name="Add" />Add the word</button>
        </form>
      )}
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
    </section>
  );
}
