"use strict";
const $ = (s) => document.querySelector(s);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let token="", latest=null, lastSignature="", queryLoaded=false, toastTimer;
const views=["overview","operations","cases","architecture","evidence"];
function navigate(name,scroll=true){
  if(!views.includes(name))name="overview";
  document.querySelectorAll(".view").forEach((v)=>v.hidden=v.id!=="view-"+name);
  document.querySelectorAll(".header nav [data-view]").forEach((b)=>b.setAttribute("aria-current",b.dataset.view===name?"page":"false"));
  if(location.hash!=="#"+name)history.replaceState(null,"","#"+name);
  if(scroll)window.scrollTo({top:0,behavior:"instant"});
  if(name==="evidence")loadEvidence();
}
document.addEventListener("click",(e)=>{
  const link=e.target.closest("[data-view]");
  if(link){e.preventDefault();navigate(link.dataset.view);}
});
window.addEventListener("hashchange",()=>navigate(location.hash.slice(1)));
function toast(message){
  $("#toast").textContent=message;$("#toast").hidden=false;
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("#toast").hidden=true,5000);
}
async function api(path,options={}){
  const response=await fetch(path,options);
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||"The request could not be completed.");
  return data;
}
async function action(name){
  try{
    await api("/api/actions",{method:"POST",headers:{"Content-Type":"application/json","X-Demo-Token":token},body:JSON.stringify({action:name})});
    if(name!=="headless" && !["verify","resume","replay","delta"].includes(name)){queryLoaded=false;lastSignature="";}
    document.querySelectorAll(".action").forEach((b)=>b.disabled=true);
    setTimeout(poll,100);
  }catch(error){toast(error.message);}
}
document.querySelectorAll("[data-action]").forEach((b)=>b.addEventListener("click",()=>action(b.dataset.action)));
$("#interrupt-button").addEventListener("click",()=>action($("#fault-boundary").value));
function render(s){
  latest=s;const f=s.facts,busy=s.busy||s.state==="RUNNING";
  $("#hero-state").textContent=s.state.replaceAll("_"," ");
  $("#hero-records").textContent=f.messages;$("#hero-pages").textContent=f.checkpoint+" / "+f.pages;
  $("#metric-records").textContent=f.messages;$("#metric-pages").textContent=f.checkpoint+" / "+f.pages;
  $("#metric-lag").textContent=f.pending_exports;$("#metric-duplicates").textContent=f.duplicates;
  $("#revision-count").textContent=f.revisions;$("#export-count").textContent=f.exported;
  $("#search-count").textContent=f.search_documents;$("#sqlite-version").textContent=s.sqlite_version;
  $("#page-progress").max=f.pages;$("#page-progress").value=f.checkpoint;
  $("#progress-label").textContent=f.checkpoint+" / "+f.pages+" PAGES";
  $("#lab-state").textContent=s.state.replaceAll("_"," ");
  $("#lab-state").className="badge"+(["INTERRUPTED","RECOVERY_REQUIRED","ERROR"].includes(s.state)?" warn":s.state==="READY"?" neutral":"");
  document.querySelectorAll(".action").forEach((b)=>b.disabled=busy);
  $("#resume-button").disabled=busy||!["INTERRUPTED","RECOVERY_REQUIRED","ERROR"].includes(s.state);
  $("#replay-button").disabled=busy||s.state!=="COMPLETE";
  $("#delta-button").disabled=busy||s.state!=="COMPLETE"||f.dataset_version!==1;
  $("#delta-button").textContent=f.dataset_version===2?"Delta applied ✓":"Apply 5 updates + 5 new";
  $("#verify-button").disabled=busy||!f.messages;
  let title="Ready for a deterministic run.",detail="The initial feed contains 100 unique messages and 20 repeated deliveries.",symbol="○",warn=false;
  if(busy){title="Worker active. Reading committed state.";detail="A standalone child process commits each page before its projections advance.";symbol="↻";}
  else if(s.state==="COMPLETE" && s.verification?.status!=="PASS"){title="Processing complete. Integrity needs attention.";detail="Inspect the invariant results before relying on this state.";symbol="!";warn=true;}
  else if(s.state==="COMPLETE"){title="Committed. Exported. Verified.";detail=f.messages+" unique bulletins, "+f.revisions+" durable revisions. Duplicate delivery did not create duplicate records.";symbol="✓";}
  else if(["INTERRUPTED","RECOVERY_REQUIRED"].includes(s.state)){title="Process interrupted. Durable state survived.";detail=f.messages+" records and page "+f.checkpoint+" are committed. "+f.pending_exports+" revisions await export. Resume reopens SQLite and replays the durable outbox.";symbol="!";warn=true;}
  else if(s.state==="ERROR"){title="The bounded worker reported a failure.";detail=s.error||"Inspect the local diagnostic, then resume.";warn=true;symbol="!";}
  if(busy && s.read_status==="RETRYING"){detail="The read model is initialising or briefly locked. Showing the last available snapshot from "+new Date(s.observed_at).toISOString()+"; polling will retry.";}
  $("#state-banner").className="state-banner"+(warn?" warn":"");
  $("#state-banner").innerHTML='<span class="status-symbol">'+symbol+'</span><div><strong>'+esc(title)+'</strong><p>'+esc(detail)+'</p></div>';
  const v=s.verification;
  $("#verification-status").textContent=v?v.status:"NOT RUN";
  $("#verification-status").className="badge"+(!v?" neutral":v.status==="PASS"?"":" warn");
  if(v){
    $("#checks").innerHTML=v.checks.map((c)=>'<div class="check-row"><span class="'+(c.pass?"":"fail")+'">'+(c.pass?"✓":"○")+'</span><div><strong>'+esc(c.name)+'</strong><small>'+esc(c.detail)+'</small></div></div>').join("");
    $("#semantic-digest").textContent=v.semantic_sha256;
  }else{$("#checks").innerHTML='<p class="subtle">Complete a scenario to compare six invariants against the deterministic baseline.</p>';$("#semantic-digest").textContent="Not calculated";}
  $("#event-log").innerHTML=s.events.map((e)=>'<li><strong>'+esc(e.name)+'</strong><time>'+esc(new Date(e.at).toISOString().slice(11,19))+' UTC</time><p>'+esc(e.detail)+'</p></li>').join("");
  if(s.headless){
    const h=s.headless;
    $("#headless-case-result").textContent=h.status+" · "+h.messages+" records · no dashboard import";
    $("#headless-result").innerHTML='<span class="status-symbol">✓</span><div><strong>Headless worker: '+esc(h.status)+'</strong><p>'+h.messages+' records verified in a separate child workspace. The worker imports no dashboard or HTTP layer.</p></div>';
  }
  const signature=f.search_documents+"-"+f.revisions+"-"+s.state;
  if(f.search_documents && !busy && signature!==lastSignature){lastSignature=signature;runQuery();}
}
async function poll(){try{render(await api("/api/status"));}catch(error){$("#hero-state").textContent="UNAVAILABLE";}}
async function runQuery(){
  try{
    const name=$("#query-name").value;
    const params=new URLSearchParams({name:name,q:$("#query-text").value,topic:$("#query-topic").value});
    const r=await api("/api/query?"+params.toString());
    $("#result-count").textContent=r.count+" ROW"+(r.count===1?"":"S");
    $("#query-sql").textContent=(r.sql||"No index yet.")+"\n\nBound parameters: "+JSON.stringify(r.parameters);
    $("#query-plan").textContent="EXPLAIN QUERY PLAN\n"+r.plan.map((p)=>p.detail).join("\n");
    if(!r.rows.length){$("#query-results").innerHTML='<div class="empty"><span>⌕</span><h3>No matching committed records.</h3><p>Try a sample query or run the initial feed.</p></div>';return;}
    const columns=r.columns;
    $("#query-results").innerHTML='<table><thead><tr>'+columns.map((c)=>'<th>'+esc(c.replaceAll("_"," "))+'</th>').join("")+'</tr></thead><tbody>'+r.rows.map((row)=>'<tr>'+columns.map((c)=>{
      const value=row[c];
      if(c==="id" && String(value).startsWith("synthetic-"))return '<td><button class="row-link" data-document="'+esc(value)+'">'+esc(value)+'</button></td>';
      if(c==="sha256")return '<td class="hash" title="'+esc(value)+'">'+esc(String(value).slice(0,12))+'…</td>';
      if(c==="provenance")return '<td title="'+esc(value)+'">Synthetic source + SHA-256</td>';
      return '<td>'+esc(value)+'</td>';
    }).join("")+'</tr>').join("")+'</tbody></table>';
    queryLoaded=true;
  }catch(error){toast(error.message);}
}
$("#query-form").addEventListener("submit",(e)=>{e.preventDefault();runQuery();});
$("#query-name").addEventListener("change",()=>{
  const search=$("#query-name").value==="search";
  $("#query-text").disabled=!search;$("#query-topic").disabled=!search;runQuery();
});
document.querySelectorAll("[data-example]").forEach((b)=>b.addEventListener("click",()=>{
  const source=b.dataset.example==="sources";
  $("#query-name").value=source?"sources":"search";$("#query-text").disabled=source;$("#query-topic").disabled=source;
  if(!source)$("#query-text").value=b.dataset.example;
  $("#query-topic").value="";runQuery();
}));
document.addEventListener("click",async(e)=>{
  const target=e.target.closest("[data-document]");
  if(!target)return;
  try{
    const d=await api("/api/document?id="+encodeURIComponent(target.dataset.document));
    $("#document-title").textContent=d.insight_summary;$("#document-body").textContent=d.evidence_text;
    $("#document-meta").innerHTML='<strong>Source</strong>'+esc(d.source_name)+' · '+esc(d.topic)+'<strong>Content SHA-256</strong><code>'+esc(d.content_hash)+'</code><strong>Provenance</strong><code>'+esc(JSON.stringify(d.source_provenance,null,2))+'</code>';
    $("#lineage-dialog").showModal();
  }catch(error){toast(error.message);}
});
$("#close-dialog").addEventListener("click",()=>$("#lineage-dialog").close());
document.querySelectorAll(".code-load").forEach((b)=>b.addEventListener("click",async()=>{
  try{const r=await api("/api/code?id="+b.dataset.code);$("#code-"+b.dataset.code).textContent=r.file+" · line "+r.line+"\n\n"+r.code;b.textContent="Source loaded ✓";}catch(error){toast(error.message);}
}));
async function loadEvidence(){
  try{
    const e=await api("/api/evidence"),t=e.acceptance,b=e["browser-validation"];
    $("#test-status").textContent=t.status;$("#test-status").className="badge"+(t.status==="PASS"?"":" neutral");
    $("#test-count").textContent=t.tests===undefined?"—":t.tests+" tests";
    $("#test-description").textContent=t.tests===undefined?"Run the verification command to create a source-bound receipt.":t.failures+" failures · "+t.errors+" errors · "+t.skipped+" skipped";
    $("#test-meta").textContent=t.at?new Date(t.at).toISOString()+" / Python "+t.python:"No acceptance receipt yet.";
    $("#browser-status").textContent=b.status||"NOT RUN";$("#browser-status").className="badge"+(b.status==="PASS"?"":" neutral");
    $("#browser-count").textContent=b.checks?b.checks.length+" checks":"—";
    $("#browser-description").textContent=b.summary||"Interactive validation has not yet been recorded.";
    $("#browser-meta").textContent=b.at||"";
    $("#provenance-list").innerHTML=(e["source-provenance"].source_files||[]).map((f)=>'<li><code>'+esc(f.file)+'</code><span>'+esc(f.reuse)+'</span><span>SHA-256 '+esc(f.sha256)+'</span></li>').join("");
  }catch(error){toast(error.message);}
}
$("#refresh-evidence").addEventListener("click",loadEvidence);
(async()=>{navigate(location.hash.slice(1)||"overview",false);try{token=(await api("/api/session")).token;await poll();setInterval(poll,650);}catch(error){toast(error.message);}})();
