import { ProfileFields, TemplateActions } from "../../../components/argus/FlowSetup";
import { MarkedRows } from "../../../components/argus/markedRows";
import { Modal } from "../../../components/ui/Modal";
import { NO_OVERRIDES, effectiveSettings, nextOverrides, pickedProfile, sameOverrides } from "../../../lib/argusProfiles";
import { useMe } from "../../../lib/reviewer";
import { errorDetail } from "../../../lib/themeLayers";
import type { ArgusProfileOverrides, ArgusProfileSettings } from "../../../types";
import { companiesHref } from "../../theme-builder/address";
import { Loading } from "../../theme-builder/parts";
import { refOf, type ThemeState } from "../../theme-builder/themeApi";
import { profileLine, useArgusProfiles, useChooseProfile, useModes, useThemeProfile } from "./profileApi";
import "./profile.css";

/** The rows of the form that each setting stands in, for the mark "Changed for this theme". */
const ROW_OF: Record<string, string> = {
  mode: "fs-mode", cost_limit_usd: "fs-cost", parser: "fs-parser", ocr: "fs-ocr", vision_model: "fs-vision", tagged_first: "fs-tagged", model: "fs-model", search: "fs-search",
  reading: "fs-reading", pages_per_field: "fs-pages", passages_per_field: "fs-passages", read_together: "fs-together", fields_per_call: "fs-percall", ask_again: "fs-again", batch_size: "fs-group",
  second_model: "fs-second", critical_review: "fs-critical", verifier_model: "fs-verifier", adjudicator_model: "fs-adjudicator", quote_match: "fs-quote", send_below_score: "fs-score", reranker: "fs-reranker",
  rerank_candidates: "fs-candidates",
};

/** Before the button that has the focus goes away. */
const focusOnProfile = () => document.getElementById("fs-profile")?.focus();

/** The window "Extraction Profile" on the Theme Machine: which profile of Argus reads the values of the theme, and what is changed for this theme.
 * It has the frame of the Draft Schema window; every change is saved at once. A viewer sees every setting and changes none. */
export function ProfileWindow({ theme, onClose, onSchema }: { theme: ThemeState; onClose: () => void; onSchema?: () => void }) {
  const ref = refOf(theme);
  const me = useMe();
  const shown = useThemeProfile(ref);
  const profiles = useArgusProfiles();
  const choose = useChooseProfile(ref);
  const modes = useModes();
  const canEdit = me !== null && me.role !== "viewer";
  const data = shown.data;
  const list = profiles.data;
  const picked = data && list ? pickedProfile(list, data.profile) : undefined;
  // A choice counts from the click on, not from the answer: the fields stay usable while it is saved, so the keyboard keeps its place.
  const saving = choose.isPending ? choose.variables : undefined;
  const overrides = (saving?.overrides ?? data?.overrides ?? {}) as ArgusProfileOverrides;
  const marked = new Set(Object.keys(overrides).filter((k) => overrides[k as keyof ArgusProfileOverrides] != null).map((k) => ROW_OF[k]).filter(Boolean));
  const base = data?.base as unknown as ArgusProfileSettings | undefined;
  const now = base && effectiveSettings(base, overrides);
  const otherProfile = !!saving && saving.profile !== data?.profile; // what it sets is known with the answer
  const save = (profile: string, next: ArgusProfileOverrides) => choose.mutate({ profile, overrides: next });
  const change = (patch: Partial<ArgusProfileSettings>) => {
    if (!data || !base) return;
    const next = nextOverrides(base, overrides, patch);
    if (!sameOverrides(overrides, next)) save(data.profile, next);
  };
  const error = shown.error ?? profiles.error ?? choose.error;
  const foot = (
    <>
      <p className="pw-status" role="status" data-tone={choose.isError ? "bad" : undefined}>{choose.isError ? errorDetail(choose.error) : choose.isSuccess ? "Saved." : ""}</p>
      {onSchema && <button type="button" className="secondary" onClick={onSchema}>Back to schema</button>}
      <a className="button-link" href={companiesHref(ref)}>Next: Companies</a>
    </>
  );
  return (
    <Modal title="Extraction Profile" wide onClose={onClose} foot={foot}>
      {(shown.isPending || profiles.isPending) && <Loading />}
      {error && !choose.isError && <p className="tb-failure" role="alert">{errorDetail(error)}</p>}
      {data && now && base && list && picked && (
        <div className="pw flow-setup">
          <p className="pw-line"><strong>{theme.name}</strong> <span className="muted">{profileLine(data)}</span></p>
          {data.missing_profile && <p className="muted" role="status">The profile “{data.missing_profile}” was deleted. {data.profile} counts now.</p>}
          {data.problem && <p className="muted" role="status">{data.problem}</p>}
          <div className="flow-set-row">
            <label htmlFor="fs-profile">Profile</label>
            <select id="fs-profile" value={saving?.profile ?? picked.name} disabled={!canEdit} onChange={(e) => save(e.target.value, NO_OVERRIDES)}>
              {list.map((p) => <option key={p.name} value={p.name}>{p.default ? `${p.name} (default)` : p.name}</option>)}
            </select>
          </div>
          {marked.size > 0 && (
            <div className="pw-changed">
              <p>Changed for this theme: {marked.size === 1 ? "one setting differs" : `${marked.size} settings differ`} from the profile.</p>
              <button type="button" className="secondary" disabled={!canEdit} onClick={() => { focusOnProfile(); save(data.profile, NO_OVERRIDES); }}>Back to the profile</button>
            </div>
          )}
          <MarkedRows.Provider value={{ ids: marked, text: "Changed for this theme" }}>
            <ProfileFields
              now={now} own={(key) => picked.settings[key] != null} modes={modes.data ?? null} busy={!canEdit || otherProfile} change={change}
              costNote="At most what is left of the limit of the run." />
          </MarkedRows.Provider>
          {canEdit && (
            <TemplateActions
              key={picked.name} picked={picked} taken={list.map((p) => p.name)} settings={now} busy={choose.isPending} saveOnly
              replaceNote="This changes it for Argus and all themes."
              onChanged={async (use) => { await profiles.refetch(); focusOnProfile(); if (use) save(use, NO_OVERRIDES); }} />
          )}
        </div>
      )}
    </Modal>
  );
}
