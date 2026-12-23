import "./standards.css";
import { ExpectationCompanies } from "./ExpectationCompanies";
import { ExpectationForm } from "./ExpectationForm";
import { GuidelineList } from "./GuidelineList";
import { Frame, Waiting } from "./DeskPage";
import { GUIDELINES, THEMES_PAGE } from "./standards";
import { useGuidelines, useThemes } from "./standardsApi";
import { EditTheme, ThemeList, ThemePage } from "./Themes";

const TABS = [["guidelines", GUIDELINES, "Guidelines"], ["themes", THEMES_PAGE, "Themes"]];

function Guidelines({ id, view }: { id?: string; view?: string }) {
  const guidelines = useGuidelines();
  if (!guidelines.data) return <Waiting query={guidelines} />;
  if (id === "new") return <ExpectationForm />;
  if (!id) return <GuidelineList guidelines={guidelines.data} />;
  const expectation = guidelines.data.expectations.find((e) => e.id === id);
  if (!expectation) return <p>This expectation does not exist any more. <a href={GUIDELINES}>Guidelines</a></p>;
  return view === "edit" ? <ExpectationForm key={expectation.version} expectation={expectation} /> : <ExpectationCompanies expectation={expectation} />;
}

function Themes({ id, view }: { id?: string; view?: string }) {
  const themes = useThemes();
  if (!themes.data) return <Waiting query={themes} />;
  const theme = themes.data.themes.find((t) => t.id === id);
  if (!theme) return <ThemeList themes={themes.data.themes} />;
  return view === "edit" ? <EditTheme key={themes.data.version} theme={theme} version={themes.data.version} /> : <ThemePage theme={theme} />;
}

/** `#/stewardiq/standards/guidelines[/new|/<id>/edit|/<id>/companies]` and `/themes[/<id>[/edit]]` (spec engagement-desk, slice 4). */
export function StandardsPage({ params: [tab = "guidelines", id, view] }: { params: string[] }) {
  return (
    <Frame title="Standards">
      <nav className="dk-tabs" aria-label="Standards">
        {TABS.map(([name, href, label]) => <a key={name} href={href} aria-current={name === tab ? "page" : undefined}>{label}</a>)}
      </nav>
      {tab === "themes" ? <Themes id={id} view={view} /> : <Guidelines id={id} view={view} />}
    </Frame>
  );
}
