// Prep tab: lessons plus randomized quizzes per area, per-job readiness assessments, XP and streaks.
// Bank comes from app/prep.json; attempts are stored on the server (tracker/prep_scores.json).
(()=>{
const P={tracks:[],attempts:[],q:{},loaded:false,g:{},gre:null,galias:{},pr:{},packs:[],ps:{}};
let Q=null; // the running quiz
const pe=s=>document.querySelector("#v-prep "+s);
// which areas a job needs, from its requirements, gaps, domain, notes and skills
const KW={
  llm:/\b(llms?|genai|gen ai|generative|gpt|prompt|foundation models?|language models?|openai|anthropic|claude|ai\b|artificial intelligence|machine learning|ml\b)/gi,
  rag:/\b(rag|retrieval|vector|embedding|semantic search|knowledge graph|graph (db|database)s?|search)/gi,
  agents:/\b(agents?|agentic|mcp|tool (use|calling)|orchestrat\w*|langchain|langgraph|crewai|autogen|semantic kernel|copilot)/gi,
  llmops:/\b(evals?|evaluation|langsmith|observab\w*|guardrails?|governance|responsible ai|safety|mlops|llmops|monitoring|compliance)/gi,
  arch:/\b(architect\w*|system design|microservices?|distributed|scalab\w*|apis?|design patterns?|integration|cloud|saas|platform)/gi,
  azure:/\b(azure|microsoft|\.net|c#|foundry|power bi|fabric|entra)/gi,
  data:/\b(data (platform|engineer\w*|pipelines?|warehouse|lake\w*)|kafka|spark|streaming|databricks|etl|elt|lakehouse|airflow|snowflake|hadoop|analytics)/gi,
  reason:/\b(assessment|testgorilla|cognitive|aptitude|online test|critical thinking)/gi,
  python:/\b(python|coding|hands-on|prototyp\w*|programming|software engineer\w*|developer)/gi,
  lead:/\b(lead\w*|director|head of|manager|strategy|roadmap|stakeholders?|mentor\w*|team)/gi,
  dotnet:/(\.net\b|\bc#|asp\.net|\bblazor|entity framework|\bmicrosoft stack)/gi,
  product:/\b(product (manag\w*|owner|strategy|sense|led)|a\/b|experiment\w*|user research|discovery|product analytics|go-to-market|pricing|customer journey|personas?)/gi};
const LV=["","Basic","Intermediate","Advanced"],LVI=["","\ud83e\udd49","\ud83e\udd48","\ud83e\udd47"];
const LEVELS=["Intern","Associate","Engineer","Senior","Lead","Staff","Principal","Distinguished","Fellow"];
const shuffle=a=>{a=a.slice();for(let i=a.length-1;i>0;i--){const j=Math.random()*(i+1)|0;[a[i],a[j]]=[a[j],a[i]]}return a};
const pct=(c,n)=>n?Math.round(100*c/n):0;
const band=p=>p>=80?["Strong","good"]:p>=60?["Getting there","ok"]:["Weak","weak"];

// ---------- glossary: every term or alias found in lesson, question and explanation text becomes a link ----------
function buildGloss(list){P.g={};P.galias={};P.gcase={}; /* gcase: acronyms like REST only link in capitals */for(const e of list)P.g[e.id]=e;
  const alias=[];for(const e of list)for(const a of [e.term,...(e.aliases||[])]){const k=a.toLowerCase().trim();if(k.length>=2&&!P.galias[k]){P.galias[k]=e.id;alias.push(k);if(/^[A-Z0-9]{2,6}s?$/.test(a.trim()))P.gcase[k]=a.trim()}}
  alias.sort((x,y)=>y.length-x.length);
  const rx=a=>esc(a).replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
  P.gre=alias.length?new RegExp("(?<![\\w.#-])("+alias.map(rx).join("|")+")(?![\\w-])","gi"):null}
function gl(text,self){let h=esc(text);if(!P.gre)return h;const used=new Set(self?[self]:[]);
  return h.replace(P.gre,m=>{const k=m.toLowerCase(),id=P.galias[k];if(!id||used.has(id)||(P.gcase[k]&&m!==P.gcase[k]))return m;used.add(id);return `<a class="gl" href="#" data-g="${id}" title="Glossary: ${esc(P.g[id].term)}">${m}</a>`})}
let GH=[]; // term history for the back button
function termChips(ids){return (ids||[]).filter(id=>P.g[id]).map(id=>`<button class="chip gchip" data-g="${id}">${esc(P.g[id].term)}</button>`).join(" ")}
function termQs(e){const r=new RegExp("(?<![\\w.#-])("+[e.term,...(e.aliases||[])].map(a=>a.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")).join("|")+")(?![\\w-])","i");
  return Object.values(P.q).filter(q=>r.test(q.q)||r.test(q.x)).map(q=>q.id)}
function openTerm(id,push=true){const e=P.g[id];if(!e)return;if(push&&GH.at(-1)!==id)GH.push(id);
  const kids=Object.values(P.g).filter(x=>x.parent===id&&!(e.types||[]).includes(x.id)).map(x=>x.id),qs=termQs(e);
  const usedBy=Object.values(P.g).filter(x=>x.id!==id&&((x.related||[]).includes(id))&&!(e.related||[]).includes(x.id)).map(x=>x.id).slice(0,8);
  const box=document.querySelector("#gpanel");box.innerHTML=`<div class="ghd">${GH.length>1?`<button class="btn sm" id="gBack">\u2190 ${esc(P.g[GH.at(-2)]?.term||"Back")}</button>`:""}<span style="flex:1"></span>
      <button class="btn sm" id="gAll">\ud83d\udcda Glossary</button><button class="btn sm" id="gClose">Close</button></div>
    <div class="gcat">${esc(e.cat||"")}</div><h2 id="gTitle">${esc(e.term)}</h2>
    ${e.parent&&P.g[e.parent]?`<div class="help">A type of ${termChips([e.parent])}</div>`:""}
    <p>${gl(e.def,id)}</p>${e.why?`<p class="gwhy"><b>Why it matters:</b> ${gl(e.why,id)}</p>`:""}
    ${[...(e.types||[]),...kids].some(x=>P.g[x])?`<h4>Types of ${esc(e.term)}</h4><div class="gchips">${termChips([...(e.types||[]),...kids])}</div>`:""}
    ${(e.related||[]).some(x=>P.g[x])?`<h4>Related</h4><div class="gchips">${termChips(e.related)}</div>`:""}
    ${usedBy.length?`<h4>Also links here</h4><div class="gchips">${termChips(usedBy)}</div>`:""}
    <div class="gft">${e.link?`<a class="btn sm" href="${safeUrl(e.link)}" target="_blank" rel="noopener">${esc(e.link_label||"Read more")} \u2197</a>`:""}
      ${qs.length?`<button class="btn sm primary" id="gQuiz">Quiz me on this (${qs.length} question${qs.length===1?"":"s"})</button>`:""}</div>`;
  document.querySelector("#gpanel").classList.add("open");document.querySelector("#gscrim").classList.add("open");box.scrollTop=0;if(!GH.ret)GH.ret=document.activeElement;box.focus({preventScroll:true});
  const b=box.querySelector("#gBack");if(b)b.onclick=()=>{GH.pop();openTerm(GH.at(-1),false)};
  box.querySelector("#gClose").onclick=closeTerm;box.querySelector("#gAll").onclick=()=>{closeTerm();glossaryPage()};
  const gq=box.querySelector("#gQuiz");if(gq)gq.onclick=()=>{if(Q&&!confirm("Leave the current quiz?"))return;stop();closeTerm();startQuiz({mode:"term",title:"Glossary: "+e.term,ids:shuffle(qs).slice(0,10)})}}
function closeTerm(){const r=GH.ret;GH=[];if(r&&r.focus)setTimeout(()=>r.focus({preventScroll:true}),0);document.querySelector("#gpanel").classList.remove("open");document.querySelector("#gscrim").classList.remove("open")}
function glossaryPage(){if(Q){if(!confirm("Leave the current quiz?"))return;stop();Q=null}
  const all=Object.values(P.g).sort((a,b)=>a.term.localeCompare(b.term)),cats=[...new Set(all.map(e=>e.cat))].sort();
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pBack">\u2190 All areas</button><h2>\ud83d\udcda Glossary</h2><span class="help">${all.length} terms, all cross-linked</span></div>
  <div class="prow"><input type="search" id="gq" placeholder="Search terms and definitions"><select id="gc"><option value="">All categories</option>${cats.map(c=>`<option>${esc(c)}</option>`).join("")}</select></div>
  <div id="glist" class="glist"></div>`;
  const draw=()=>{const q=pe("#gq").value.toLowerCase(),c=pe("#gc").value;
    // name matches first, then definition matches; letter headings only when browsing unfiltered
    const nm=e=>(e.term+" "+(e.aliases||[]).join(" ")).toLowerCase().includes(q);
    let rows=all.filter(e=>(!c||e.cat===c)&&(!q||nm(e)||e.def.toLowerCase().includes(q)));
    if(q)rows=[...rows.filter(nm),...rows.filter(e=>!nm(e))];
    let last="";pe("#glist").innerHTML=rows.map(e=>{const L=q?"":e.term[0].toUpperCase(),hd=L&&L!==last?`<div class="gletter">${esc(L)}</div>`:"";last=L;
      return hd+`<button class="card gitem" data-g="${e.id}"><b>${esc(e.term)}</b> <span class="gcat">${esc(e.cat||"")}</span><div class="help">${esc(e.def.split(/(?<=\.)\s/)[0])}</div></button>`}).join("")||`<div class="empty">No matches</div>`};
  pe("#gq").oninput=draw;pe("#gc").onchange=draw;draw();pe("#pBack").onclick=home;setTimeout(()=>pe("#gq").focus(),30)}
document.addEventListener("click",e=>{const a=e.target.closest("#v-prep [data-g]");if(!a)return;e.preventDefault();e.stopPropagation();openTerm(a.dataset.g)},true);

async function loadPrep(){
  if(!document.querySelector("#gpanel")){document.querySelector("#v-prep").insertAdjacentHTML("beforeend",`<div class="gscrim" id="gscrim"></div><aside class="gpanel card" id="gpanel" role="dialog" aria-modal="true" aria-labelledby="gTitle" tabindex="-1"></aside>`);document.querySelector("#gscrim").onclick=closeTerm}
  if(!P.loaded){
    if(!P.loading)P.loading=Promise.all([api("GET","/api/prep").catch(()=>fetch("/prep.json").then(r=>r.json())),fetch("/glossary.json").then(r=>r.ok?r.json():[]),api("GET","/api/prep/attempts"),fetch("/powerread.json").then(r=>r.ok?r.json():{}).catch(()=>({})),api("GET","/api/packs").catch(()=>({packs:[],state:{}}))]);
    const [bank,gloss,st,pr,pk]=await P.loading;P.pr=pr||{};if(P.loaded)return Q?null:home();
    P.tracks=bank.tracks;P.attempts=st.attempts||[];
    buildGloss(gloss||[]);
    P.tracks.forEach(t=>{t.questions.forEach((q,i)=>{q.id=t.id+"-"+i;q.t=t.id;q.lv=q.lv||1;P.q[q.id]=q});
      t.lesson.sort((x,y)=>(x[2]||1)-(y[2]||1))});
    // interview packs ride along as hidden tracks (id pk<job>) so quizzes, scores and "missed" work unchanged
    addPacks(pk);
    P.loaded=true}
  if(!Q)home()}
function addPacks(pk){
  P.packs=pk.packs||[];P.ps=pk.state||{};
  for(const p of P.packs){const t={id:"pk"+p.job,name:p.title,icon:p.icon||"\ud83c\udfaf",for:p.for||"",lesson:[],questions:p.questions||[],pack:p};
    t.questions.forEach((q,i)=>{q.id=t.id+"-"+i;q.t=t.id;q.lv=q.lv||1;P.q[q.id]=q});P.tracks.push(t)}}
// kits were built, rebuilt or deleted: swap the pack tracks for fresh ones
window.prepReloadPacks=async()=>{
  if(!P.loaded)return;
  const pk=await api("GET","/api/packs").catch(()=>null);if(!pk)return;
  P.tracks=P.tracks.filter(t=>!t.pack);Object.keys(P.q).forEach(k=>{if(k.startsWith("pk"))delete P.q[k]});
  addPacks(pk);
  if(!Q&&document.querySelector("#v-prep.on"))home()};
// coaching items were built, rebuilt or deleted: swap the coach tracks (they only come from /api/prep)
window.prepReloadCoaching=async()=>{
  if(!P.loaded)return;
  const b=await api("GET","/api/prep").catch(()=>null);if(!b)return;
  P.tracks.filter(t=>t.coach).forEach(t=>t.questions.forEach(q=>delete P.q[q.id]));
  P.tracks=P.tracks.filter(t=>!t.coach);
  for(const t of (b.tracks||[]).filter(t=>t.coach)){t.questions=t.questions||[];t.lesson=t.lesson||[];t.questions.forEach((q,i)=>{q.id=t.id+"-"+i;q.t=t.id;q.lv=q.lv||1;P.q[q.id]=q});P.tracks.push(t)}
  if(!Q&&document.querySelector("#v-prep.on"))home()};
window.prepOpenTrack=id=>{show("prep");loadPrep().then(()=>{if(P.tracks.find(t=>t.id===id))lesson(id);else toast("That item is not in Prep yet.")}).catch(e=>toast("Prep: "+e.message))};
window.loadPrep=loadPrep;
window.openPack=(id,sec)=>{show("prep");loadPrep().then(()=>sec?packRead(id,sec):packView(id)).catch(e=>toast("Prep: "+e.message))};
window.prepForJob=id=>{show("prep");loadPrep().then(()=>startJob(id)).catch(e=>toast("Prep: "+e.message))};

// derived stats
function qstate(){const s={};for(const a of P.attempts)for(const [id,ok] of a.res||[])s[id]={ok:!!ok,seen:(s[id]?.seen||0)+1,ever:(s[id]?.ever||0)||ok};return s}
function totals(){
  const xp=P.attempts.reduce((n,a)=>n+(a.xp||0),0),lvl=Math.floor(xp/250),qs=qstate();
  const days=new Set(P.attempts.map(a=>(a.at||"").slice(0,10)));let streak=0,d=new Date();
  if(!days.has(d.toISOString().slice(0,10)))d.setDate(d.getDate()-1);
  while(days.has(d.toISOString().slice(0,10))){streak++;d.setDate(d.getDate()-1)}
  const ans=P.attempts.reduce((n,a)=>n+(a.res||[]).length,0),ok=P.attempts.reduce((n,a)=>n+(a.res||[]).filter(r=>r[1]).length,0);
  return {xp,lvl,title:LEVELS[Math.min(lvl,LEVELS.length-1)],into:xp%250,streak,ans,acc:pct(ok,ans),
    mastered:Object.values(qs).filter(x=>x.ok).length,total:Object.keys(P.q).length,qs}}
function trackStats(t,qs){
  const runs=P.attempts.filter(a=>a.track===t.id),res=P.attempts.flatMap(a=>(a.res||[]).filter(r=>r[0].startsWith(t.id+"-")));
  const ids=t.questions.map(q=>q.id),ok=ids.filter(id=>qs[id]?.ok).length,missed=ids.filter(id=>qs[id]&&!qs[id].ok).length;
  const tiers=[1,2,3].map(lv=>{const qq=t.questions.filter(q=>q.lv===lv);return {lv,n:qq.length,ok:qq.filter(q=>qs[q.id]?.ok).length,p:pct(qq.filter(q=>qs[q.id]?.ok).length,qq.length)}});
  const cur=(tiers.find(x=>x.n&&x.p<70)||{lv:4}).lv; // the tier you are working on: lowest one under 70% mastery
  const scored=runs.filter(a=>a.n);return {tiers,cur,runs:runs.length,best:scored.length?Math.max(...scored.map(a=>pct(a.correct,a.n))):null,
    last:scored.length?pct(scored.at(-1).correct,scored.at(-1).n):null,mastery:pct(ok,ids.length),missed,seen:ids.filter(id=>qs[id]).length,
    acc:pct(res.filter(r=>r[1]).length,res.length),answered:res.length}}

// pick n questions: missed first, then unseen, then the rest, randomized within each group
function pick(ids,n,qs){qs=qs||qstate();const w=id=>!qs[id]?2:!qs[id].ok?3:1;
  return shuffle(ids).sort((a,b)=>w(b)-w(a)+(Math.random()-.5)*.9).slice(0,n)}

// adaptive: mostly the tier you're on, a few from the next tier up, topped up with review from below
function pickAdaptive(t,n,qs,lv){qs=qs||qstate();const ids=l=>t.questions.filter(q=>q.lv===l).map(q=>q.id);
  if(lv)return pick(ids(lv),n,qs);
  const cur=Math.min(trackStats(t,qs).cur,3),main=pick(ids(cur),Math.ceil(n*.7),qs),up=cur<3?pick(ids(cur+1),Math.ceil(n*.2),qs):[],low=cur>1?pick(ids(cur-1),n,qs):[];
  let out=[...main,...up];for(const id of low)if(out.length<n)out.push(id);
  if(out.length<n)out.push(...pick(t.questions.map(q=>q.id).filter(id=>!out.includes(id)),n-out.length,qs));
  return shuffle(out.slice(0,n))}
function rankOf(s){const c=s.tiers.filter(x=>x.n&&x.p>=80).length,all=s.tiers.every(x=>!x.n||x.p>=90);
  return all&&c===3?["\ud83c\udfc6","Master"]:c?[LVI[c],LV[c]+" cleared"]:["\ud83c\udf31","Starting out"]}
function jobAreas(a){
  const txt=[a.role,a.requirements,a.gaps,a.domain,a.match_why,a.notes,a.skills,(a.skills_auto||[]).join(" ")].join(" ");
  let sc=P.tracks.filter(t=>!t.pack&&!t.coach&&KW[t.id]).map(t=>({t,n:(txt.match(KW[t.id])||[]).length})).filter(x=>x.n>0).sort((x,y)=>y.n-x.n);
  const reason=sc.find(x=>x.t.id==="reason");sc=sc.filter(x=>x.t.id!=="reason").slice(0,6);if(reason)sc.push(reason);
  for(const id of ["arch","lead","llm"])if(sc.length<3&&!sc.find(x=>x.t.id===id))sc.push({t:P.tracks.find(t=>t.id===id),n:0});
  return sc}

// ---------- screens ----------
function home(){Q=null;const T=totals(),qs=T.qs;
  const jobs=(S.applications||[]).filter(a=>!/reject|skip|withdr|closed|not fit|declin/i.test(a.status||"")).sort((x,y)=>((x.status==="To apply")-(y.status==="To apply"))||y.id-x.id); // applied and in-progress jobs first
  const jobRuns=P.attempts.filter(a=>a.job);
  pe("#prepStage").innerHTML=`
  <div class="phero card">
    <div class="plvl"><div class="pbadge">${T.lvl+1}</div><div><b>${esc(T.title)}</b><div class="help">${T.xp} XP · ${250-T.into} to next level</div>
      <div class="pbar"><i style="width:${T.into/2.5}%"></i></div></div></div>
    <div class="pkpi"><b>${T.streak?"🔥 "+T.streak:"0"}</b><span>day streak</span></div>
    <div class="pkpi"><b>${T.mastered}/${T.total}</b><span>questions mastered</span></div>
    <div class="pkpi"><b>${T.ans?T.acc+"%":"–"}</b><span>accuracy (${T.ans} answered)</span></div>
  </div>
  ${packsCard(qs)}
  <div class="pjob card">
    <div><h3>Prep for a job</h3><div class="help">Builds a test from the areas the job asks for, rates your readiness per area, and points you at the weak ones.</div></div>
    <div class="prow"><select id="pjSel">${jobs.map(a=>`<option value="${a.id}">#${a.id} ${esc(a.company)}: ${esc(a.role)} (${esc(a.status)})</option>`).join("")}</select>
      <button class="btn primary" id="pjGo">Start job assessment</button>
      <label class="pchk"><input type="checkbox" id="pjTimed"> Timed like the real test</label></div>
    ${jobRuns.length?`<div class="pjhist">${[...jobRuns].reverse().slice(0,6).map(a=>{const p=pct(a.correct,a.n);return `<button class="chip pj" data-job="${a.job}" title="${esc(a.at)}">#${a.job} ${esc(a.jobname||"")} <b class="${band(p)[1]}">${p}%</b></button>`}).join("")}</div>`:""}
  </div>
  <div class="pmix">${Object.keys(P.g).length?`<button class="btn" id="pGl">\ud83d\udcda Glossary (${Object.keys(P.g).length} terms)</button>`:""}<button class="btn" id="pMix">🎲 Random 15 from everything</button><button class="btn" id="pMock">⏱️ Timed mock: 15 questions, 10 minutes</button>
    ${Object.values(qs).some(x=>!x.ok)?`<button class="btn" id="pMiss">🔁 Retry everything I missed (${Object.values(qs).filter(x=>!x.ok).length})</button>`:""}
    <span class="help">Keys: 1 to 6 pick, Enter checks and moves on.</span></div>
  <div class="pgrid">${P.tracks.filter(t=>!t.pack).map(t=>{const s=trackStats(t,qs);return `<div class="card ptrack">
    <div class="pth"><span class="pico">${t.icon}</span><div><b>${esc(t.name)}</b><div class="help">${esc(t.for||"")}</div></div></div>
    <div class="ptiers">${s.tiers.filter(x=>x.n).map(x=>`<button class="ptier ${x.lv===s.cur?"cur":""} ${x.p>=80?"done":""}" data-tier="${t.id}:${x.lv}" title="Quiz only ${LV[x.lv]} questions"><span>${LV[x.lv]}</span><div class="pmeter"><i style="width:${x.p}%"></i></div><small>${x.ok}/${x.n}</small></button>`).join("")}</div>
    <div class="prank">${rankOf(s)[0]} <b>${rankOf(s)[1]}</b>${s.cur<=3?`<span class="help"> \u00b7 now on ${LV[s.cur]}${s.cur<3?`, ${LV[s.cur+1]} at 70%`:""}</span>`:""}</div>
    <div class="pstat"><span>Mastery <b>${s.mastery}%</b></span><span>Best <b>${s.best??"–"}${s.best!=null?"%":""}</b></span><span>Last <b>${s.last??"–"}${s.last!=null?"%":""}</b></span><span>${t.questions.length} Qs</span></div>
    <div class="pbtns">${P.pr[t.id]?`<button class="btn sm" data-power="${t.id}" title="Dense one-page summary">\u26a1 Power read${readSet().has(t.id)?" \u2713":` \u00b7 ${P.pr[t.id].minutes||4} min`}</button>`:""}<button class="btn sm" data-learn="${t.id}">📖 Learn</button><button class="btn sm primary" data-quiz="${t.id}" title="Adaptive: mostly your current level, a few from the next">Quiz 10</button>
      <button class="btn sm" data-timed="${t.id}" title="10 questions, 7 minutes, answers shown at the end">⏱️ Timed</button>
      ${s.missed?`<button class="btn sm" data-miss="${t.id}">Missed (${s.missed})</button>`:""}</div></div>`}).join("")}</div>`;
  pe("#pjGo").onclick=()=>startJob(+pe("#pjSel").value,pe("#pjTimed").checked);
  const pg=pe("#pGl");if(pg)pg.onclick=glossaryPage;
  pe("#pMix").onclick=()=>startQuiz({mode:"mixed",title:"Random mix",ids:pick(genIds(),15)});
  pe("#pMock").onclick=()=>startQuiz({mode:"mock",title:"Timed mock",ids:pick(genIds(),15),secs:600});
  const pm=pe("#pMiss");if(pm)pm.onclick=()=>startQuiz({mode:"missed",title:"Everything I missed",ids:shuffle(Object.keys(qs).filter(id=>!qs[id].ok)).slice(0,20)});
  document.querySelectorAll("#v-prep [data-learn]").forEach(b=>b.onclick=()=>lesson(b.dataset.learn));
  document.querySelectorAll("#v-prep [data-power]").forEach(b=>b.onclick=()=>powerRead(b.dataset.power));
  document.querySelectorAll("#v-prep [data-quiz]").forEach(b=>b.onclick=()=>quizTrack(b.dataset.quiz));
  document.querySelectorAll("#v-prep [data-timed]").forEach(b=>b.onclick=()=>quizTrack(b.dataset.timed,420));
  document.querySelectorAll("#v-prep [data-tier]").forEach(b=>b.onclick=()=>{const [id,lv]=b.dataset.tier.split(":");quizTrack(id,0,+lv)});
  document.querySelectorAll("#v-prep [data-miss]").forEach(b=>b.onclick=()=>{const t=P.tracks.find(x=>x.id===b.dataset.miss);
    startQuiz({mode:"missed",track:t.id,title:t.name+": missed",ids:shuffle(t.questions.map(q=>q.id).filter(id=>qs[id]&&!qs[id].ok))})});
  document.querySelectorAll("#v-prep .pj").forEach(b=>b.onclick=()=>jobReport(+b.dataset.job));
  document.querySelectorAll("#v-prep [data-pack]").forEach(b=>b.onclick=()=>packView(+b.dataset.pack));
  document.querySelectorAll("#v-prep [data-ptest]").forEach(b=>b.onclick=()=>packTest(+b.dataset.ptest));
}
function quizTrack(id,secs,lv){const t=P.tracks.find(x=>x.id===id);
  startQuiz({mode:secs?"timed":"quick",track:id,lv:lv||0,title:t.name+(lv?": "+LV[lv]:""),ids:pickAdaptive(t,10,null,lv),secs})}

// power read: a dense 3 to 5 minute one-pager per area
const readSet=()=>{try{return new Set(JSON.parse(localStorage.getItem("prepRead")||"[]"))}catch(e){return new Set()}};
function powerRead(id){const t=P.tracks.find(x=>x.id===id),r=P.pr[id];if(!r)return lesson(id);Q=null;
  try{const s=readSet();s.add(id);localStorage.setItem("prepRead",JSON.stringify([...s]))}catch(e){}
  const sec=x=>`<section class="card prsec"><h3>${esc(x.h)}</h3>${secBody(x)}</section>`;
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pBack">\u2190 All areas</button><h2>\u26a1 ${esc(r.title||t.name)}</h2><span class="help">${t.icon} ${esc(t.name)} \u00b7 about ${r.minutes||4} min</span></div>
  <div class="pread">${r.sections.map(sec).join("")}</div>
  <div class="pnav"><button class="btn primary" id="pGo">Quiz me (10)</button><button class="btn" id="pLes">\ud83d\udcd6 Lesson cards</button><button class="btn" id="pGoT">\u23f1\ufe0f Timed</button></div>`;
  pe("#pBack").onclick=home;pe("#pGo").onclick=()=>quizTrack(id);pe("#pLes").onclick=()=>lesson(id);pe("#pGoT").onclick=()=>quizTrack(id,420);window.scrollTo(0,0)}
function lesson(id){const t=P.tracks.find(x=>x.id===id);Q=null;
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pBack">← All areas</button><h2>${t.icon} ${esc(t.name)}</h2></div>
  <div class="plesson">${t.lesson.map(([h,b,lv],i)=>`<div class="card pcard"><div class="pnum">${i+1}</div><div><h3>${esc(h)} <span class="chip plv plv${lv||1}">${LV[lv||1]}</span></h3><p>${gl(b)}</p></div></div>`).join("")}</div>
  <div class="pnav"><button class="btn primary" id="pGo">I've read it: quiz me (10)</button><button class="btn" id="pGoT">\u23f1\ufe0f Timed version</button>${[1,2,3].filter(l=>t.questions.some(q=>q.lv===l)).map(l=>`<button class="btn sm" data-tier="${id}:${l}">${LV[l]} only</button>`).join("")}</div>
  ${t.coach?`<div class="help plsrc">AI-written study material: check facts before relying on it.${(t.sources||[]).length?`<ul>${t.sources.filter(x=>/^https?:/i.test(x.url||"")).map(x=>`<li><a href="${safeUrl(x.url)}" target="_blank" rel="noopener">${esc(x.title||x.url)} \u2197</a></li>`).join("")}</ul>`:""}</div>`:""}`;
  document.querySelectorAll("#v-prep [data-tier]").forEach(b=>b.onclick=()=>{const [x,lv]=b.dataset.tier.split(":");quizTrack(x,0,+lv)});
  pe("#pBack").onclick=home;pe("#pGo").onclick=()=>quizTrack(id);pe("#pGoT").onclick=()=>quizTrack(id,420);window.scrollTo(0,0)}

function startJob(id,timed){
  const a=(S.applications||[]).find(x=>x.id===id);if(!a)return toast("Job not found");
  const go=full=>{const areas=jobAreas({...a,...full}),per=areas.length<=3?5:4,qs=qstate();
    const ids=shuffle(areas.flatMap(x=>pickAdaptive(x.t,per,qs)));
    startQuiz({mode:"job",job:id,jobname:a.company.replace(/\s*\(.*\)$/,""),title:`#${id} ${a.company}: ${a.role}`,ids,areas:areas.map(x=>x.t.id),secs:timed?Math.round(ids.length*40):0})};
  api("GET","/api/applications/"+id).then(go).catch(()=>go({}))}

function startQuiz(o){
  if(!o.ids.length)return toast("Nothing to quiz here yet");
  Q={...o,i:0,res:[],picks:[],streak:0,bestStreak:0,xp:0,t0:Date.now(),
    items:o.ids.map(id=>{const q=P.q[id],ord=shuffle(q.o.map((_,k)=>k));return {q,ord,correct:new Set(q.a)}})};
  Q.feedback=!o.secs; // timed runs behave like the real test: no answers until the end
  if(o.secs){Q.deadline=Date.now()+o.secs*1000;Q.tick=setInterval(tick,500)}
  render()}
function tick(){if(!Q||!Q.deadline)return;const left=Math.max(0,Q.deadline-Date.now());
  const tb=pe("#ptime");if(tb){tb.style.width=(100*left/(Q.secs*1000))+"%";pe("#ptimeTxt").textContent=fmt(left/1000)}
  if(!left)finish(true)}
const fmt=s=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,"0")}`;

function render(k){if(k==null)k=Q.i;Q.view=k;const it=Q.items[k],q=it.q,done=k<Q.res.length,cur=k===Q.i,picks=done?Q.picks[k]||[]:[],multi=q.a.length>1,t=P.tracks.find(x=>x.id===q.t);
  const lines=q.q.split("\n"),code=lines.length>1?`<pre class="pcode">${esc(lines.slice(1).join("\n"))}</pre>`:"";
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pQuit">← Quit</button><b class="ptitle">${esc(Q.title)}</b><span style="flex:1"></span>
    <span class="pstreak ${Q.streak>=3?"hot":""}">${Q.streak?"🔥 "+Q.streak+" in a row":""}</span><span class="pxp">+${Q.xp} XP</span></div>
  <div class="card pquiz">
    <div class="pprog"><span>Question ${k+1} of ${Q.items.length}${cur?"":" (reviewing)"}</span><div class="pbar" role="progressbar" aria-label="Quiz progress" aria-valuemin="0" aria-valuemax="${Q.items.length}" aria-valuenow="${Q.i}"><i style="width:${100*Q.i/Q.items.length}%"></i></div>
      ${Q.secs?`<span id="ptimeTxt"></span><div class="pbar ptimer"><i id="ptime"></i></div>`:""}</div>
    <div class="parea">${t.icon} ${esc(t.name)} <span class="chip plv plv${q.lv}">${LV[q.lv]}</span></div>
    <div class="pq">${Q.feedback?gl(lines[0]):esc(lines[0])}</div>${code}
    <div class="help">${multi?"Select all that apply":"Choose one"}</div>
    <div class="popts">${it.ord.map((o,n)=>{const mark=done&&Q.feedback?(it.correct.has(o)?" right":picks.includes(o)?" wrong":""):"";
      return `<label class="popt${mark}"><input type="${multi?"checkbox":"radio"}" name="po" value="${o}"${picks.includes(o)?" checked":""}${done?" disabled":""}><kbd>${n+1}</kbd><span>${esc(q.o[o])}</span></label>`}).join("")}</div>
    <div class="pfb" id="pfb" aria-live="polite">${done&&Q.feedback?`<div class="${Q.res[k][1]?"pok":"pno"}"><b>${Q.res[k][1]?"You got this one.":"Not quite."}</b> ${gl(q.x)}</div>`:done?`<div class="help">Your answer is locked in; the score shows at the end.</div>`:""}</div>
    <div class="pnav">${k>0?`<button class="btn" id="pPrev" title="Previous question (←)">← Previous</button>`:""}<span style="flex:1"></span>
      ${cur?`<button class="btn primary" id="pCheck">${Q.checked?(Q.i+1>=Q.items.length?"See results":"Next"):Q.feedback?"Check":"Next"}</button>`
        :`${k+1<Q.i?`<button class="btn" id="pCur">Back to question ${Q.i+1}</button>`:""}<button class="btn primary" id="pFwd" title="Next question (→)">Next →</button>`}</div>
  </div>`;
  pe("#pQuit").onclick=()=>{if(Q.res.length&&confirm("Save the "+Q.res.length+" answered so far?"))finish(false);else{stop();home()}};
  const pc=pe("#pCheck");if(pc)pc.onclick=check;const pv=pe("#pPrev");if(pv)pv.onclick=()=>render(k-1);
  const pf=pe("#pFwd");if(pf)pf.onclick=()=>render(k+1);const pu=pe("#pCur");if(pu)pu.onclick=()=>render();
  tick();const f=pe(cur&&!Q.checked?".popt input":"#pFwd,#pCheck");if(f)f.focus({preventScroll:true})}

function check(){if(Q.view!==Q.i)return render(Q.view+1);const it=Q.items[Q.i],btn=pe("#pCheck");
  if(Q.checked){Q.checked=false;Q.i++;return Q.i>=Q.items.length?finish(false):render()}
  const sel=[...document.querySelectorAll("#v-prep .popt input:checked")].map(x=>+x.value);
  if(!sel.length&&Q.feedback)return toast("Pick an answer first");
  const ok=sel.length===it.correct.size&&sel.every(k=>it.correct.has(k));
  const qs=qstate(),fresh=ok&&!qs[it.q.id]?.ever;
  Q.res.push([it.q.id,ok?1:0]);Q.picks.push(sel);
  if(ok){Q.streak++;Q.bestStreak=Math.max(Q.bestStreak,Q.streak);Q.xp+=5*(it.q.lv+1)+Math.min(Q.streak-1,5)*2+(fresh?5:0)}else Q.streak=0;
  if(!Q.feedback){Q.i++;return Q.i>=Q.items.length?finish(false):render()}
  document.querySelectorAll("#v-prep .popt").forEach(l=>{const k=+l.querySelector("input").value;l.querySelector("input").disabled=true;
    if(it.correct.has(k))l.classList.add("right");else if(sel.includes(k))l.classList.add("wrong")});
  pe("#pfb").innerHTML=`<div class="${ok?"pok":"pno"}"><b>${ok?["Nice.","Correct.","Spot on.","Yes."][Math.random()*4|0]+(Q.streak>=3?` ${Q.streak} in a row!`:"")+(fresh?" +5 first-time bonus":""):"Not quite."}</b> ${gl(it.q.x)}</div>`;
  btn.textContent=Q.i+1>=Q.items.length?"See results":"Next";Q.checked=true;btn.focus({preventScroll:true});
  pe(".pxp").textContent="+"+Q.xp+" XP";pe(".pstreak").textContent=Q.streak?"🔥 "+Q.streak+" in a row":"";pe(".pstreak").classList.toggle("hot",Q.streak>=3)}

function stop(){if(Q&&Q.tick)clearInterval(Q.tick)}
async function finish(timeout){stop();const R=Q;Q=null;
  if(timeout)for(let k=R.res.length;k<R.items.length;k++){R.res.push([R.items[k].q.id,0]);R.picks.push(null)}
  const qsBefore=qstate();
  const n=R.res.length,correct=R.res.filter(r=>r[1]).length,p=pct(correct,n);
  const prevBest=Math.max(-1,...P.attempts.filter(a=>(R.job?a.job===R.job:a.track&&a.track===R.track)&&a.n).map(a=>pct(a.correct,a.n)));
  if(n&&p===100)R.xp+=25;
  const att={mode:R.mode,track:R.track||null,job:R.job||null,jobname:R.jobname||"",n,correct,xp:R.xp,secs:Math.round((Date.now()-R.t0)/1000),res:R.res,best_streak:R.bestStreak};
  if(n){try{const saved=await api("POST","/api/prep/attempt",att);P.attempts.push(saved)}catch(e){toast("Score not saved: "+e.message);P.attempts.push(att)}}
  const tierUp=R.track&&(()=>{const t=P.tracks.find(x=>x.id===R.track),before=trackStats(t,qsBefore).cur,after=trackStats(t,qstate()).cur;return after>before?after:0})();
  results(R,{tierUp,n,correct,p,newBest:(R.track||R.job)&&prevBest>=0&&p>prevBest,timeout})}

function areaRows(res){const by={};for(const [id,ok] of res){const t=id.split("-")[0];by[t]=by[t]||{c:0,n:0};by[t].n++;by[t].c+=ok}
  return Object.entries(by).map(([t,v])=>({t:P.tracks.find(x=>x.id===t),c:v.c,n:v.n,p:pct(v.c,v.n)})).sort((a,b)=>a.p-b.p)}

function results(R,s){const stars=s.p>=90?3:s.p>=70?2:s.p>=50?1:0,rows=areaRows(R.res);
  const wrong=R.res.map((r,k)=>[r,R.picks[k],R.items[k]]).filter(([r])=>!r[1]);
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pBack">← All areas</button><b class="ptitle">${esc(R.title)}</b></div>
  <div class="card presult">
    <div class="pscore"><div class="pbig ${band(s.p)[1]}">${s.p}%</div><div class="pstars">${"★".repeat(stars)}<span>${"★".repeat(3-stars)}</span></div>
      <div>${s.correct} of ${s.n} correct${s.timeout?" (time ran out; blanks count as wrong)":""}${s.newBest?` <span class="chip pnew">New best!</span>`:""}</div>
      ${s.tierUp?`<div class="plvup">\ud83c\udf89 Level up: ${s.tierUp>3?"you've mastered every level in this area":LV[s.tierUp-1]+" cleared, now on "+LV[s.tierUp]}</div>`:""}
      <div class="help">+${R.xp} XP \u00b7 best streak ${R.bestStreak} · ${fmt((Date.now()-R.t0)/1000)}</div></div>
    ${rows.length>1||R.job?`<div class="pareas"><h3>${R.job?"Readiness for this job, by area":"By area"}</h3>${rows.map(r=>{const [lab,cls]=band(r.p);return `<div class="parow">
      <span class="pico">${r.t.icon}</span><span class="pan">${esc(r.t.name)}</span><div class="pmeter ${cls}"><i style="width:${r.p}%"></i></div>
      <b class="${cls}">${r.p}%</b><span class="chip pb-${cls}">${lab}</span>${r.p<80?`<button class="btn sm" data-learn="${r.t.id}">${P.pr[r.t.id]?"\u26a1 Power read":"Learn"}</button><button class="btn sm primary" data-quiz="${r.t.id}">Practice</button>`:""}</div>`}).join("")}</div>`:""}
    <div class="pnav">${wrong.length?`<button class="btn primary" id="pRetry">🔁 Retry the ${wrong.length} I missed</button>`:""}
      <button class="btn" id="pAgain">New random set</button>${R.job?`<button class="btn" id="pHist">Job score history</button>`:""}</div>
  </div>
  ${wrong.length?`<h3 class="psub">Review what you missed</h3>${wrong.map(([r,sel,it])=>`<div class="card pmissed"><div class="parea">${P.tracks.find(t=>t.id===it.q.t).icon} ${esc(P.tracks.find(t=>t.id===it.q.t).name)}</div>
    <div class="pq">${esc(it.q.q.split("\n")[0])}</div>${it.q.q.includes("\n")?`<pre class="pcode">${esc(it.q.q.split("\n").slice(1).join("\n"))}</pre>`:""}
    <div class="help">You chose: ${sel&&sel.length?sel.map(k=>esc(it.q.o[k])).join("; "):"(no answer)"}</div>
    <div class="pok"><b>Answer:</b> ${it.q.a.map(k=>esc(it.q.o[k])).join("; ")}. ${gl(it.q.x)}</div>${packSecBtn(it.q)}</div>`).join("")}`:""}`;
  pe("#pBack").onclick=home;
  const rt=pe("#pRetry");if(rt)rt.onclick=()=>startQuiz({mode:"missed",track:R.track,title:R.title+": retry missed",ids:wrong.map(w=>w[2].q.id)});
  const tk=R.track&&P.tracks.find(t=>t.id===R.track);
  if(tk&&tk.pack){pe("#pBack").textContent="\u2190 Back to pack";pe("#pBack").onclick=()=>packView(tk.pack.job);
    document.querySelectorAll("#v-prep [data-psec]").forEach(b=>b.onclick=()=>{const [j,sid]=b.dataset.psec.split(":");packRead(+j,sid)})}
  pe("#pAgain").onclick=()=>tk&&tk.pack?packTest(tk.pack.job):R.job?startJob(R.job,!!R.secs):R.track?quizTrack(R.track,R.secs,R.lv):startQuiz({mode:R.mode,title:R.title,ids:pick(Object.keys(P.q),R.ids.length),secs:R.secs});
  const h=pe("#pHist");if(h)h.onclick=()=>jobReport(R.job);
  document.querySelectorAll("#v-prep [data-learn]").forEach(b=>b.onclick=()=>powerRead(b.dataset.learn));
  document.querySelectorAll("#v-prep [data-quiz]").forEach(b=>b.onclick=()=>quizTrack(b.dataset.quiz));window.scrollTo(0,0)}

function jobReport(id){Q=null;const runs=P.attempts.filter(a=>a.job===id),a=(S.applications||[]).find(x=>x.id===id);
  const areas=a?jobAreas(a).map(x=>x.t):[],latest={};
  for(const r of runs)for(const row of areaRows(r.res))latest[row.t.id]=[...(latest[row.t.id]||[]),row.p];
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pBack">← All areas</button><b class="ptitle">#${id} ${esc(a?a.company+": "+a.role:"")}</b><span style="flex:1"></span>${P.packs.some(p=>p.job===id)?`<button class="btn" data-pack="${id}">\ud83c\udfaf Interview pack</button>`:""}<button class="btn primary" id="pjAgain">Take the job assessment${runs.length?" again":""}</button></div>
  <div class="card presult"><h3>Readiness by area</h3><div class="help">Each area's score per attempt, oldest to newest. Practice the weak ones, then retake.</div>
  <div class="pareas">${areas.map(t=>{const h=latest[t.id]||[],last=h.at(-1),[lab,cls]=last!=null?band(last):["Not tested","none"];return `<div class="parow">
    <span class="pico">${t.icon}</span><span class="pan">${esc(t.name)}</span><div class="pmeter ${cls}"><i style="width:${last||0}%"></i></div>
    <b class="${cls}">${last!=null?last+"%":"–"}</b><span class="chip pb-${cls}">${lab}</span><span class="help ptrend">${h.length>1?h.join(" → "):""}</span>
    <button class="btn sm" data-learn="${t.id}">${P.pr[t.id]?"\u26a1 Power read":"Learn"}</button><button class="btn sm primary" data-quiz="${t.id}">Practice</button></div>`}).join("")}</div>
  ${runs.length?`<h3 class="psub">Attempts</h3><div class="pjhist">${runs.map(r=>`<span class="chip">${esc(r.at)} <b class="${band(pct(r.correct,r.n))[1]}">${pct(r.correct,r.n)}%</b> (${r.correct}/${r.n})</span>`).join("")}</div>`:""}</div>`;
  pe("#pBack").onclick=home;pe("#pjAgain").onclick=()=>startJob(id);
  document.querySelectorAll("#v-prep [data-pack]").forEach(b=>b.onclick=()=>packView(+b.dataset.pack));
  document.querySelectorAll("#v-prep [data-learn]").forEach(b=>b.onclick=()=>powerRead(b.dataset.learn));
  document.querySelectorAll("#v-prep [data-quiz]").forEach(b=>b.onclick=()=>quizTrack(b.dataset.quiz))}

// ---------- interview packs: read each section, mark it read or "revisit", then test on the whole pack ----------
const genIds=()=>Object.keys(P.q).filter(id=>!id.startsWith("pk"));
function secBody(x){return `${x.text?`<p>${gl(x.text)}</p>`:""}
    ${x.bullets?`<ul>${x.bullets.map(b=>`<li>${gl(b)}</li>`).join("")}</ul>`:""}${x.steps?`<ol>${x.steps.map(b=>`<li>${gl(b)}</li>`).join("")}</ol>`:""}
    ${x.table?secTable(x.table):""}
    ${x.say?`<div class="pksay"><b>Say it like this</b><p>${esc(x.say)}</p></div>`:""}
    ${x.avoid?`<div class="pkavoid"><b>Don't</b><p>${esc(x.avoid)}</p></div>`:""}
    ${x.links?`<div class="pklinks">${x.links.map(l=>`<a href="${safeUrl(l.url)}" target="_blank" rel="noopener">${esc(l.label)} ↗</a>`).join("")}</div>`:""}`}
// [[sec:ID]] in a pack section becomes a link that opens that section (the id is limited to word characters, so it is safe in HTML)
function secRefs(p,h){return h.replace(/\[\[sec:([\w-]+)\]\]/g,(m,id)=>{const t=(p.sections||[]).find(y=>y.id===id);
  return t?`<a href="#" class="pkref" data-ref="${id}">${esc(t.h)} \u2192</a>`:""})}
// short cells read fine as a table; long prose cells (the "filters" or "gaps" style) read better as one card per row
function secTable(t){const long=t.rows.some(rw=>rw.slice(1).some(c=>String(c).length>60));
  if(!long)return `<div class="prtab"><table><thead><tr>${t.cols.map(c=>`<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${t.rows.map(rw=>`<tr>${rw.map((c,i)=>i?`<td>${gl(c)}</td>`:`<th scope="row">${gl(c)}</th>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  return `<div class="prcards">${t.rows.map(rw=>`<div class="prcard"><div class="prct"><span>${esc(t.cols[0])}</span>${gl(rw[0])}</div>${rw.slice(1).map((c,i)=>`<div class="prcf${/careful|don.?t|avoid|risk/i.test(t.cols[i+1]||"")?" warn":""}"><span>${esc(t.cols[i+1]||"")}</span><div>${gl(c)}</div></div>`).join("")}</div>`).join("")}</div>`}
const packOf=job=>P.packs.find(p=>p.job===job);
const pmark=(job,sid)=>(P.ps[job]||{})[sid]||{};
function packStats(p,qs){qs=qs||qstate();const S2=p.sections||[],rd=S2.filter(x=>pmark(p.job,x.id).read).length,rv=S2.filter(x=>pmark(p.job,x.id).revisit).length;
  const t=P.tracks.find(x=>x.id==="pk"+p.job),ids=t.questions.map(q=>q.id),runs=P.attempts.filter(a=>a.track===t.id&&a.n);
  return {n:S2.length,rd,rv,mins:S2.reduce((m,x)=>m+(x.minutes||2),0),left:S2.filter(x=>!pmark(p.job,x.id).read).reduce((m,x)=>m+(x.minutes||2),0),
    qn:ids.length,ok:ids.filter(id=>qs[id]?.ok).length,missed:ids.filter(id=>qs[id]&&!qs[id].ok).length,
    best:runs.length?Math.max(...runs.map(a=>pct(a.correct,a.n))):null,last:runs.length?pct(runs.at(-1).correct,runs.at(-1).n):null,runs:runs.length}}
function packWhen(p){const a=(S.applications||[]).find(x=>x.id===p.job);return a&&a.interview_at?new Date(a.interview_at):null}
function packsCard(qs){if(!P.packs.length)return "";
  const now=Date.now(),L=[...P.packs].sort((x,y)=>((packWhen(x)||0)<now)-((packWhen(y)||0)<now)||(packWhen(x)||9e15)-(packWhen(y)||9e15));
  return `<div class="card pkhome"><h3>🎯 Interview packs</h3><div class="help">Read every section, mark it read (or flag it to revisit), then take the pack test until you score 90%+.</div>
  <div class="pkrows">${L.map(p=>{const s=packStats(p,qs),w=packWhen(p),up=w&&w>now,days=w?Math.round((w-now)/864e5):null;
    return `<div class="pkrow"><div class="pkt"><b>${esc(p.title)}</b><div class="help">${esc(p.for||"")}${up?` · <span class="pkdue">${days>1?"in "+days+" days":days===1?"tomorrow":"today"}</span>`:""}</div>
      <div class="pbar"><i style="width:${pct(s.rd,s.n)}%"></i></div><div class="help">${s.rd}/${s.n} read${s.rv?` · 🔖 ${s.rv} to revisit`:""}${s.left?` · ~${s.left} min left`:""} · test best ${s.best!=null?s.best+"%":"–"}</div></div>
      <div class="pbtns"><button class="btn sm" data-pack="${p.job}">📖 Open</button><button class="btn sm primary" data-ptest="${p.job}">Test me</button></div></div>`}).join("")}</div></div>`}
function packView(job){const p=packOf(job);if(!p)return toast("No interview pack for #"+job);Q=null;const s=packStats(p);
  const st=x=>{const m=pmark(job,x.id);return (m.read?`<span class="chip c-green" title="Read ${esc(m.read)}">\u2713 read</span>`:`<span class="chip">${x.minutes||2} min</span>`)+(m.revisit?` <span class="chip c-amber">\ud83d\udd16 revisit</span>`:"")};
  let lastG="";
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pBack">← All areas</button><h2>${esc(p.icon||"🎯")} ${esc(p.title)}</h2><span class="help">${esc(p.for||"")}</span></div>
  <div class="card pkhead"><div><div class="pbar"><i style="width:${pct(s.rd,s.n)}%"></i></div>
    <div class="help"><b>${s.rd}/${s.n}</b> sections read${s.rv?` · 🔖 <b>${s.rv}</b> to revisit`:""} · ~${s.mins} min total · test: ${s.ok}/${s.qn} questions mastered${s.best!=null?` · best ${s.best}%, last ${s.last}%`:""}</div></div>
    <div class="pbtns">${s.rd<s.n?`<button class="btn primary" id="pkNext">${s.rd?"Continue reading":"Start reading"}</button>`:""}
      <button class="btn ${s.rd>=s.n?"primary":""}" id="pkTest">Test me (all ${s.qn})</button>${s.rd&&s.rd<s.n?`<button class="btn" id="pkTestR">Test only what I've read</button>`:""}
      ${s.missed?`<button class="btn" id="pkMiss">🔁 Retry missed (${s.missed})</button>`:""}${s.rv?`<button class="btn" id="pkRev">🔖 Revisit list</button>`:""}</div></div>
  <div class="pklist">${(p.sections||[]).map((x,i)=>{const g=x.group&&x.group!==lastG?`<div class="pkgroup">${esc(x.group)}</div>`:"";lastG=x.group||lastG;
    return g+`<button class="card pkitem${pmark(job,x.id).read?" done":""}" data-sid="${esc(x.id)}"><span class="pnum">${i+1}</span><span class="pkh">${esc(x.h)}</span><span class="pkst">${st(x)}</span></button>`}).join("")}</div>`;
  pe("#pBack").onclick=home;
  document.querySelectorAll("#v-prep .pkitem").forEach(b=>b.onclick=()=>packRead(job,b.dataset.sid));
  const nx=pe("#pkNext");if(nx)nx.onclick=()=>packRead(job,(p.sections.find(x=>!pmark(job,x.id).read)||p.sections[0]).id);
  pe("#pkTest").onclick=()=>packTest(job);
  const tr=pe("#pkTestR");if(tr)tr.onclick=()=>packTest(job,"read");
  const pm=pe("#pkMiss");if(pm)pm.onclick=()=>packTest(job,"missed");
  const rv=pe("#pkRev");if(rv)rv.onclick=()=>packRead(job,p.sections.find(x=>pmark(job,x.id).revisit).id,true);
  window.scrollTo(0,0)}
async function setMark(job,sid,mark,on){try{const r=await api("POST",`/api/packs/${job}/mark`,{sec:sid,mark,on});P.ps[job]=r.state||{}}catch(e){toast("Not saved: "+e.message)}}
function packRead(job,sid,revOnly){const p=packOf(job),L=revOnly?p.sections.filter(x=>pmark(job,x.id).revisit):p.sections,i=L.findIndex(x=>x.id===sid),x=L[i];if(!x)return packView(job);
  const m=pmark(job,sid),qn=(P.tracks.find(t=>t.id==="pk"+job).questions||[]).filter(q=>q.s===sid).length;
  pe("#prepStage").innerHTML=`<div class="pnav"><button class="btn sm" id="pBack">← ${esc(p.title)}</button><span class="help">${revOnly?"🔖 Revisit ":"Section "}${i+1} of ${L.length}${x.group?" · "+esc(x.group):""} · ${x.minutes||2} min</span><span class="help pkkeys">keys: → next · ← back · R revisit · Esc pack</span></div>
  <div class="pread pkwrap"><div class="pbar pkprog" title="${packStats(p).rd} of ${p.sections.length} read"><i style="width:${pct(packStats(p).rd,p.sections.length)}%"></i></div><section class="card prsec pkread"><h2>${esc(x.h)}</h2>${secRefs(p,secBody(x))}</section></div>
  <div class="pnav pkbar pkwrap">${i>0?`<button class="btn" id="pkPrev">←<span class="lg"> Previous</span></button>`:""}
    <button class="btn ${m.revisit?"c-amber":""}" id="pkFlag" aria-pressed="${!!m.revisit}">${m.revisit?"🔖 Flagged<span class=\"lg\"> to revisit</span>":"🔖 <span class=\"lg\">Revisit </span>later"}</button>
    <span style="flex:1"></span>${qn?`<button class="btn sm" id="pkQ">Quiz<span class="lg"> this section</span> (${qn})</button>`:""}
    ${m.read?`<button class="btn" id="pkUnread" title="Read ${esc(m.read)}">✓<span class="lg"> Read ·</span> undo</button>`:""}
    <button class="btn primary" id="pkDone">${m.read?(i+1<L.length?"Next →":"Back to pack"):i+1<L.length?"Mark read & next →":"Mark read & finish"}</button></div>`;
  const go=d=>{const y=L[i+d];y?packRead(job,y.id,revOnly):packView(job)};
  document.querySelectorAll("#v-prep .pkref").forEach(a=>a.onclick=e=>{e.preventDefault();packRead(job,a.dataset.ref)});
  pe("#pBack").onclick=()=>packView(job);const pv=pe("#pkPrev");if(pv)pv.onclick=()=>go(-1);
  pe("#pkFlag").onclick=async()=>{await setMark(job,sid,"revisit",!m.revisit);packRead(job,sid,revOnly&&!m.revisit?false:revOnly)};
  const un=pe("#pkUnread");if(un)un.onclick=async()=>{await setMark(job,sid,"read",false);packRead(job,sid,revOnly)};
  pe("#pkDone").onclick=async()=>{if(!m.read)await setMark(job,sid,"read",true);
    if(revOnly&&m.revisit&&confirm("Got it now? OK clears the revisit flag."))await setMark(job,sid,"revisit",false);
    const L2=revOnly?p.sections.filter(y=>pmark(job,y.id).revisit):L;const nxt=revOnly?L2.find((y,k)=>p.sections.indexOf(y)>p.sections.indexOf(x)):L[i+1];
    nxt?packRead(job,nxt.id,revOnly):packView(job)};
  const pq=pe("#pkQ");if(pq)pq.onclick=()=>packTest(job,"sec:"+sid);
  // phones: swipe left = same as the main button (mark read & next), swipe right = previous
  const rd=document.querySelector("#v-prep .pkread");if(rd){rd.insertAdjacentHTML("afterend",`<div class="pkswipe">Swipe left: read &amp; next · right: back</div>`);let x0=null,y0=0;
    rd.addEventListener("touchstart",e=>{const t=e.touches[0];x0=t.clientX;y0=t.clientY},{passive:true});
    rd.addEventListener("touchend",e=>{if(x0===null)return;const t=e.changedTouches[0],dx=t.clientX-x0,dy=t.clientY-y0;x0=null;
      if(Math.abs(dx)<70||Math.abs(dx)<Math.abs(dy)*1.5)return;if(dx<0)pe("#pkDone").click();else if(i>0)go(-1)},{passive:true})}
  window.scrollTo(0,0)}
function packTest(job,which){const p=packOf(job),t=P.tracks.find(x=>x.id==="pk"+job),qs=qstate();let qq=t.questions,lab="full test";
  if(which==="read"){const rd=new Set(p.sections.filter(x=>pmark(job,x.id).read).map(x=>x.id));qq=qq.filter(q=>!q.s||rd.has(q.s));lab="what I've read"}
  else if(which==="missed"){qq=qq.filter(q=>qs[q.id]&&!qs[q.id].ok);lab="retry missed"}
  else if(which&&which.startsWith("sec:")){const sid=which.slice(4);qq=qq.filter(q=>q.s===sid);lab=(p.sections.find(x=>x.id===sid)||{}).h||"section"}
  startQuiz({mode:"pack",track:t.id,title:`${p.title}: ${lab}`,ids:shuffle(qq.map(q=>q.id))})}
function packSecBtn(q){if(!q.s||!q.t.startsWith("pk"))return "";const job=+q.t.slice(2),x=(packOf(job)?.sections||[]).find(y=>y.id===q.s);
  return x?`<button class="btn sm" data-psec="${job}:${esc(x.id)}">📖 Re-read: ${esc(x.h)}</button>`:""}

// keyboard: 1-6 toggles options, Enter checks or moves on, Left/Right step through answered questions
document.addEventListener("keydown",e=>{if(!Q&&document.querySelector("#v-prep.on #pkDone")&&!document.querySelector("#gpanel.open")&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)&&!e.metaKey&&!e.ctrlKey&&!e.altKey){
    const b={ArrowRight:"#pkDone",ArrowLeft:"#pkPrev",r:"#pkFlag",R:"#pkFlag",Escape:"#pBack"}[e.key];const el=b&&pe(b);if(el){e.preventDefault();el.click();return}}
  if(e.key==="Escape"&&document.querySelector("#gpanel.open")){closeTerm();return}
  if(document.querySelector("#gpanel.open"))return;
  if(!Q||!document.querySelector("#v-prep.on")||/INPUT|TEXTAREA|SELECT|BUTTON|^A$/.test(e.target.tagName)&&e.target.name!=="po")return;
  if(e.key==="ArrowLeft"&&Q.view>0){e.preventDefault();render(Q.view-1);return}
  if(e.key==="ArrowRight"&&Q.view<Q.i){e.preventDefault();render(Q.view+1);return}
  if(e.key>="1"&&e.key<="6"&&!Q.checked&&Q.view===Q.i){const inp=document.querySelectorAll("#v-prep .popt input")[+e.key-1];if(inp&&!inp.disabled){inp.checked=inp.type==="radio"?true:!inp.checked;e.preventDefault()}}
  else if(e.key==="Enter"){e.preventDefault();check()}});
// a refresh can reopen the Prep tab before this file loaded: start it now, and refill the job list once /api/state arrives
if(document.querySelector("#v-prep.on"))loadPrep().catch(e=>toast("Prep: "+e.message));
(function waitJobs(n){if(S.applications.length){if(P.loaded&&!Q&&document.querySelector("#v-prep.on")&&document.querySelector("#pjSel")&&!document.querySelector("#pjSel option"))home();return}if(n<60)setTimeout(()=>waitJobs(n+1),250)})(0);
})();