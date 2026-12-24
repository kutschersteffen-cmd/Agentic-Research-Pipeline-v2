import "./voice.css";
import { Frame, Waiting } from "../desk/DeskPage";
import { useVoice } from "./api";
import { RulesTab } from "./RulesTab";
import { VoiceGoals } from "./VoiceGoals";

const PAGE = "#/stewardiq/voice";
const FIR = "https://www.frenchsif.org/isr_esg/wp-content/uploads/FIR_Methode-Voice-GB_Interactif_08-06.pdf";

/** `#/stewardiq/voice[/rules]` (spec voice-influence): which criteria of the FIR method each goal meets, and the level and class that follow. */
export function VoicePage({ tab }: { tab?: string }) {
  const voice = useVoice();
  const rules = tab === "rules";
  return (
    <Frame title="VOICE influence">
      <nav className="tabs" aria-label="VOICE influence">
        <a href={PAGE} aria-current={rules ? undefined : "page"}>Engagements</a>
        <a href={`${PAGE}/rules`} aria-current={rules ? "page" : undefined}>Rules</a>
      </nav>
      <Waiting query={voice} />
      {voice.data && (rules ? <RulesTab {...voice.data} /> : <VoiceGoals {...voice.data} />)}
      <p className="muted vo-source">Wording and grid: <a href={FIR} target="_blank" rel="noopener noreferrer">FIR engagement assessment method VOICE, pages 10 to 19 and 28 to 32</a></p>
    </Frame>
  );
}
