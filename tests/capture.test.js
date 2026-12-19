// node --test tests/capture.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const code = fs.readFileSync(path.join(__dirname, "../extension/capture.js"), "utf8");
const base = {id:42, state:"in_progress", url:"https://cdn.example.com/video.mp4", filename:"D:\\video.mp4",
  totalBytes:12*1048576, danger:"safe", referrer:"https://site.example/movies"};
const enabled = {capture_enabled:true, capture_min_mb:5};
async function run(settings, item={}, flags={}) {
  const calls=[];
  let onMessage, created, paused = false;
  const chrome = {
    runtime:{onMessage:{addListener:f=>{onMessage=f;}}},
    downloads:{
      onCreated:{addListener:f=>{created=f;}},
      search:async()=>[{...base,paused,...item,...(flags.interrupted && paused ? {state:"interrupted"} : {})}],
      pause:async()=>{paused=true;calls.push("pause");}, resume:async()=>calls.push("resume"), cancel:async()=>calls.push("cancel")
    }
  };
  const fetch = async (url, opts)=>{
    if(url.endsWith("/ping")) {
      if(flags.offline) throw Error("offline");
      return {json:async()=>({settings,capture_protocol:flags.old?1:2})};
    }
    if(url.endsWith("/capture_decision")) {
      const accept = JSON.parse(opts.body).accept;
      calls.push(accept?"confirmed":"declined");
      return {json:async()=>({ok:accept && !flags.expired})};
    }
    calls.push("accept");
    assert.equal(JSON.parse(opts.body).name,"video.mp4");
    if (flags.timeout) throw new Error("timeout");
    return {json:async()=>flags.rejected?{ok:false}:{ok:true,task_id:"queued",ready:!flags.queued,token:"transfer"}};
  };
  vm.runInNewContext(code,{chrome,fetch,AbortSignal,URL,setTimeout});
  if(flags.alt)onMessage({type:"WZ_ALT_BYPASS",url:base.url},{tab:{id:1}});
  await created({...base,...item});
  return calls;
}
test("missing or disabled switch never pauses a browser download",async()=>{
  assert.deepEqual(await run({}),[]);
  assert.deepEqual(await run({capture_enabled:false}),[]);
  assert.deepEqual(await run(enabled,{}, {offline:true}),[]);
});
test("accept before cancellation and restore rejected handoff",async()=>{
  assert.deepEqual(await run(enabled),["pause","accept","confirmed","cancel"]);
  assert.deepEqual(await run(enabled,{}, {old:true}),[]);
  for (const flags of [{queued:true},{timeout:true}])
    assert.deepEqual(await run(enabled,{},flags),["pause","accept","resume"]);
  assert.deepEqual(await run(enabled,{}, {expired:true}),["pause","accept","confirmed","resume"]);
  assert.deepEqual(await run(enabled,{}, {interrupted:true}),["pause","accept","declined"]);
  assert.deepEqual(await run(enabled,{}, {rejected:true}),["pause","accept","resume"]);
});
test("skip Alt, private, extension, paused, small, unsafe and excluded domains",async()=>{
  for(const item of [{incognito:true},{byExtensionId:"id"},{paused:true},{totalBytes:1048576},{danger:"uncommon"},{filename:"example.torrent"}])
    assert.deepEqual(await run(enabled,item),[]);
  assert.deepEqual(await run(enabled,{}, {alt:true}),[]);
  for(const capture_exclude of ["example.com", "site.example", "*.example.com"])
    assert.deepEqual(await run({...enabled,capture_exclude}),[]);
});
