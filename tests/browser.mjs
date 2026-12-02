/** End-to-end acceptance of the local synthetic portfolio. No external navigation. */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),"..");
const base=process.env.RELAY_DEMO_URL || "http://127.0.0.1:8768";
if(!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(base))throw new Error("Browser validation is loopback-only");
const screenshots=path.join(root,"docs","screenshots");
fs.mkdirSync(screenshots,{recursive:true});
const browser=await chromium.launch({headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1050},deviceScaleFactor:1});
const checks=[],consoleErrors=[],outside=[];
page.on("pageerror",error=>consoleErrors.push(error.message));
page.on("request",request=>{if(!request.url().startsWith(base+"/"))outside.push(request.url());});
async function check(name,fn){await fn();checks.push({name,status:"PASS"});}
const expect=(condition,message)=>{if(!condition)throw new Error(message);};
async function state(){return page.evaluate(async()=>await(await fetch("/api/status")).json());}
async function settled(expected="COMPLETE"){
  const deadline=Date.now()+45000;
  while(Date.now()<deadline){
    const s=await state();
    if(!s.busy&&s.state===expected){await page.waitForTimeout(850);return s;}
    if(s.state==="ERROR")throw new Error("Worker failed: "+JSON.stringify(s));
    await page.waitForTimeout(200);
  }
  throw new Error("Timed out waiting for "+expected+": "+JSON.stringify(await state()));
}
async function nav(view){await page.locator('.header nav [data-view="'+view+'"]').click();}
async function control(locator){
  const [response]=await Promise.all([
    page.waitForResponse(r=>r.url()===base+"/api/actions"&&r.request().method()==="POST"),
    locator.click()
  ]);
  expect(response.status()===202,"Control was rejected: "+await response.text());
}
try{
  await page.goto(base,{waitUntil:"networkidle"});
  await check("Overview renders and source facts are scoped",async()=>{
    await page.getByRole("heading",{name:"Recoverable data ingestion with SQLite", exact:true}).waitFor();
    expect(await page.locator(".proof-strip").innerText().then(t=>t.includes("62,909")),"Historical index count absent");
    await page.screenshot({path:path.join(screenshots,"01-overview-desktop.png"),fullPage:true});
  });
  await nav("operations");
  await check("Clean ingestion and automatic integrity verification",async()=>{
    await control(page.locator("#run-button"));
    const s=await settled();
    expect(s.facts.messages===100&&s.facts.revisions===100,"Incorrect clean cardinality: "+JSON.stringify(s));
    expect(s.verification.status==="PASS","Clean verification failed");
  });
  const baseline=(await state()).verification.semantic_sha256;
  await check("FTS query and real query plan",async()=>{
    await page.locator("#query-text").fill("checkpoint");
    await page.locator("#query-form").getByRole("button",{name:/Run query/}).click();
    await page.waitForFunction(()=>document.querySelector("#result-count").textContent==="25 ROWS");
    await page.locator(".sql-details summary").click();
    expect((await page.locator("#query-sql").innerText()).includes("MATCH ?"),"No parameterized FTS SQL shown");
    expect((await page.locator("#query-plan").innerText()).includes("VIRTUAL TABLE"),"No real FTS query plan");
  });
  await check("Clickable synthetic source lineage",async()=>{
    await page.locator("[data-document]").first().click();
    await page.locator("#lineage-dialog").waitFor({state:"visible"});
    expect((await page.locator("#document-meta").innerText()).includes("SYNTHETIC"),"Missing synthetic lineage");
    await page.locator("#close-dialog").click();
  });
  await check("Named source grouping and revision queries",async()=>{
    await page.locator("#query-name").selectOption("sources");
    await page.waitForFunction(()=>document.querySelector("#result-count").textContent==="4 ROWS");
    await page.locator("#query-name").selectOption("revisions");
    await page.waitForFunction(()=>document.querySelector("#result-count").textContent==="100 ROWS");
  });
  await check("Duplicate replay preserves source semantic digest",async()=>{
    await control(page.locator("#replay-button"));
    const s=await settled();
    expect(s.facts.revisions===100&&s.verification.semantic_sha256===baseline,"Replay changed canonical result");
  });
  await check("Delta creates five new identities and five content revisions",async()=>{
    await control(page.locator("#delta-button"));
    const s=await settled();
    expect(s.facts.messages===105&&s.facts.revisions===110,"Delta cardinality failed");
    expect(s.verification.status==="PASS","Delta verification failed");
    await page.locator("#query-name").selectOption("search");
    await page.locator("#query-text").fill("checkpoint");
    await page.locator("#query-form").getByRole("button",{name:/Run query/}).click();
    await page.screenshot({path:path.join(screenshots,"02-operations-desktop.png"),fullPage:true});
  });
  await check("Before-commit child interruption and transactional recovery",async()=>{
    await page.locator("#fault-boundary").selectOption("fault_before");
    await control(page.locator("#interrupt-button"));
    let s=await settled("INTERRUPTED");
    expect(s.facts.messages===40&&s.facts.checkpoint===4,"Uncommitted page leaked");
    await control(page.locator("#resume-button"));
    s=await settled();
    expect(s.verification.status==="PASS"&&s.verification.semantic_sha256===baseline,"Before-commit recovery diverged");
  });
  await check("After-commit interruption exposes outbox lag, then recovers",async()=>{
    await page.locator("#fault-boundary").selectOption("fault_after");
    await control(page.locator("#interrupt-button"));
    let s=await settled("INTERRUPTED");
    expect(s.facts.messages===50&&s.facts.exported===40&&s.facts.pending_exports===10,"Durable/export boundary was not preserved");
    await page.screenshot({path:path.join(screenshots,"03-interrupted-boundary.png"),fullPage:true});
    await control(page.locator("#resume-button"));
    s=await settled();
    expect(s.verification.status==="PASS"&&s.verification.semantic_sha256===baseline,"Outbox recovery diverged");
  });
  await nav("architecture");
  await check("Architecture and independent worker proof",async()=>{
    await control(page.getByRole("button",{name:/Run headless proof/}));
    const headless=await settled();
    expect(headless.headless?.status==="PASS"&&!headless.headless.dashboard_imported,"Headless integrity or independence failed");
    expect((await state()).facts.messages===100,"Headless proof changed active operations");
    await page.screenshot({path:path.join(screenshots,"04-architecture.png"),fullPage:true});
  });
  await nav("cases");
  await check("Case studies expose actual included code",async()=>{
    await page.locator(".code-detail").first().locator("summary").click();
    await page.locator('[data-code="ledger"]').click();
    await page.waitForFunction(()=>document.querySelector("#code-ledger").textContent.includes("def ingest_page"));
    expect((await page.locator(".performance-case").innerText()).includes("Cold start was slower"),"Benchmark caveat absent");
    await page.screenshot({path:path.join(screenshots,"05-case-studies.png"),fullPage:true});
  });
  await nav("evidence");
  await check("Evidence register and downloadable real JSON",async()=>{
    const response=await page.request.get(base+"/api/download");
    const e=await response.json();
    expect(e.historical.discovery.before_reads===1273&&e.historical.discovery.warm_reads===4,"Historical receipt missing");
    expect(e.historical.provenance_index.rows===62909,"Frozen index fact missing");
    expect(e.acceptance.status==="PASS","Automated acceptance not passing");
    await page.getByRole("button",{name:/Refresh receipts/}).click();
  });
  await check("Responsive mobile navigation and contained layout",async()=>{
    await page.setViewportSize({width:390,height:844});
    await nav("overview");
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"Overview overflows mobile viewport");
    await page.screenshot({path:path.join(screenshots,"06-overview-mobile.png"),fullPage:true});
    await nav("operations");
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"Operations overflow mobile viewport");
    await control(page.locator("#verify-button"));await settled();
    await page.screenshot({path:path.join(screenshots,"07-operations-mobile.png"),fullPage:true});
  });
  await check("No external requests or JavaScript runtime errors",async()=>{
    expect(outside.length===0,"Unexpected external request: "+outside.join(","));
    expect(consoleErrors.length===0,"JavaScript error: "+consoleErrors.join(","));
  });
  const sourceHash=crypto.createHash("sha256").update(fs.readFileSync(path.join(root,"static","app.js"))).digest("hex");
  const receipt={at:new Date().toISOString(),status:"PASS",checks,summary:"Desktop and mobile controls, SQL/FTS, lineage, both crash boundaries, headless execution and evidence download passed.",browser:await browser.version(),viewport_desktop:"1440 × 1050",viewport_mobile:"390 × 844",app_js_sha256:sourceHash,external_requests:outside.length,page_errors:consoleErrors.length,screenshots:fs.readdirSync(screenshots).filter(f=>f.endsWith(".png")&&f!=="debug-failure.png")};
  fs.writeFileSync(path.join(root,"evidence","browser-validation.json"),JSON.stringify(receipt,null,2));
  console.log(JSON.stringify({status:receipt.status,checks:checks.length,screenshots:receipt.screenshots.length}));
}catch(error){
  fs.writeFileSync(path.join(root,"evidence","browser-validation.json"),JSON.stringify({at:new Date().toISOString(),status:"FAIL",checks,error:error.message,page_errors:consoleErrors},null,2));
  await page.screenshot({path:path.join(screenshots,"debug-failure.png"),fullPage:true});
  throw error;
}finally{await browser.close();}
