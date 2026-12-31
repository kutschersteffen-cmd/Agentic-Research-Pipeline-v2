import "../../styles/themeBuilder.css";
import { useEffect } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { LoadError } from "../../components/LoadError";
import { ScreenHead } from "../../components/ScreenHead";
import { LeftPane } from "../../components/workbench/WorkbenchShell";
import { isNotFound } from "../../lib/apiError";
import { CompaniesPage } from "../theme-lab/CompaniesPage";
import { MachinePage } from "../theme-lab/MachinePage";
import { OverviewPage } from "../theme-lab/OverviewPage";
import { SearchResultsPage } from "../theme-lab/SearchResultsPage";
import { nextHref } from "../theme-lab/tabs";
import { parseAddress, screenTitle } from "./address";
import { FindTheme } from "./FindTheme";
import { lastTheme, rememberTheme } from "./lastTheme";
import { Loading } from "./parts";
import type { SendUniverse } from "../../components/SendPanel";
import { paneTheme, ThemeLabNav } from "./ThemeLabNav";
import { refOf, useThemeState } from "./themeApi";

/** Theme Lab: the Overview of all lists and the three pages of a list: Theme Machine, Companies, and Search & Results. The address says which page of which theme.
 * `shown` is the address the app has let through: while a form with unsaved changes asks before leaving, it is still the form's. */
export function ThemeLab({ shown, onSendUniverse }: { shown?: { pathname: string; search: string }; onSendUniverse: SendUniverse }) {
  const here = useLocation();
  const { pathname, search } = shown ?? here;
  const address = parseAddress(pathname, search);
  const ref = address.screen === "start" || address.screen === "find" || address.screen === "redirect" ? null : address.theme;
  // The pane keeps the last theme on the Overview, as Argus View keeps its extraction.
  const inPane = address.screen === "start" ? lastTheme() : ref;
  const state = useThemeState(inPane, pathname);
  const theme = (ref && state.data) ?? null;
  useEffect(() => { if (theme) rememberTheme(refOf(theme)); }, [theme]);
  if (address.screen === "redirect") return <Navigate to={address.to} replace />;
  const key = ref ? `${ref.taxonomyId}/${ref.version}` : "new"; // another theme starts with nothing picked or typed
  return (
    <>
      <LeftPane><ThemeLabNav address={address} {...paneTheme(inPane, state)} /></LeftPane>
      {address.screen === "start" ? <OverviewPage />
        : address.screen === "find" ? <FindTheme address={address} />
        : ref && !theme ? (
          <div className="tb-page">
            <ScreenHead title={address.screen === "overview" ? "Overview" : screenTitle(address.screen)} />
            {!state.isError ? <Loading />
              : isNotFound(state.error) ? <p>This theme does not exist. <a href="#/rdLab">Back to Overview</a></p>
              : <LoadError what="The theme" error={state.error} />}
          </div>
        )
        : address.screen === "overview" ? (theme ? <Navigate to={nextHref(theme).slice(1)} replace /> : <OverviewPage />)
        : address.screen === "machine" ? <MachinePage key={key} address={address} theme={theme} />
        : address.screen === "companies" ? <CompaniesPage key={key} theme={theme} />
        : <SearchResultsPage key={key} theme={theme} tab={address.tab} onSendUniverse={onSendUniverse} />}
    </>
  );
}
