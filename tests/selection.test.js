const test = require("node:test");
const assert = require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const code=file=>fs.readFileSync(path.resolve(__dirname,'../extension',file),'utf8');
const popup=code('popup.js');
const clip=(start,end)=>popup.slice(popup.indexOf(start),popup.indexOf(end,popup.indexOf(start)));
const report={};
async function yt(){
  const tabUrl='https://www.youtube.com/watch?v=01234567890&list=PL123&index=9';
  const sent=[];
  const ctx=vm.createContext({URL,globalThis:null,window:null,showMsg(){},activeTabId:1,desktopOnline:true,chrome:{
    tabs:{get:async()=>({active:true,url:tabUrl})},runtime:{sendMessage(msg){sent.push(msg)}}}});
  ctx.globalThis=ctx; ctx.window=ctx;
  vm.runInContext(code('youtube.js'),ctx);
  ctx.currentVideo=ctx.__wzYouTube.fallback(ctx.__wzYouTube.target(tabUrl));
  vm.runInContext(clip('async function matchesVisiblePage','function renderVideoBox'),ctx);
  await ctx.openDesktopParse();
  report.yt={tabUrl,sent:sent[0]};
}
async function bili(){
  const input='https://www.bilibili.com/video/BV1sfULzZEsq?p=2';
  const elements={'#manual-url':{value:input,addEventListener(){}},'#btn-manual':{}};
  const p=[];
  const ctx=vm.createContext({URL,$:q=>elements[q], showMsg(){},renderVideoBox(){},desktopOnline:false,checkDesktop:async()=>false,
    fetch:async (url)=>({json:async()=>{
      if(url.includes('web-interface/view'))return {code:0,data:{title:'Fixture',cid:101,pages:[{cid:101},{cid:202}]}};
      p.push(new URL(url).searchParams.get("cid"));
      return {code:0,data:{durl:[{url:"https://example.invalid/sample"}]}};
    }})});
  vm.runInContext(clip('function isDirectOrMagnetUrl','function m3ProgressHTML'),ctx);
  await elements['#btn-manual'].onclick();
  report.bili={input,expected_cid:202,requested_cid:p[0],returned_url:ctx.currentVideo.url};
}
async function retry(){
  const events={addListener(){}};
  const store={history:[]};
  let change, submits=0;
  function launch(){
    const ctx=vm.createContext({importScripts(){},AbortController,setTimeout:()=>{},fetch:async url=>{
      if(url.endsWith('/ping')) return {ok:true};
      submits++;
      return {json:async()=>({ok:true,task_id:'test'})};
    },chrome:{runtime:{onInstalled:events,onStartup:events,onMessage:events},
      downloads:{onChanged:{addListener(fn){change=fn}},download:async()=>50,
          search:async()=>[{state:"interrupted",error:"SERVER_FORBIDDEN"}]},
      storage:{local:{get:async()=>structuredClone(store),set:async st=>Object.assign(store,st)}}}});
    vm.runInContext(code("background.js"),ctx);
    return ctx;
  }
  const start=async ctx=>ctx.startBrowserDownload({site:"YouTube",url:"https://www.youtube.com/watch?v=01234567890",title:"Test"},{value:"v:360",label:"360P",url:"https://example.invalid/av"});
  let ctx=launch();
  await start(ctx);change({id:50});await vm.runInContext("storageLock",ctx);
  report.sameWorker={status:store.history[0].status,submits};
  submits=0;store.history=[];
  ctx=launch();await start(ctx);
  ctx=launch();change({id:50});await vm.runInContext("storageLock",ctx);
  report.restartedWorker={status:store.history[0].status,submits};
}

test("YouTube playlist context is retained on desktop parse", async () => {
  await yt();
  assert.equal(report.yt.sent.url, report.yt.tabUrl);
});
test("manual Bilibili link offline selects the requested page", async () => {
  await bili();
  assert.equal(report.bili.requested_cid, "202");
  assert.equal(report.bili.returned_url, report.bili.input);
});
test("forbidden response can be handed off once across worker restarts", async () => {
  await retry();
  for (const event of [report.sameWorker, report.restartedWorker])
    assert.deepEqual(event, {status: "desktop_queued", submits: 1});
});
