import "../../styles/themeBuilder.css";
import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { LoadError } from "../../components/LoadError";
import { ScreenHead } from "../../components/ScreenHead";
import { LeftPane } from "../../components/workbench/WorkbenchShell";
import { isNotFound } from "../../lib/apiError";
import { ActivitiesStep } from "./ActivitiesStep";
import { parseAddress, screenTitle } from "./address";
import { CompaniesStep } from "./CompaniesStep";
import { FindTheme } from "./FindTheme";
import { GraphStep } from "./GraphStep";
import { lastTheme, rememberTheme } from "./lastTheme";
import { Loading } from "./parts";
import { OverviewPage } from "./OverviewPage";
import type { SendUniverse } from "../../components/SendPanel";
import { ResultsStep } from "./ResultsStep";
import { SchemaStep } from "./SchemaStep";
import { paneTheme, ThemeLabNav } from "./ThemeLabNav";
import { ThemesRadar } from "./ThemesRadar";
import { refOf, useThemeState } from "./themeApi";

/** Theme Lab: Themes & Radar and the five steps from a theme graph to approved ratings. The address says which step of which theme.
 * `shown` is the address the app has let through: while a form with unsaved changes asks before leaving, it is still the form's. */
export function ThemeLab({ shown, onSendUniverse }: { shown?: { pathname: string; search: string }; onSendUniverse: SendUniverse }) {
  const here = useLocation();
  const { pathname, search } = shown ?? here;
  const address = parseAddress(pathname, search);
  const ref = address.screen === "start" || address.screen === "find" ? null : address.theme;
  // The pane keeps the last theme on Themes & Radar, as Argus View keeps its extraction.
  const inPane = address.screen === "start" ? lastTheme() : ref;
  const state = useThemeState(inPane, pathname);
  const theme = (ref && state.data) ?? null;
  useEffect(() => { if (theme) rememberTheme(refOf(theme)); }, [theme]);
  const key = ref ? `${ref.taxonomyId}/${ref.version}` : "new"; // another theme starts with nothing picked or typed
  return (
    <>
      <LeftPane><ThemeLabNav address={address} {...paneTheme(inPane, state)} /></LeftPane>
      {address.screen === "start" ? <ThemesRadar />
        : address.screen === "find" ? <FindTheme address={address} />
        : ref && !theme ? (
          <div className="tb-page">
            <ScreenHead title={screenTitle(address.screen)} />
            {!state.isError ? <Loading />
              : isNotFound(state.error) ? <p>This theme does not exist. <a href="#/rdLab">Back to Themes &amp; Radar</a></p>
              : <LoadError what="The theme" error={state.error} />}
          </div>
        )
        : address.screen === "overview" ? <OverviewPage key={key} theme={theme} />
        : address.screen === "graph" ? <GraphStep key={key} address={address} theme={theme} />
        : address.screen === "activities" ? <ActivitiesStep key={key} theme={theme} />
        : address.screen === "schema" ? <SchemaStep key={key} theme={theme} />
        : address.screen === "companies" ? <CompaniesStep key={key} theme={theme} />
        : <ResultsStep key={key} theme={theme} onSendUniverse={onSendUniverse} />}
    </>
  );
}
