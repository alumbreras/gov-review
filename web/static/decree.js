// Parliamentary status of decree-laws (decree_laws.py, issue #32): a chip in the list and a note on the act page.
// Loaded before the main script of index.html; uses its helpers (esc, L, LANG, longDate) only when called.
// Strings: same languages as I18N in index.html (EN, ES); a new language adds a block here too.
const DI18N={
 en:{pending:'No Congress vote found yet',validated:'Validated by the Congress',repealed:'Repealed by the Congress',
  pendingNote:d=>`Published ${d} day${d===1?'':'s'} ago. The Congress must validate or repeal it within 30 days of its promulgation (Constitution, art. 86); no decision has appeared in the gazettes read so far.`,
  lateNote:d=>`Published ${d} days ago: the 30 days for the Congress (Constitution, art. 86) have passed. Its decision may be in a gazette not read yet; check the official text.`,
  decisionOf:{validated:'This resolution publishes the Congress validation of',repealed:'This resolution publishes the Congress repeal of'},
  thatDecree:'the decree-law',notRead:'(decree-law not in the database)'},
 es:{pending:'Sin votación del Congreso aún',validated:'Convalidado por el Congreso',repealed:'Derogado por el Congreso',
  pendingNote:d=>`Publicado hace ${d} día${d===1?'':'s'}. El Congreso debe convalidarlo o derogarlo en los 30 días siguientes a su promulgación (Constitución, art. 86); en los boletines leídos aún no consta ninguna decisión.`,
  lateNote:d=>`Publicado hace ${d} días: ya han pasado los 30 días que tiene el Congreso (Constitución, art. 86). Su decisión puede estar en un boletín aún no leído; consulta el texto oficial.`,
  decisionOf:{validated:'Esta resolución publica la convalidación por el Congreso de',repealed:'Esta resolución publica la derogación por el Congreso de'},
  thatDecree:'el real decreto-ley',notRead:'(el real decreto-ley no está en la base)'},
};
const DCLASS={pending:'c-warn',validated:'c-pos',repealed:'c-neg'};
const dT=()=>DI18N[LANG]||DI18N.en;
// A chip for a decree-law's state; nothing for other acts.
function dlChip(a){const s=(a.decree_law||{}).state;return DCLASS[s]?`<span class="chip ${DCLASS[s]}">${esc(dT()[s])}</span>`:''}
// The page note: the Congress decisions with their links, the 30-day rule while pending, or the decree a ruling is about.
function dlBox(a){
  const d=a.decree_law, T=dT();
  if(!d)return '';
  const p=h=>`<p class="small" style="margin:6px 0 0">${h}</p>`;
  if(d.decision)return p(`${esc(T.decisionOf[d.decision]||'')} ${d.of?`<a href="#/a/${esc(d.of)}">${esc(T.thatDecree)}</a>`:esc(T.thatDecree+' '+T.notRead)}.`);
  if(d.state==='pending'){const days=Math.floor((Date.now()-new Date(a.pub_date+'T12:00'))/864e5);
    return Number.isFinite(days)?p(esc(days>30?T.lateNote(days):T.pendingNote(Math.max(0,days)))):''}
  return p(d.events.map(e=>`${dlChip({decree_law:{state:e.kind}})}${e.date?' '+esc(longDate(e.date)):''}${e.url?` · <a href="${esc(e.url)}" target="_blank" rel="noopener">BOE ↗</a>`:''} · <a href="#/a/${esc(e.id)}">${esc(e.id)}</a>`).join('<br>'));
}
