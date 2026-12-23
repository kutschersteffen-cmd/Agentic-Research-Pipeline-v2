// Spec flat-panes: the box audit. Usage: node boxes.js <base-url> <routes-file> <width> <height> <theme> [token]
// Prints one JSON line per route: {route, boxes:[{sel, why, w, h}]}
const { chromium } = require('playwright');
const fs = require('fs');
const [base, routesFile, W, H, theme, token = 't_approver1'] = process.argv.slice(2);
const routes = fs.readFileSync(routesFile, 'utf8').trim().split('\n');
function findBoxes() {
  const EXEMPT = 'button,input,select,textarea,kbd,code,pre,img,svg,canvas,[data-box],[aria-current],[aria-selected="true"],[aria-pressed="true"],[data-active="true"],dialog,[role=dialog],[role=menu],[role=listbox],[role=tooltip],[popover]';
  const clear = (c) => c === 'rgba(0, 0, 0, 0)' || c === 'transparent';
  const floating = (e) => { for (let a = e; a && a !== document.body; a = a.parentElement) { const cs = getComputedStyle(a); if ((cs.position === 'fixed' || cs.position === 'absolute') && (parseInt(cs.zIndex, 10) || 0) >= 1) return true; } return false; };
  const out = [];
  for (const e of document.querySelectorAll('#root *')) {
    if (e.closest('nav[aria-label="Main"]') || e.closest(EXEMPT)) continue;
    const r = e.getBoundingClientRect();
    if (r.width < 160 || r.height < 48) continue;
    const cs = getComputedStyle(e);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) continue;
    const why = [];
    if (cs.boxShadow !== 'none' && !/^(rgba?\([^)]*\)|#\w+) 0px 0px 0px [\d.]+px( inset)?$/.test(cs.boxShadow) && !floating(e)) why.push('shadow');
    const rad = parseFloat(cs.borderTopLeftRadius) || 0;
    const four = ['Top', 'Right', 'Bottom', 'Left'].every((s) => parseFloat(cs['border' + s + 'Width']) >= 1 && cs['border' + s + 'Style'] !== 'none');
    if (four && rad >= 6) why.push('frame');
    if (rad >= 4 && !clear(cs.backgroundColor)) {
      let a = e.parentElement, pb = null;
      while (a) { const c = getComputedStyle(a).backgroundColor; if (!clear(c)) { pb = c; break; } a = a.parentElement; }
      if (pb !== cs.backgroundColor) why.push('fill');
    }
    if (!why.length || floating(e) && !why.includes('shadow') && why.length === 0) continue;
    if (floating(e)) continue;
    const cls = (e.getAttribute('class') || '').trim().split(/\s+/).filter(Boolean).slice(0, 2).join('.');
    out.push({ sel: e.tagName.toLowerCase() + (cls ? '.' + cls : ''), why: why.join('+'), w: Math.round(r.width), h: Math.round(r.height) });
  }
  return out;
}
(async () => {
  const b = await chromium.launch(process.env.ARP_CHROMIUM_PATH ? { executablePath: process.env.ARP_CHROMIUM_PATH } : {});
  const ctx = await b.newContext({ viewport: { width: +W, height: +H } });
  await ctx.addInitScript(([t, k]) => { localStorage.setItem('arp.token', k); localStorage.setItem('arp.theme', t); }, [theme, token]);
  const p = await ctx.newPage();
  for (const route of routes) {
    await p.goto(base.replace(/\/$/, '') + '/' + route);
    await p.waitForLoadState('networkidle').catch(() => {});
    await p.waitForTimeout(1500);
    console.log(JSON.stringify({ route, boxes: await p.evaluate(findBoxes) }));
  }
  await b.close();
})();
