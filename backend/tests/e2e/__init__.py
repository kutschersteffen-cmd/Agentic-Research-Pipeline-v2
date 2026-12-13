"""Browser tests against the running app (see backend/scripts/e2e_stack.sh)."""

# The context panel (spec context-panel) is open by default from 1600 px and takes 440 px of the page, as the stored preference says.
# Tests of page layouts, and of controls the panel would lie over, start with it closed; a test of the panel itself opens it.
PANEL_CLOSED = "localStorage.setItem('arp.ctxPanel', '{\"width\":440,\"open\":false}')"
