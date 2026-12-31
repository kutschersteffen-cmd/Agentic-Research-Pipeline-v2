import { Switch } from "../../../components/ui/Switch";
import { Icon } from "../../../components/Icon";
import { codesShown, shortTitle, valuesOn } from "../../theme-builder/settingsLogic";
import type { ThemeCompanies } from "../../theme-builder/themeApi";
import type { ScopeChange, ScopeNow } from "../useScope";
import { LEVEL_NAMES, WAYS, WAY_NAMES, choiceLine, levelOf, setLevel, type Level, type Way } from "./ways";

const ABOUT: Record<Way, string> = {
  words: "A report holds one of the search words of the theme.",
  meaning: "A passage says the same in other words, also in other languages.",
  code: "The company's industry code is one of the codes below.",
  segments: "The name of a reported segment holds a search word.",
  chain: "ARP knows it as a supplier or customer of a company in the theme.",
};
const PLACES = [["segments", "Reported segments", "segments"], ["pages", "Company Pages", "pages"], ["earlier", "Earlier theme results", "earlier"]] as const;

type Props = {
  list: ThemeCompanies; scope: ScopeNow; disabled: boolean; noSearchWord: number | null;
  onChange: (patch: ScopeChange) => void; onWords: () => void;
};

/** The last column of a row: what the choice finds or leaves out, as far as it is known. */
function noteOf(way: Way, level: Level, list: ThemeCompanies, scope: ScopeNow, noSearchWord: number | null): string {
  if (level === "off") return "–";
  const known = (n: number | null | undefined) => (n == null ? "Known after a run" : `Finds ${n.toLocaleString("en-US")}`);
  if (way === "meaning") return `Finds ${scope.meaning_top} per activity`;
  if (way === "words") return level === "require" && noSearchWord !== null ? `${noSearchWord} in the last run` : "Known after a run";
  if (level === "include") return known(list.found[way === "code" ? "code" : way]);
  const out = list.left_out.filter((c) => (c.by as string) === (way === "code" ? "industry_code" : way)).length;
  return `${out.toLocaleString("en-US")} left out`;
}

/** Stage 3 of the chosen search: the five ways that find a company, each Off, Include or Require, and what belongs to the search words. */
export function Preselection({ list, scope, disabled, noSearchWord, onChange, onWords }: Props) {
  const codes = codesShown(list.industry_codes, scope.industry_codes);
  const allCodes = list.industry_codes.map((c) => c.code);
  const onCodes = valuesOn(codes.map((c) => c.code), scope.industry_codes);
  const wordsOn = levelOf(scope, "words") !== "off";
  const toggleCode = (code: string) => {
    const next = onCodes.includes(code) ? onCodes.filter((c) => c !== code) : [...onCodes, code];
    if (next.length > 0) onChange({ industry_codes: codes.map((c) => c.code).filter((c) => next.includes(c)) });
  };
  return (
    <div className="tl-ways">
      {WAYS.map((way) => {
        const level = levelOf(scope, way);
        const off = disabled || (way === "code" && allCodes.length === 0 && level === "off");
        return (
          <div key={way} className="tl-way" data-level={level}>
            <div className="tl-way-head">
              <strong>{WAY_NAMES[way]}</strong>
              <span className="tl-way-note">{noteOf(way, level, list, scope, noSearchWord)}</span>
            </div>
            <small className="muted">{ABOUT[way]}</small>
            <div className="seg" role="group" aria-label={WAY_NAMES[way]}>
              {LEVEL_NAMES.map(([value, name]) => (
                <button key={value} type="button" aria-pressed={value === level} disabled={off} onClick={() => value !== level && onChange(setLevel(scope, way, value, allCodes))}>{name}</button>
              ))}
            </div>
            {way === "meaning" && level !== "off" && (
              <div className="seg" role="group" aria-label="Closest companies per activity">
                {([25, 50, 100] as const).map((n) => <button key={n} type="button" aria-pressed={scope.meaning_top === n} disabled={disabled} onClick={() => scope.meaning_top !== n && onChange({ meaning_top: n })}>{n}</button>)}
              </div>
            )}
            {way === "code" && level !== "off" && (
              <>
                <div className="chips tl-marks" role="group" aria-label="Industries">
                  {codes.map((c) => (
                    <button key={c.code} type="button" className="secondary" aria-pressed={onCodes.includes(c.code)} disabled={disabled} onClick={() => toggleCode(c.code)}>
                      <Icon name="Approve" />{`${c.code} ${shortTitle(c.title)} ${c.count}`.replace("  ", " ")}
                    </button>
                  ))}
                  {level === "require" && (
                    <button type="button" className="secondary" aria-pressed={scope.without_code} disabled={disabled} onClick={() => onChange({ without_code: !scope.without_code })}><Icon name="Approve" />{`No code ${list.no_code}`}</button>
                  )}
                </div>
                <small className="muted">From the company's official industry number (NACE).</small>
              </>
            )}
            {way === "words" && wordsOn && (
              <div className="tl-also">
                <span className="muted">Also look in:</span>
                {PLACES.map(([place, name, key]) => (
                  <label key={place} className="tl-switch-row">
                    <Switch label={name} on={scope.find_in.includes(place)} disabled={disabled} onChange={(on) => onChange({ find_in: PLACES.map(([p]) => p).filter((p) => (p === place ? on : scope.find_in.includes(p))) })} />
                    <span>{name}</span>{" "}<span className="tl-count">{list.found[key].toLocaleString("en-US")}</span>
                  </label>
                ))}
                <label className="tl-switch-row">
                  <Switch label="Words may stand a little apart" on={scope.near_words} disabled={disabled} onChange={(near_words) => onChange({ near_words })} />
                  <span>Words may stand a little apart</span>
                </label>
                <button type="button" className="secondary" onClick={onWords}>Search words by activity</button>
              </div>
            )}
          </div>
        );
      })}
      <p className="tl-line" role="status">{choiceLine(scope)}</p>
    </div>
  );
}
