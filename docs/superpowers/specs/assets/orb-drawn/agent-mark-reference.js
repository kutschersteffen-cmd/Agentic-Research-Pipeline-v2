// Reference generator for the agent mark (from the prototype page). Port to TSX; keep the numbers.
// Needs: rad(deg) -> radians, UID counter. Colours come from CSS variables --l (line) and --h (core ring).
/* ---------- fine mark: hairlines only, more rings ---------- */
const FINE={
 120:{w:1,ring2:1,band:3,orbB:2,orbC:1,extra:1,ticks:1,arcs:2,dash:1,circ:[40,28],iris:"oct"},
 56:{w:1,ring2:1,band:3,orbB:1,orbC:1,extra:0,ticks:0,arcs:1,dash:1,circ:[36],iris:"circ"},
 32:{w:1.1,ring2:1,band:2,orbB:1,orbC:0,extra:0,ticks:0,arcs:1,dash:0,circ:[40],iris:"circ"},
 24:{w:1.2,ring2:0,band:2,orbB:1,orbC:0,extra:0,ticks:0,arcs:1,dash:0,circ:[],iris:"circ"},
 16:{w:1.2,ring2:0,band:1,orbB:1,orbC:0,extra:0,ticks:0,arcs:0,dash:0,circ:[42],iris:"none"}};
function fineOrb(nom,work,disp){
 disp=disp||nom;const c=FINE[nom],k=200/nom,sw=(c.w*k).toFixed(2),id="f"+(++UID);
 const C=100,pt=(r,a)=>[(C+r*Math.cos(rad(a))).toFixed(1),(C+r*Math.sin(rad(a))).toFixed(1)];
 const ar=(r,a0,a1)=>{const [x0,y0]=pt(r,a0),[x1,y1]=pt(r,a1);return `M${x0} ${y0}A${r} ${r} 0 ${a1-a0>180?1:0} 1 ${x1} ${y1}`};
 const S=(col,o,d)=>`fill="none" stroke="${col}" stroke-width="${sw}" stroke-linecap="round" opacity="${o}"${d?` stroke-dasharray="${d}"`:""}`;
 const L="var(--l)",H="var(--h)";
 const el=(rx,ry,rot,o,d)=>`<ellipse cx="100" cy="100" rx="${rx}" ry="${ry}" transform="rotate(${rot} 100 100)" ${S(L,o,d)}/>`;
 let b=`<circle cx="100" cy="100" r="94" ${S(L,.9)}/>`;
 if(c.ring2)b+=[[-150,-104],[-38,-6],[110,150]].map(([a,e])=>`<path d="${ar(89,a,e)}" ${S(L,.75)}/>`).join("");
 if(c.ticks)b+=`<path d="${ar(84,58,132)}" ${S(L,.6,"0.6 4")}/>`;
 let o=""; const bandR=[30,26,22].slice(0,c.band); o+=bandR.map((ry,i)=>el(90-i*2,ry,-16,i?0.6:0.95)).join("");
 if(c.orbB)o+=el(84,26,54,.7)+(c.orbB>1?el(84,22,54,.45):"");
 if(c.orbC)o+=el(74,40,118,.55,"22 8 6 8");
 if(c.extra)o+=el(80,50,-62,.4,"40 12 14 12")+el(72,58,148,.35,"28 16 10 16")+el(88,18,100,.45);
 b+=`<g class="rot">${o}</g>`;
 if(c.arcs)b+=`<path d="${ar(64,15,140)}" ${S(L,.7)}/><path d="${ar(64,205,285)}" ${S(L,.6)}/>`;
 if(c.arcs>1)b+=`<path d="${ar(74,-75,-12)}" ${S(L,.55)}/><path d="${ar(74,160,215)}" ${S(L,.5)}/><path d="${ar(58,300,350)}" ${S(L,.65)}/><path d="${ar(68,40,100)}" ${S(L,.4)}/>`;
 if(c.dash)b+=`<g class="rot2"><circle cx="100" cy="100" r="52" ${S(L,.6,"24 8 6 8")}/></g>`;
 b+=c.circ.map((r,i)=>`<circle cx="100" cy="100" r="${r}" ${S(L,.4+.1*i)}/>`).join("");
 if(c.iris==="oct")b+=`<polygon points="${[0,1,2,3,4,5,6,7].map(i=>pt(16,22.5+i*45).join(",")).join(" ")}" ${S(H,.95)}/><path d="${ar(23,200,300)}" ${S(H,.8)}/><path d="${ar(23,20,110)}" ${S(H,.6)}/>`;
 else if(c.iris==="circ")b+=`<circle cx="100" cy="100" r="${nom<=32?18:20}" ${S(H,.95)}/>`;
 b+=`<circle class="cr" cx="100" cy="100" r="${(Math.max(1.3,c.w*1.1)*k).toFixed(1)}" fill="${work?"var(--agent)":H}"/>`;
 return `<svg class="o2${work?" work":""}" viewBox="0 0 200 200" width="${disp}" height="${disp}" role="img" aria-label="Orb mark, ${nom} px">${b}</svg>`}
