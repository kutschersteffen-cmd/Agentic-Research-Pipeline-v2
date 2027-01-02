import { Suspense, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { AgentBoard } from "../components/AgentBoard";
import { AskCard } from "../components/AskCards";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { Icon } from "../components/Icon";
import { MiniAppFrame } from "../components/MiniAppFrame";
import { PanelHost, PanelPortal } from "../components/PanelHost";
import { EMPTY_DRAFT, PresentOptions, usePresent, type PresentDraft } from "../components/PresentThread";
import { RefineStage, RefineStream, useRefine } from "../components/RefineThread";
import { ScreenHead } from "../components/ScreenHead";
import { Menu, MenuItem } from "../components/ui/Menu";
import { readsOf, cleanQuestion, explorationSteps, sourcesOf, stepsOf, type Source, type Step } from "../features/agent/answer";
import { Calculation, ChatView, Question, turnOfExploration, useExploration, type NextStep } from "../features/agent/ChatView";
import { Composer } from "../features/agent/Composer";
import { PlanRecord, Fold } from "../features/agent/PlanRecord";
import { PresentRecord, presentSources, PresentView } from "../features/agent/PresentView";
import { PlanView, planSteps, type PlanChange } from "../features/agent/PlanView";
import { TasksPage } from "../features/agent/TasksPage";
import { SourceView } from "../features/agent/SourceView";
import { AuditTrailView } from "../features/agent/AuditTrailView";
import { NoSteps, SourceList, StepList } from "../features/agent/StepList";
import { useConversationScroll } from "../features/agent/useConversationScroll";
import { ReportBuilder, RfpAnswers, StandardReports } from "../features/stewardiq";
import { BackgroundAgents } from "./BackgroundAgents";
import {
  addressMode, COMPOSER_COPY, modeOfSearch, PLAN_CHANGE_COPY, PLAN_EDIT_COPY, PRESENT_TURN_COPY, REFINE_COPY, REFINE_PLACEHOLDER, refineControls, refineDoc, RFP_TURN_COPY, rfpId, rfpPlaceholder, sameThread, threadTitle, type Mode, type Selection,
} from "../lib/agent";
import { askErrorText } from "../lib/askError";
import { PANEL_DOCKED, PanelHideContext, PanelShowContext, PanelShownContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { miniappAction } from "../lib/miniapp";
import { ACTIVE, type Plan } from "../lib/plans";
import { presentTurnCopy } from "../lib/present";
import { queryKeys } from "../lib/queryClient";
import { changeRequest } from "../lib/rfp";
import { useFocusAfter } from "../lib/useFocusAfter";
import { useNarrow } from "../lib/useNarrow";
import { isNewChat, type AskChatState } from "../lib/useAskChat";
import { OUTPUT_FORMATS, type OutputFormatId } from "../lib/askContext";
import { downloadBoardFile, downloadTurnFile, type TurnFileFormat } from "../lib/turnExport";
import { ProvenanceBar, type ProvenanceSummary } from "../features/agent/ProvenanceBar";
import { rasterizeDashboardBlocks, UiBlockRenderer, type OutputProposal, type UiBlock } from "../features/agent/UiBlockRenderer";
import "../features/agent/agentPage.css";

const POLL_MS = 3000;
const MAX_LENGTH: Record<Mode, number | undefined> = { Ask: 1000, Plan: undefined, Present: 4000 };

const EXAMPLES: { text: string; result: string; mode: Mode }[] = [
  { text: "Company analysis of Microsoft", result: "Analysis for approval", mode: "Ask" },
  { text: "What are the ten largest holdings in our DAX portfolio?", result: "Chart", mode: "Ask" },
  { text: "How did RWE's Scope 1 emissions change in 2025?", result: "Chart with report page", mode: "Ask" },
  { text: "Compare the transition plans of RWE, E.ON and BASF.", result: "Comparison", mode: "Ask" },
  { text: "Extract Scope 1 emissions for RWE and E.ON and summarise the change", result: "Research plan to approve", mode: "Plan" },
];

/** Where a plan or a presentation comes from, when it was started under a result: the API keeps the link. */
type Seed = { kind: "exploration" | "plan" | "turn"; id: string };

/** Agent ARP: the conversation with its chat box at a fixed place. The chats and documents are the left pane (`AgentList`), the steps and
 * sources the right panel. `chat` is the app's one chat: the Ask ARP panel of the other pages shows the same one. */
export function Agent({ selected, onSelect, chat, readOnly, focusToken, pendingAsk, onPendingAskTaken, search = "", onSearch = () => undefined, onList }: {
  selected: Selection;
  onSelect: (s: Selection) => void;
  chat: AskChatState;
  /** The person's role reads chats but starts nothing. */
  readOnly: boolean;
  /** The address's query (`?mode=rfp&project=7`): the chat box's mode, or the document page that is open. */
  search?: string;
  /** Moves to `#/agent<query>` without a thread selected. */
  onSearch?: (query: string) => void;
  /** Changes on every Ctrl/⌘J: the chat box takes focus. */
  focusToken: number;
  /** A question from the command palette or a workspace, sent once as a new chat. */
  pendingAsk: { id: number; question: string } | null;
  onPendingAskTaken: () => void;
  /** On a phone: shows the left pane over the page. */
  onList?: () => void;
}) {
  const { canAsk } = chat;
  const queryClient = useQueryClient();
  const idOf = (kind: NonNullable<Selection>["kind"]) => (selected?.kind === kind ? selected.id : null);
  const chatId = idOf("chat");
  const planId = idOf("plan");
  const askId = idOf("ask");
  const explorationId = idOf("exploration");
  const presentId = idOf("presentation");
  const refineId = idOf("refine"); // "" is the picker
  const query = new URLSearchParams(search);
  const page = selected === null ? modeOfSearch(search) : null;
  const document = page === "rfp" || page === "reports" || page === "agents" || page === "tasks" || page === "Present" ? page : null; // a document page stands in the conversation's place
  const rfp = page === "rfp" ? rfpId(query.get("project") ?? undefined) : null; // the RFP that is open: the chat box changes its answers
  const address = `${selected?.kind ?? ""}:${selected?.id ?? ""}:${selected ? "" : search}`;

  const [mode, setMode] = useState<Mode>(addressMode(selected, search));
  const [seed, setSeed] = useState<Seed | null>(null);
  const [draft, setDraft] = useState<PresentDraft>(EMPTY_DRAFT);
  const [drafting, setDrafting] = useState<{ brief: string; mode: Mode; address: string } | null>(null); // a plan or presentation being drafted
  const [changing, setChanging] = useState<{ id: string; how: PlanChange } | null>(null); // the draft plan whose steps the person is changing
  const making = drafting?.address === address ? drafting : null; // it shows only where it was started
  const [error, setError] = useState<string | null>(null);
  const [elsewhere, setElsewhere] = useState<string | null>(null); // what failed on a page the person has left; it holds their text
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState<Source | null>(null); // a source in the conversation's place
  const [audited, setAudited] = useState<string | null>(null); // the turn whose audit trail is in that place
  const [picked, setPicked] = useState<{ turn: string; i: number } | null>(null);
  const [pinnedBlocks, setPinnedBlocks] = useState<UiBlock[]>([]);
  const [canvasFormat, setCanvasFormat] = useState<string | null>(null);
  const [canvasCharts, setCanvasCharts] = useState<Record<string, string>>({});
  const [pageSel, setPageSel] = useState<PanelSelection | null>(null); // what a document page shows in the panel
  const suggested = useRef(""); // the text a button put in the chat box: it goes when the person leaves the thread without changing it
  const [question, setQuestion] = useState<number | null>(null); // the RFP question on screen
  const input = useRef<HTMLTextAreaElement>(null);
  const showPanel = useContext(PanelShowContext);
  const hidePanel = useContext(PanelHideContext);
  const panelShown = useContext(PanelShownContext);
  const phone = useNarrow("(max-width: 759px)");
  // The thread open now, for a request that answers after it changed.
  const current = useRef(selected);
  current.current = selected;
  const place = useRef(address);
  place.current = address;

  const plan = useQuery({ queryKey: queryKeys.agentPlan(planId ?? ""), queryFn: () => api.getPlan(planId!), enabled: planId !== null,
    refetchInterval: (q) => (q.state.data && ACTIVE.has(q.state.data.status) ? POLL_MS : false) });
  const exploration = useExploration(explorationId);
  const oldAsks = useQuery({ queryKey: ["agent", "ask", askId], queryFn: () => api.getAskThread(askId!), enabled: askId !== null });
  const refine = useRefine(refineId ? refineDoc(refineId) : rfp !== null ? { kind: "rfp", docId: String(rfp) } : null);
  const refineCtl = refineControls(canAsk);
  // A deck that belongs to a presentation has its thread under Presentations (spec new-screens, slice 8); only other decks keep `#/agent/refine/deck/<id>`.
  const deckOf = refineId ? refineDoc(refineId) : null;
  const decks = useQuery({ queryKey: ["agent", "presentations"], queryFn: () => api.listPresentations(), enabled: deckOf?.kind === "deck" });
  const presentationOfDeck = deckOf?.kind === "deck" && decks.data?.some((p) => p.report_id === deckOf.docId) ? deckOf.docId : null;
  useEffect(() => { if (presentationOfDeck) window.location.replace(`#/agent/presentation/${encodeURIComponent(presentationOfDeck)}`); }, [presentationOfDeck]);
  const reloadLists = useCallback(() => queryClient.invalidateQueries({ queryKey: queryKeys.agentLists }), [queryClient]);
  const present = usePresent(presentId, () => void reloadLists());
  // A step or a storyline that starts to wait for a person, or a plan that ends, changes what the lists and the Inbox badge count.
  const planState = plan.data ? `${plan.data.id} ${plan.data.status} ${(plan.data.calls ?? []).map((c) => c.status).join()}` : null;
  const progress = presentId !== null && present.manifest ? `${presentId} ${present.manifest.status}` : planState;
  useEffect(() => {
    if (progress === null) return;
    void queryClient.invalidateQueries({ queryKey: queryKeys.agentLists });
    void queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
  }, [progress, queryClient]);

  const { newChat, openThread, threadId, at, setDraft: setText } = chat;
  const isChat = selected === null ? !document : chatId !== null;
  const lastTurn = isChat && !(chatId !== null && threadId !== chatId) ? chat.turns.at(-1) ?? null : null;
  const lastExploration = useExploration(lastTurn?.exploration_id ?? null).data ?? null;

  // ---- One address, one chat. `#/agent` is a new chat (a first question in flight stays), `#/agent/chat/<id>` opens a stored one.
  const wanted = useRef("");
  useEffect(() => {
    if (wanted.current === address) return;
    wanted.current = address;
    setMode(addressMode(selected, search));
    setError(null);
    setElsewhere(null);
    setOpened(null);
    setAudited(null);
    setPicked(null);
    setSeed(null);
    const left = suggested.current;
    if (left) setText((t) => (t === left ? "" : t));
    suggested.current = "";
    // `at`, not `threadId`: that is still the last chat's while this one loads.
    if (chatId !== null) { if (chatId !== at) void openThread(chatId); }
    else if (selected === null && !isNewChat(at)) newChat();
  }, [address, selected, search, chatId, at, openThread, newChat, setText]);
  // The first answer of a new chat gives it its address.
  const known = useRef(threadId);
  useEffect(() => {
    if (known.current === threadId) return;
    known.current = threadId;
    if (threadId !== undefined && selected === null && !document) onSelect({ kind: "chat", id: threadId });
  }, [threadId, selected, document, onSelect]);

  // A question for a new chat waits one render, until the old chat is gone.
  const [toAsk, setToAsk] = useState<string | null>(null);
  const askNew = useCallback((question: string) => { newChat(); setToAsk(question); }, [newChat]);
  useEffect(() => {
    if (toAsk === null) return;
    setToAsk(null);
    void chat.ask(toAsk);
  }, [toAsk, chat]);
  const takenAsk = useRef<number | null>(null);
  useEffect(() => {
    if (!pendingAsk || takenAsk.current === pendingAsk.id) return;
    takenAsk.current = pendingAsk.id;
    onPendingAskTaken();
    askNew(pendingAsk.question);
  }, [pendingAsk, onPendingAskTaken, askNew]);

  // The cursor goes to the chat box after `/`, Ctrl/⌘J, a new chat and an opened one; not on a phone, where the keyboard would cover the page.
  useEffect(() => {
    if ((chat.focusTick || focusToken) && !phone) input.current?.focus();
  }, [chat.focusTick, focusToken, phone]);

  // ---- What the chat box sends
  const changed = planId !== null && changing?.id === planId && plan.data?.status === "draft" ? planId : null;
  const byHand = changed !== null && changing?.how === "hand";
  useFocusAfter(byHand, "agent-brief"); // the box was closed meanwhile
  const fixed = refine.doc !== null || presentId !== null || changed !== null; // it talks to one document
  const questionNumber = question === null ? -1 : (refine.project?.questions.findIndex((q) => q.id === question) ?? -1);
  const copy = rfp !== null ? { ...RFP_TURN_COPY, placeholder: rfpPlaceholder(questionNumber < 0 ? null : questionNumber + 1) } : refine.doc ? { ...REFINE_COPY, placeholder: REFINE_PLACEHOLDER[refine.doc.kind] } : presentId !== null ? PRESENT_TURN_COPY[present.working === "approve" ? "building" : presentTurnCopy(present.manifest)] : changed !== null ? (byHand ? PLAN_EDIT_COPY : PLAN_CHANGE_COPY) : COMPOSER_COPY[mode];
  const asking = isChat && mode === "Ask" && chat.working;
  const sending = refine.doc ? refine.busy : presentId !== null ? present.changing : changed !== null ? busy : making !== null;
  const loading = chatId !== null && threadId !== chatId;
  const closed = (refine.doc !== null && refine.turns === null) || (presentId !== null && present.kind === null) || byHand;
  const canSend = canAsk && !closed && !sending && !asking && !loading && !(presentId !== null && present.busy);

  /** Runs a call on the open thread. When the person moved on, its error shows only with a name for what failed (`what`). */
  async function act(fn: () => Promise<unknown>, what?: string): Promise<boolean> {
    const from = current.current;
    setBusy(true);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      if (sameThread(current.current, from)) setError(askErrorText(e));
      else if (what) setElsewhere(`${what}: ${askErrorText(e)}`);
      return false;
    } finally {
      setBusy(false);
      if (planId !== null) void queryClient.invalidateQueries({ queryKey: queryKeys.agentPlan(planId) });
      void reloadLists();
    }
  }

  /** Puts a text that could not be sent back into the box, above what the person typed since. */
  const giveBack = (text: string) => chat.setDraft((typed) => (typed.trim() ? `${text}\n${typed}` : text));

  /** Drafts a plan or a storyline and opens it. The brief shows as a question meanwhile, and comes back into the box when it fails, unless the person moved on: then the message holds it. */
  async function make(brief: string, create: () => Promise<NonNullable<Selection>>) {
    const mine = { brief, mode, address };
    const here = () => place.current === address;
    chat.setDraft("");
    setError(null);
    setDrafting(mine);
    try {
      const made = await create();
      setDraft(EMPTY_DRAFT);
      if (here()) onSelect(made);
    } catch (e) {
      if (here()) giveBack(brief);
      if (here()) setError(askErrorText(e));
      else setElsewhere(`${mode === "Plan" ? "The plan" : "The presentation"} “${brief}” was not drafted: ${askErrorText(e)}`);
    } finally {
      setDrafting((d) => (d === mine ? null : d));
      void reloadLists();
    }
  }

  async function send() {
    const text = chat.draft.trim();
    if (!canSend || !text) return;
    if (!phone) input.current?.focus(); // the button is disabled while ARP works and would drop the focus
    setOpened(null);
    setAudited(null);
    if (changed !== null) {
      chat.setDraft("");
      const done = await act(() => api.revisePlan(changed, text), `The plan was not changed as “${text}”`);
      if (done) setChanging((c) => (c?.id === changed ? null : c));
      else if (place.current === address) giveBack(text);
      return;
    }
    if (fixed) {
      chat.setDraft("");
      const refused = await (rfp !== null ? refine.send(changeRequest(text, refine.project?.questions ?? [], question)) : refine.doc ? refine.send(text) : present.send(text));
      if (refused === null) return;
      if (place.current === address) giveBack(text);
      else setElsewhere(`“${text}” was not sent to the document: ${refused}`);
      return;
    }
    if (mode === "Ask") {
      chat.setDraft("");
      if (chatId !== null || (selected === null && threadId === undefined)) void chat.ask(text);
      else askNew(text);
      if (chatId === null && (selected !== null || document)) onSelect(null);
      return;
    }
    if (mode === "Plan") {
      const path = seed?.kind === "exploration" ? `/api/agent/explorations/${encodeURIComponent(seed.id)}/plan` : "/api/plans";
      return make(text, async () => ({ kind: "plan", id: (await api.agentPost<Plan>(path, { brief: text })).id }));
    }
    return make(text, async () => ({ kind: "presentation", id: (await api.createPresentation({ ...draft, prompt: text, ...(seed ? { source: seed } : {}) })).report_id }));
  }

  /** Fills the chat box for the person to read and send. Over the page the panel covers the box, so it closes. */
  function prefill(text: string, next: Mode = "Ask", from: Seed | null = null) {
    setChanging(null);
    setMode(next);
    setSeed(from);
    chat.setDraft(text);
    suggested.current = text;
    if (!window.matchMedia(PANEL_DOCKED).matches) hidePanel();
    input.current?.focus();
  }
  const next = (n: NextStep) => prefill(
    n.mode === "Present" ? `Slides on: ${n.question}` : n.question,
    n.mode,
    n.explorationId ? { kind: "exploration", id: n.explorationId } : n.mode === "Present" && n.turnId ? { kind: "turn", id: n.turnId } : null,
  );

  // ---- The conversation
  const shownPlan = planId !== null ? plan.data ?? null : null;
  const shownExploration = explorationId !== null ? exploration.data ?? null : null;
  const loadError = [plan, exploration, oldAsks].find((q) => q.error && q.data === undefined)?.error ?? null; // a failed refresh keeps what is shown
  const follow = refineId !== null || presentId !== null;
  const turnCount = isChat ? chat.turns.length + (chat.asking !== null || chat.error ? 1 : 0) + (making !== null ? 1 : 0) : oldAsks.data?.length ?? 0;
  const scroll = useConversationScroll({ threadKey: `${address}:${opened?.key ?? audited ?? ""}`, turns: turnCount, follow });
  const cite = (turn: string, i: number) => { setPicked({ turn, i }); showPanel("sources"); };
  const pinBlock = (block: UiBlock) => {
    setPinnedBlocks((prev) => (prev.some((b) => b.block_id === block.block_id) ? prev : [block, ...prev]));
    showPanel("canvas");
  };
  const actions = {
    canAsk,
    onCite: cite,
    onNext: next,
    onPin: pinBlock,
    onRetry: (q: string) => void (isChat ? chat.retry(q) : (askNew(q), onSelect(null))),
  };

  const empty = isChat && turnCount === 0 && chatId === null;
  const title = opened ? opened.title : audited ? "Audit trail" : rfp !== null ? refine.project?.investor ?? "RFP answers" : document === "rfp" ? "RFP answers" : document === "reports" ? "Standard reports" : document === "agents" ? "Background agents" : document === "tasks" ? "Tasks" : document ? "Presentations"
    : refineId !== null ? (refine.title ?? "Document")
    : presentId !== null ? present.manifest?.title || "Presentation"
    : shownPlan ? threadTitle(shownPlan.brief) : shownExploration ? threadTitle(shownExploration.question)
    : askId !== null ? threadTitle(oldAsks.data?.[0]?.question ?? "Chat")
    : planId !== null ? "Research plan" : explorationId !== null ? "Calculation"
    : threadTitle(cleanQuestion(chat.turns[0]?.question ?? chat.asking ?? chat.error?.question ?? making?.brief ?? "").text) || (chatId !== null ? "Chat" : "New chat");

  const conversation = opened ? <SourceView key={opened.key} source={opened} onBack={() => setOpened(null)} />
    : audited ? <AuditTrailView key={audited} turn={audited} onBack={() => { flushSync(() => setAudited(null)); window.document.getElementById(`audit-${audited}`)?.focus({ preventScroll: true }); }} />
    : loadError ? <p className="error-text" role="alert">{askErrorText(loadError)}</p>
    : document === "rfp" ? <RfpAnswers projectId={rfp} refine={refine} onQuestion={setQuestion} focusQuestion={Number(query.get("question")) || null} onOpen={(id) => onSearch(id === null ? "?mode=rfp" : `?mode=rfp&project=${id}`)} onSelection={setPageSel} />
    : document === "reports" ? <StandardReports onSelection={setPageSel} />
    : document === "agents" ? <BackgroundAgents />
    : document === "tasks" ? <TasksPage taskId={query.get("id")} version={Number(query.get("version")) || null} canEdit={canAsk} />
    : document ? <ReportBuilder openId={query.get("id") ?? undefined} onOpen={(id) => onSearch(id === null ? "?mode=presentation" : `?mode=presentation&id=${encodeURIComponent(id)}`)} onSelection={setPageSel} />
    : refineId !== null ? (refine.doc ? <RefineStream refine={refine} emptyLine={refineCtl.emptyLine} /> : null)
    : presentId !== null ? <PresentView key={presentId} p={present} canEdit={canAsk} onFix={(t) => { chat.setDraft(t); input.current?.focus(); }} />
    : planId !== null ? (shownPlan ? <PlanView key={shownPlan.id} plan={shownPlan} canAsk={canAsk} busy={busy} act={act} changing={changed !== null ? changing!.how : null}
        onChanging={(how) => { setChanging(how ? { id: shownPlan.id, how } : null); if (how !== "hand") input.current?.focus(); }} onDeck={() => prefill(`Slides on: ${shownPlan.brief}`, "Present", { kind: "plan", id: shownPlan.id })} /> : <p className="ag-lead loading" role="status">Loading the plan…</p>)
    : explorationId !== null ? (shownExploration ? (
      <article className="ag-turn">
        <Question text={shownExploration.question} />
        <Calculation exploration={shownExploration} turn={turnOfExploration(shownExploration)} {...actions} />
      </article>
    ) : <p className="ag-lead loading" role="status">Loading the calculation…</p>)
    : askId !== null ? (
      <>
        <p className="ag-lead">This is a chat from before the shared chat. You can read it; a new question starts a new chat.</p>
        {(oldAsks.data ?? []).map((a) => (
          <article key={a.id} className="ag-turn">
            <Question text={a.question} />
            {a.error ? <p className="error-text">{a.error}</p> : a.response && <AskCard response={a.response} />}
            {a.plans.map((p) => <p key={p.plan_id}><a href={`#/agent/${encodeURIComponent(p.plan_id)}`}>Research plan: {threadTitle(p.brief)}</a></p>)}
            {a.explorations.map((x) => <p key={x.exploration_id}><a href={`#/agent/exploration/${encodeURIComponent(x.exploration_id)}`}>Calculation: {threadTitle(x.question)}</a></p>)}
          </article>
        ))}
      </>
    )
    : empty ? (
      <>
        <h2>What do you want to know?</h2>
        <p className="ag-lead">{canAsk || !readOnly ? "Pick an example or write your own question below." : "Pick a chat on the left to read it."}</p>
        {!readOnly && (
          <ul className="ag-start" aria-label="Example questions">
            {EXAMPLES.map((e) => <li key={e.text}><button type="button" disabled={!canAsk} onClick={() => prefill(e.text, e.mode)}><span>{e.text}</span><small>{e.result}</small></button></li>)}
          </ul>
        )}
      </>
    )
    : chatId !== null && threadId !== chatId ? (chat.loadError ? <p className="error-text" role="alert">{chat.loadError}</p> : <p className="ag-lead loading" role="status">Loading the chat…</p>)
    : (
      <>
        <ChatView chat={chat} {...actions} onAudit={setAudited} />
        {chat.loadError && <p className="error-text" role="alert">{chat.loadError}</p>}
      </>
    );

  // ---- The side panel: the steps and sources of the newest answer, or of the one whose source was picked
  const pickedTurn = (picked && isChat && chat.turns.find((t) => t.turn_id === picked.turn)) || lastTurn;
  const pickedExploration = useExploration(pickedTurn?.exploration_id ?? null).data ?? null;
  const live: Step[] = chat.streamReads.length > 0 || chat.streamStatus ? [
    ...stepsOf({ turn_id: "", thread_id: "", route: "read", status: "done", question: "", standalone_question: "", reason: "", capability: null, result: null, narrative: null,
      narrative_unverified: [], error: null, exploration_id: null, plan_id: null, desk_chat_id: null, desk_turn_id: null, refine_turn_id: null, skill: null, choice: null, proposal: null, assignment: null, steps: [], earlier_reads: chat.streamReads, ui_blocks: [], output_proposal: null, tainted: false }),
    { mark: "run", text: chat.streamStatus ?? "Write the answer" },
  ] : [{ mark: "run", text: "Read the question" }];
  const sources = presentId !== null ? presentSources(present) : shownExploration ? sourcesOf([], shownExploration) : pickedTurn && !(isChat && chat.asking !== null) ? sourcesOf(readsOf(pickedTurn), pickedExploration) : isChat ? sourcesOf(chat.streamReads) : [];
  const calculation = shownExploration ?? lastExploration;
  const steps = refineId !== null ? <RefineStage refine={refine} canEdit={refineCtl.undo} idPrefix="agent-stage" />
    : presentId !== null ? <PresentRecord p={present} canEdit={canAsk} onPick={() => { if (!window.matchMedia(PANEL_DOCKED).matches) hidePanel(); }} />
    : document === "agents" ? <p className="ag-lead">Two agents that run by themselves. Each only proposes; a person decides.</p>
    : document === "tasks" ? <p className="ag-lead">ARP drafts a plan from a task file. Nothing runs before a person approves it.</p>
    : document ? <p className="ag-lead">Pick a presentation to see its slides here.</p>
    : shownPlan ? <><StepList steps={planSteps(shownPlan, changed !== null)} /><PlanRecord plan={shownPlan} /></>
    : making !== null ? <StepList steps={[{ mark: "run", text: making.mode === "Plan" ? "Draft the plan" : "Draft the storyline" }]} />
    : isChat && chat.asking !== null ? <StepList steps={live} />
    : isChat && chat.error ? (
      <>
        <StepList steps={[chat.error.stopped ? { mark: "idle", text: "Stopped by you" } : { mark: "flag", text: "No answer", detail: "Nothing was saved" }]} />
        {chat.error.technical && <details className="ag-technical"><summary>Technical detail</summary><pre className="mono">{chat.error.technical}</pre></details>}
      </>
    )
    : shownExploration || lastTurn ? (
      <>
        <StepList steps={shownExploration ? explorationSteps(shownExploration) : stepsOf(lastTurn!, lastExploration)} />
        {calculation && calculation.status === "done" && (
          <CalculationRecord key={calculation.id} id={calculation.id} busy={busy} canAsk={canAsk} act={act} onAsk={(q) => prefill(q)} />
        )}
        {lastTurn && (
          <Fold title="Why this answer">
            {() => (
              <>
                <p>{lastTurn.reason}</p>
                {lastTurn.standalone_question !== lastTurn.question && <p>Read as: {lastTurn.standalone_question}</p>}
                {lastTurn.skill && <p>Skill: {lastTurn.skill}</p>}
              </>
            )}
          </Fold>
        )}
        {isChat && lastTurn?.thread_id && (
          <Fold title="Board">
            {() => (
              <>
                <div className="ag-next ag-board-actions">
                  <button
                    type="button"
                    className="secondary ag-btn"
                    onClick={() => void act(() => downloadBoardFile("chat", lastTurn.thread_id, "md"), "Could not export board as Markdown")}
                  >
                    Export Markdown
                  </button>
                  <button
                    type="button"
                    className="secondary ag-btn"
                    onClick={() => void act(() => downloadBoardFile("chat", lastTurn.thread_id, "html"), "Could not export board as HTML")}
                  >
                    Export HTML
                  </button>
                </div>
                <AgentBoard key={lastTurn.thread_id} kind="chat" planId={lastTurn.thread_id} planStatus={lastTurn.status} idPrefix="agent-chat-board" />
              </>
            )}
          </Fold>
        )}
      </>
    ) : <NoSteps />;
  const ownStage = refineId !== null;
  const selection = useMemo<PanelSelection>(() => {
    if (document && pageSel) return pageSel;
    const pane = (id: string, label: string) => ({ id, label, content: <PanelHost id={`agent-${id}`} className="ag-pane" /> });
    return {
      title: "Canvas, steps & sources",
      tabs: {},
      panes: ownStage || document
        ? [pane("steps", "Document")]
        : [pane("canvas", "Canvas"), pane("steps", "Steps"), pane("sources", "Sources")],
    };
  }, [document, pageSel, ownStage]);
  useContextSelection(selection);

  const activeTurnBlocks = useMemo(
    () => ((pickedTurn as (typeof pickedTurn & { ui_blocks?: UiBlock[] }) | undefined)?.ui_blocks ?? []),
    [pickedTurn],
  );
  const canvasBlocks = pinnedBlocks;
  const exportBlocks = pinnedBlocks.length > 0 ? pinnedBlocks : activeTurnBlocks;
  const canvasProv = ((pickedTurn?.result as { provenance?: ProvenanceSummary } | undefined)?.provenance) ?? null;
  const deliverableFormats: { fmt: TurnFileFormat; label: string }[] = [
    { fmt: "pdf", label: "PDF (.pdf)" },
    { fmt: "docx", label: "Word (.docx)" },
    { fmt: "pptx", label: "PowerPoint (.pptx)" },
    { fmt: "xlsx", label: "Excel (.xlsx)" },
    { fmt: "html", label: "HTML (.html)" },
    { fmt: "md", label: "Markdown (.md)" },
    { fmt: "csv", label: "CSV (.csv)" },
    { fmt: "json", label: "JSON (.json)" },
  ];

  const boxError = refine.doc ? refine.error : presentId !== null ? present.error : null;
  return (
    <div className="page agent-page ag-page">
      <ScreenHead title={title} aside={(phone && onList) || !panelShown ? (
        <>
          {phone && onList && <button type="button" className="secondary" onClick={onList}>Chats and search</button>}
          {!panelShown && <button type="button" className="secondary" data-opens-panel="" onClick={() => showPanel()}>Canvas &amp; steps</button>}
        </>
      ) : undefined} />
      <section className={`ag-conv${rfp !== null ? " ag-doc" : ""}${scroll.edge.less ? " less" : ""}${scroll.edge.more ? " more" : ""}`} ref={scroll.scroller} onScroll={scroll.onScroll} tabIndex={0} aria-label="Conversation">
        <div ref={scroll.content} className="ag-col">
          <Suspense fallback={<p className="ag-lead loading" role="status">Loading…</p>}>{conversation}</Suspense>
          {making !== null && <article className="ag-turn"><Question text={making.brief} /><p className="ag-work" role="status">{making.mode === "Plan" ? "ARP is drafting the plan." : "ARP is drafting the storyline."}</p></article>}
          {error && <p className="error-text" role="alert">{error}</p>}
        </div>
      </section>
      <div className="ag-foot">
        {scroll.jump && <button type="button" className="secondary ag-btn ag-jump" onClick={scroll.toLatest}>Jump to latest</button>}
        {[boxError, chat.missed, elsewhere].map((text, i) => text && <p key={i} className="error-text ag-box-error" role="alert">{text}</p>)}
        {document !== "agents" && document !== "tasks" && (
          <Composer copy={copy} compact={rfp !== null} mode={fixed ? null : mode} onMode={(m) => { setMode(m); setSeed(null); }} input={input} text={chat.draft} onText={chat.setDraft}
            maxLength={changed !== null ? 2000 : fixed ? undefined : MAX_LENGTH[mode]} readOnly={readOnly} closed={closed} sending={sending} canSend={canSend} onSend={() => void send()}
            onStop={asking ? () => void chat.stop() : undefined}
            options={!fixed && !readOnly ? (
              mode === "Present" ? <PresentOptions draft={draft} onChange={setDraft} disabled={sending} />
                : mode === "Ask" ? (
                  <select
                    aria-label="Output format"
                    className="ag-format-select"
                    value={chat.outputFormat}
                    onChange={(e) => chat.setOutputFormat(e.target.value as OutputFormatId)}
                    disabled={sending}
                  >
                    {OUTPUT_FORMATS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
                  </select>
                ) : undefined
            ) : undefined} />
        )}
      </div>
      <PanelPortal id="agent-canvas">
        <ErrorBoundary resetKey={address}>
          <ProvenanceBar provenance={canvasProv} />
          {pickedTurn && (
            <div className="ag-next ag-board-actions" role="group" aria-label="Export deliverable">
              <Menu className="secondary ag-btn" label={<><Icon name="Download" />Export deliverable</>} align="left">
                {deliverableFormats.map(({ fmt, label }) => (
                  <MenuItem
                    key={fmt}
                    onClick={() => void act(async () => {
                      const chartImages = await rasterizeDashboardBlocks(exportBlocks, canvasCharts);
                      const firstChart = Object.values(canvasCharts)[0] ?? null;
                      await downloadTurnFile(pickedTurn, fmt, undefined, {
                        outputFormat: canvasFormat ?? (chat.outputFormat !== "auto" ? chat.outputFormat : null),
                        chartType: firstChart,
                        chartImages,
                      });
                    }, `Could not export ${fmt.toUpperCase()}`)}
                  >
                    {label}
                  </MenuItem>
                ))}
              </Menu>
            </div>
          )}
          {canvasBlocks.length > 0 ? (
            <UiBlockRenderer
              blocks={canvasBlocks}
              proposal={(pickedTurn as (typeof pickedTurn & { output_proposal?: OutputProposal | null }) | null)?.output_proposal ?? null}
              selectedFormat={canvasFormat ?? undefined}
              chartOverrides={canvasCharts}
              onSelectFormat={(fmt) => setCanvasFormat(fmt)}
              onChartChange={(id, chartType) => setCanvasCharts((prev) => ({ ...prev, [id]: chartType }))}
              onAsk={canAsk ? (q) => prefill(q) : undefined}
            />
          ) : (
            <p className="ag-lead">Pin a chart, table, scenario lens, or action card from the conversation to collect and inspect it here.</p>
          )}
          {isChat && lastTurn?.thread_id && (
            <Fold title="Canvas board">
              {() => (
                <>
                  <div className="ag-next ag-board-actions">
                    <button
                      type="button"
                      className="secondary ag-btn"
                      onClick={() => void act(() => downloadBoardFile("chat", lastTurn.thread_id, "md"), "Could not export board as Markdown")}
                    >
                      Export Markdown
                    </button>
                    <button
                      type="button"
                      className="secondary ag-btn"
                      onClick={() => void act(() => downloadBoardFile("chat", lastTurn.thread_id, "html"), "Could not export board as HTML")}
                    >
                      Export HTML
                    </button>
                  </div>
                  <AgentBoard key={lastTurn.thread_id} kind="chat" planId={lastTurn.thread_id} planStatus={lastTurn.status} idPrefix="agent-canvas-board" />
                </>
              )}
            </Fold>
          )}
        </ErrorBoundary>
      </PanelPortal>
      <PanelPortal id="agent-steps"><ErrorBoundary resetKey={address}>{steps}</ErrorBoundary></PanelPortal>
      <PanelPortal id="agent-sources">
        <SourceList sources={sources} picked={picked?.i ?? 0} onPick={(i) => setPicked({ turn: pickedTurn?.turn_id ?? "", i })}
          onOpen={(s) => { setOpened(s); if (!window.matchMedia(PANEL_DOCKED).matches) hidePanel(); }} />
      </PanelPortal>
    </div>
  );
}

/** What ARP ran for a calculation: the code, its board, and the result as a small page of its own. */
function CalculationRecord({ id, busy, canAsk, act, onAsk }: {
  id: string; busy: boolean; canAsk: boolean; act: (fn: () => Promise<unknown>) => Promise<boolean>; onAsk: (question: string) => void;
}) {
  const queryClient = useQueryClient();
  const { data: e } = useExploration(id);
  useFocusAfter(busy, "agent-show-miniapp");
  if (!e) return null;
  return (
    <>
      <h3>Code</h3>
      <pre className="mono ag-code" aria-label="The code of the calculation" tabIndex={0}>{e.code}</pre>
      {canAsk && (
        <button id="agent-show-miniapp" type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy}
          onClick={() => void act(async () => queryClient.setQueryData(queryKeys.exploration(id), await api.createMiniapp(id)))}>{miniappAction(e)}</button>
      )}
      {e.miniapp_html != null && <MiniAppFrame key={e.id} title={`Mini-app: ${e.question}`} html={e.miniapp_html} asks={e.miniapp_asks ?? []} onAsk={onAsk} />}
      <Fold title="Board">{() => <AgentBoard kind="exploration" planId={e.id} planStatus={e.status} idPrefix="agent-board" />}</Fold>
    </>
  );
}
