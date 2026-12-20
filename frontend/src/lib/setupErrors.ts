const ASK = "Ask your administrator.";

// A server message that names the setting behind a feature that is not set up, and what a user is told instead.
const NOT_SET_UP: [RegExp, string][] = [
  [/use_sample_io/, "Input-output data is not set up on this server. Tick the sample data box to try it with illustrative data."],
  [/ARP_NEO4J_URI/, `The company graph is not set up on this server, so this view is not available. ${ASK}`],
  [/ARP_VALUE_CHAIN_DIR/, `Value chain data is not set up on this server. ${ASK}`],
  [/ARP_NEWS_API/, `The news feed is not connected on this server. ${ASK}`],
  [/ARP_ESG_API/, `The ESG data feed is not connected on this server. ${ASK}`],
  [/ARP_TRANSITION_BARRIER_REFRESH_ENABLED/, `Re-checking sources is switched off on this server. ${ASK}`],
];

// Holdings weights and amounts need the `holdings_reader` grant on the user (B3-02): the 403 names the grant, the user needs the sentence.
const NEEDS_HOLDINGS = `Your user has no access to holdings, so these figures are not shown. ${ASK}`;

/** An API error's detail as a user reads it: setup messages lose their setting names; everything else is unchanged. */
export function plainDetail(detail: string): string {
  if (/Requires role 'holdings_reader'/.test(detail)) return NEEDS_HOLDINGS;
  return NOT_SET_UP.find(([names]) => names.test(detail))?.[1] ?? detail;
}
