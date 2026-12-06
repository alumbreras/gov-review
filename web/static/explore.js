// Act explorer: a map of every act by meaning (embeddings + t-SNE) and search by topic.
// Loaded before the main script of index.html; uses its helpers ($, esc, api, L, LANG) only when called.
// Strings: same languages as I18N in index.html (EN, ES); a new language adds a block here too.
const XI18N={
 en:{tab:'Explore',title:'Explore acts by topic',lead:'Each dot is an act; acts about similar things sit close together. Distances between distant groups mean little: the map is for browsing.',
  onMap:(n,t)=>`${n} of ${t} acts on the map`,build:'Add new acts to the map',building:(n,t)=>`Adding acts to the map… ${n} of ${t}`,drawing:'Drawing the map…',
  colorBy:'Colour by',jurisdiction:'Jurisdiction',type:'Type',priority:'Priority',year:'Year',show:'Show',other:'Other',
  high:'high',medium:'medium',low:'low',unknown:'unknown',search:'Search by topic',searchPh:'e.g. paid leave for caring for relatives',
  go:'Search',clear:'Clear',nearest:'Closest acts',similarity:'similarity',queryNote:'The query is placed near its closest acts (an approximation).',
  empty:'No acts on the map yet.',reset:'Double-click to zoom in (Shift + double-click to reset); Ctrl/⌘ + scroll to zoom; drag to move. Search results are also listed below the map.',error:'Error',open:'Open the act →'},
 es:{tab:'Explorar',title:'Explorar normas por tema',lead:'Cada punto es una norma; las que tratan de cosas parecidas quedan cerca. Las distancias entre grupos lejanos significan poco: el mapa sirve para navegar.',
  onMap:(n,t)=>`${n} de ${t} normas en el mapa`,build:'Añadir normas nuevas al mapa',building:(n,t)=>`Añadiendo normas al mapa… ${n} de ${t}`,drawing:'Dibujando el mapa…',
  colorBy:'Color por',jurisdiction:'Jurisdicción',type:'Tipo',priority:'Prioridad',year:'Año',show:'Mostrar',other:'Otras',
  high:'alta',medium:'media',low:'baja',unknown:'desconocida',search:'Buscar por tema',searchPh:'p. ej. permisos para cuidar de familiares',
  go:'Buscar',clear:'Limpiar',nearest:'Normas más cercanas',similarity:'similitud',queryNote:'La búsqueda se sitúa junto a sus normas más cercanas (es una aproximación).',
  empty:'Todavía no hay normas en el mapa.',reset:'Doble clic para acercar (Mayús + doble clic para volver); Ctrl/⌘ + rueda para el zoom; arrastrar para mover. Los resultados de la búsqueda también aparecen bajo el mapa.',error:'Error',open:'Abrir la norma →'},
};
// Validated categorical palette (dataviz reference instance), light and dark steps; fixed order, never cycled.
const XPAL={light:['#257de0','#f47230','#00b894','#f2a600','#ee7fac','#008a17','#6a4ce2','#ec4647'],
  dark:['#338ced','#e76624','#00a888','#d28e05','#e24d8b','#0aac23','#9887ef','#eb6263']};
const XRAMP={light:['#1757ac','#2370cd','#519ced','#84b9f3'],dark:['#84b9f3','#519ced','#2370cd','#1b64be']};
const XOTHER='#9c9c9c', XKEY={jurisdiction:p=>p.jurisdiction||'?',type:p=>p.act_type||'?',
  priority:p=>p.priority||'unknown',year:p=>(p.pub_date||'?').slice(0,4)};
const XORDINAL={priority:['high','medium','low','unknown']};

let XS=null, XFRAME=0;   // page state; pending animation frame
addEventListener('resize',()=>{if($('#x-map'))xDraw()});
// Redraw at most once per frame: mousemove and drag fire far more often than the screen refreshes.
function xRedraw(){if(!XFRAME)XFRAME=requestAnimationFrame(()=>{XFRAME=0;xDraw()})}

async function explorePage(){
  const T=XI18N[LANG]||XI18N.en, d=await api('/api/explore');
  const dark=matchMedia('(prefers-color-scheme:dark)').matches;
  XS={T,d,pts:d.points,by:'jurisdiction',show:new Set(['high','medium']),view:{s:1,x:0,y:0},hover:null,found:null,dark};
  $('#main').innerHTML=`<div class="card stack"><h1 style="font-size:22px;margin:0">${esc(T.title)}</h1>
   <p class="small muted" style="margin:0">${esc(T.lead)}</p>
   <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center"><span class="small" id="x-cov"></span>
    <button id="x-build">${esc(T.build)}</button><span class="small muted" id="x-state"></span></div>
   <form id="x-q" style="display:flex;gap:8px;flex-wrap:wrap"><input id="x-qi" maxlength="200" style="flex:1;min-width:220px"
    placeholder="${esc(T.searchPh)}" aria-label="${esc(T.search)}"><button class="primary">${esc(T.go)}</button>
    <button type="button" id="x-clear">${esc(T.clear)}</button></form>
   <div style="display:flex;gap:14px;flex-wrap:wrap;align-items:center" class="small">
    <label>${esc(T.colorBy)} <select id="x-by">${['jurisdiction','type','priority','year'].map(k=>`<option value="${k}">${esc(T[k])}</option>`).join('')}</select></label>
    <span>${esc(T.show)}: ${['high','medium','low'].map(p=>`<label><input type="checkbox" data-p="${p}"${XS.show.has(p)?' checked':''}> ${esc(T[p])}</label>`).join(' ')}</span></div>
   <div id="x-legend" class="small" style="display:flex;gap:12px;flex-wrap:wrap"></div>
   <div style="position:relative"><canvas id="x-map" style="width:100%;height:min(70vh,640px);display:block;border:1px solid var(--line);border-radius:8px;cursor:crosshair"></canvas>
    <div id="x-tip" class="small" style="position:absolute;pointer-events:none;display:none;max-width:340px;background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:6px 9px;box-shadow:0 2px 8px #0002"></div></div>
   <p class="small muted" style="margin:0">${esc(T.reset)}</p><div id="x-found"></div></div>`;
  $('#x-by').onchange=e=>{XS.by=e.target.value;xColors();xDraw()};
  document.querySelectorAll('[data-p]').forEach(c=>c.onchange=()=>{c.checked?XS.show.add(c.dataset.p):XS.show.delete(c.dataset.p);xDraw()});
  $('#x-build').onclick=xBuild; $('#x-q').onsubmit=e=>{e.preventDefault();xSearch($('#x-qi').value)};
  $('#x-clear').onclick=()=>{XS.found=null;XS.view={s:1,x:0,y:0};$('#x-found').innerHTML='';$('#x-qi').value='';xDraw()};
  xCoverage(); xColors(); xBind(); xDraw();
  if(d.build.running)xPoll();
}

function xCoverage(){const {T,d}=XS;$('#x-cov').textContent=T.onMap(num(d.points.length),num(d.total_acts));
  $('#x-state').textContent=d.build.error?`${T.error}: ${d.build.error}`:'';
  if(!d.points.length)$('#x-found').innerHTML=`<p class="muted">${esc(T.empty)}</p>`}

// Colour follows the category, computed once over all acts, so filtering never repaints the survivors.
function xColors(){
  const {by,pts,dark,T}=XS, key=XKEY[by], n={};
  pts.forEach(p=>n[key(p)]=(n[key(p)]||0)+1);
  let cats=Object.keys(n), color={};
  if(XORDINAL[by]||by==='year'){
    cats=XORDINAL[by]?XORDINAL[by].filter(c=>n[c]):cats.sort().reverse();
    const ramp=XRAMP[dark?'dark':'light'];
    cats.forEach((c,i)=>color[c]=c==='unknown'||c==='?'?XOTHER:ramp[Math.min(i,ramp.length-1)]);
  }else{
    cats.sort((a,b)=>n[b]-n[a]);
    const pal=XPAL[dark?'dark':'light'];
    cats.forEach((c,i)=>color[c]=i<pal.length-1?pal[i]:XOTHER);    // 8th slot onwards folds into Other
  }
  XS.color=p=>color[key(p)]||XOTHER;
  const shown=cats.slice(0,XORDINAL[by]||by==='year'?cats.length:7), rest=cats.length-shown.length;
  const label=c=>by==='priority'?(T[c]||c):c;
  $('#x-legend').innerHTML=shown.map(c=>`<span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${color[c]};margin-right:5px"></span>${esc(label(c))} <span class="muted">${num(n[c])}</span></span>`).join('')
    +(rest>0?`<span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${XOTHER};margin-right:5px"></span>${esc(T.other)} <span class="muted">${num(cats.slice(shown.length).reduce((t,c)=>t+n[c],0))}</span></span>`:'');
}

function xVisible(p){return XS.show.has(p.priority)||!['high','medium','low'].includes(p.priority)&&XS.show.size===3}

// screen = a + data * unit * s + offset: a centres the square map, s and offset come from zoom and drag.
function xScreen(cv){const r=cv.getBoundingClientRect(),pad=14,w=r.width-2*pad,h=r.height-2*pad,u=Math.min(w,h);
  const ax=pad+(w-u)/2, ay=pad+(h-u)/2, {s,x,y}=XS.view;
  return {r,ax,ay,u,f:(dx,dy)=>[ax+dx*u*s+x,ay+dy*u*s+y]}}

function xDraw(){
  const cv=$('#x-map'); if(!cv)return;
  const dpr=devicePixelRatio||1, {r,f}=xScreen(cv);
  cv.width=r.width*dpr; cv.height=r.height*dpr;
  const g=cv.getContext('2d'); g.scale(dpr,dpr);
  const css=getComputedStyle(document.documentElement), surface=css.getPropertyValue('--panel').trim()||'#fff';
  g.fillStyle=surface; g.fillRect(0,0,r.width,r.height);
  const near=XS.found?new Set(XS.found.neighbours.map(n=>n.id)):null;
  XS.drawn=[];
  for(const p of XS.pts){
    if(!xVisible(p))continue;
    const [x,y]=f(p.x,p.y), hit=near?.has(p.id);
    if(x<-5||y<-5||x>r.width+5||y>r.height+5)continue;
    g.globalAlpha=near&&!hit?0.18:0.9;
    g.beginPath(); g.arc(x,y,hit?5.5:3,0,7); g.fillStyle=XS.color(p); g.fill();
    if(hit||XS.hover===p){g.lineWidth=2;g.strokeStyle=surface;g.stroke();g.beginPath();g.arc(x,y,(hit?5.5:3)+2,0,7);g.strokeStyle=css.getPropertyValue('--ink').trim();g.lineWidth=1;g.stroke()}
    XS.drawn.push([x,y,p]);
  }
  g.globalAlpha=1;
  const q=XS.found?.position;
  if(q){const [x,y]=f(q.x,q.y), ink=css.getPropertyValue('--ink').trim();
    g.strokeStyle=ink; g.lineWidth=2; g.beginPath(); g.moveTo(x-8,y);g.lineTo(x+8,y);g.moveTo(x,y-8);g.lineTo(x,y+8);g.stroke();
    g.font='600 13px system-ui,sans-serif'; g.fillStyle=ink; g.fillText('“'+XS.found.query.slice(0,40)+'”',x+11,y-9)}
}

function xNearest(px,py){let best=null,bd=10*10;
  for(const [x,y,p] of XS.drawn||[]){const dd=(x-px)**2+(y-py)**2;if(dd<bd){bd=dd;best=p}}return best}

function xBind(){
  const cv=$('#x-map'), tip=$('#x-tip'); let drag=null, nav=null;
  cv.onmousemove=e=>{const r=cv.getBoundingClientRect(),px=e.clientX-r.left,py=e.clientY-r.top;
    if(drag){const dx=px-drag.x,dy=py-drag.y;if(!drag.moved&&Math.hypot(px-drag.x0,py-drag.y0)<4)return;
      drag.moved=true;XS.view.x+=dx;XS.view.y+=dy;drag.x=px;drag.y=py;tip.style.display='none';xRedraw();return}
    const p=xNearest(px,py); if(p!==XS.hover){XS.hover=p;xRedraw()}
    if(!p){tip.style.display='none';cv.style.cursor='crosshair';return}
    cv.style.cursor='pointer';xTip(p,px,py,false)};
  cv.onmouseleave=()=>{drag=null;if(XS.touch)return;XS.hover=null;tip.style.display='none';xDraw()};   // touch: tapping the link leaves the canvas
  // Touch: a tap shows the act with a link to open it (there is no hover); a mouse click opens it directly.
  cv.onpointerdown=e=>{XS.touch=e.pointerType!=='mouse'};
  cv.onmousedown=e=>{const r=cv.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;drag={x,y,x0:x,y0:y,moved:false}};
  // A click opens the act after a short wait, so a double click (zoom) can cancel it.
  cv.onmouseup=e=>{const moved=drag?.moved;drag=null;const p=XS.hover;
    if(XS.touch){if(!moved&&p){const r=cv.getBoundingClientRect();xTip(p,e.clientX-r.left,e.clientY-r.top,true)}return}
    if(!moved&&p&&e.detail===1)nav=setTimeout(()=>{location.hash='#/a/'+encodeURIComponent(p.id)},260)};
  cv.ondblclick=e=>{clearTimeout(nav);const r=cv.getBoundingClientRect();
    e.shiftKey?(XS.view={s:1,x:0,y:0},xDraw()):xZoomAt(e.clientX-r.left,e.clientY-r.top,2)};
  // Plain wheel scrolls the page; Ctrl/⌘ + wheel (or a pinch) zooms, so the map never traps the page.
  cv.onwheel=e=>{if(!e.ctrlKey&&!e.metaKey)return;e.preventDefault();const r=cv.getBoundingClientRect();
    xZoomAt(e.clientX-r.left,e.clientY-r.top,e.deltaY<0?1.25:0.8)};
}

// The act under the pointer; `pinned` (touch) keeps it open and clickable, with a link to the act.
function xTip(p,px,py,pinned){
  const tip=$('#x-tip'),w=$('#x-map').getBoundingClientRect().width;
  tip.innerHTML=`<b>${esc(p.title)}</b><br><span class="muted">${esc(p.act_type||'')} · ${esc(p.jurisdiction||'')} · ${esc(p.pub_date||'')}</span>`+
    (pinned?`<br><a href="#/a/${encodeURIComponent(p.id)}">${esc(XS.T.open)}</a>`:'');
  tip.style.pointerEvents=pinned?'auto':'none'; tip.style.display='block';
  tip.style.left=Math.max(0,Math.min(px+14,w-350))+'px'; tip.style.top=(py+14)+'px'}

function xZoomAt(px,py,k){const {ax,ay}=xScreen($('#x-map')),v=XS.view,s=Math.min(Math.max(v.s*k,1),40),kk=s/v.s;
  v.x=px-ax-(px-ax-v.x)*kk; v.y=py-ay-(py-ay-v.y)*kk; v.s=s; xDraw()}    // the point under the cursor stays put

// Zoom on the query and the neighbours of its own area; neighbours elsewhere stay highlighted.
function xFocus(){
  const f=XS.found, ids=new Set(f.neighbours.map(n=>n.id)), q=f.position;
  const ps=XS.pts.filter(p=>ids.has(p.id)&&(!q||Math.hypot(p.x-q.x,p.y-q.y)<0.15)).map(p=>[p.x,p.y]);
  if(q)ps.push([q.x,q.y]); if(!ps.length)return xDraw();
  const xs=ps.map(p=>p[0]),ys=ps.map(p=>p[1]),cx=(Math.min(...xs)+Math.max(...xs))/2,cy=(Math.min(...ys)+Math.max(...ys))/2;
  const span=Math.max(Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys),0.12);
  const {r,ax,ay,u}=xScreen($('#x-map')), s=Math.min(Math.max(1/(span*1.3),1),40);
  XS.view={s,x:r.width/2-ax-cx*u*s,y:r.height/2-ay-cy*u*s}; xDraw()}

async function xSearch(q){
  const {T}=XS; if(!q.trim())return;
  try{XS.found=await api('/api/explore/search?q='+encodeURIComponent(q))}catch(e){$('#x-found').innerHTML=`<p class="ko">${esc(T.error)}: ${esc(e.message)}</p>`;return}
  const byId=Object.fromEntries(XS.pts.map(p=>[p.id,p]));
  $('#x-found').innerHTML=`<h3 style="margin:6px 0">${esc(T.nearest)}</h3><p class="small muted" style="margin:0 0 6px">${esc(T.queryNote)}</p>
   <ol class="small" style="margin:0;padding-left:20px">${XS.found.neighbours.map(n=>{const p=byId[n.id]||{};
    return `<li><a href="#/a/${esc(n.id)}">${esc(p.title||n.id)}</a> <span class="muted">· ${esc(p.act_type||'')} · ${esc(p.pub_date||'')} · ${esc(T.similarity)} ${num(Math.round(n.similarity*100))}%</span></li>`}).join('')}</ol>`;
  xFocus();
}

async function xBuild(){
  const {T}=XS;
  try{XS.d.build=await api('/api/explore/build',{method:'POST'})}catch(e){$('#x-state').textContent=`${T.error}: ${e.message}`;return}
  xPoll();
}

// Polls the light status while a build runs; the whole map is fetched once, at the end.
function xPoll(){
  const {T}=XS; $('#x-build').disabled=true; const b=XS.d.build;
  $('#x-state').textContent=b.phase==='layout'?T.drawing:T.building(num(b.embedded||0),num(b.total||0));
  POLL=setTimeout(async()=>{
    try{const st=await api('/api/explore/status'); if(!$('#x-map'))return;   // the user left the page
      XS.d.build=st; if(st.running)return xPoll();
      const d=await api('/api/explore'); if(!$('#x-map'))return;
      XS.d=d;XS.pts=d.points;xCoverage();xColors();xDraw()}
    catch(e){if($('#x-state'))$('#x-state').textContent=`${T.error}: ${e.message}`}
    finally{const b=$('#x-build');if(b&&!XS.d.build.running)b.disabled=false}},2000);
}
