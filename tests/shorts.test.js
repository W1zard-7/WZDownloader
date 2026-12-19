// node --test tests/shorts.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const A = "p59IPsbyJ_k";
const B = "21VNDhYRoIs";
const url = id => "https://www.youtube.com/shorts/" + id;
const response = id => ({
  videoDetails: { videoId: id, title: "Title " + id, lengthSeconds: "23" },
  streamingData: {
    formats: [{width:360,height:640,url:"https://example.invalid/av"}],
    adaptiveFormats: [
      {width:1080,height:1920,url:"https://example.invalid/video-only"},
      {width:1080,height:1920}, {width:360,height:640}, {mimeType:"audio/mp4"}
    ]
  }
});
function script(name, context) {
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../extension/",name),"utf8"), context);
}

function harness() {
  const players = {};
  const listeners = {};
  const messages = [];
  const timers = new Map();
  const context = vm.createContext({
    URL, URLSearchParams, location:new URL(url(A)), ytInitialPlayerResponse:response(A),
    document:{
      readyState:"loading", addEventListener(name, cb){listeners[name]=cb;},
      getElementById:id=>players[id], querySelectorAll:()=>Object.values(players)
    },
    addEventListener(name, cb){listeners[name]=cb;},
    postMessage(msg){messages.push(msg);}, setInterval(){},
    setTimeout(fn, ms){timers.set(fn, ms);return fn;}, clearTimeout(fn){timers.delete(fn);},
    XMLHttpRequest:class {}, history:{}, fetch(){}
  });
  context.window = context;
  script("youtube.js",context);
  script("page_hook.js",context);
  return {context, players, messages, timers, listeners, scan:context.__vd_force_scan, yt:context.__wzYouTube};
}

test("direct open, swipe, and return with a stale initial player",async()=>{
  const {context, players, scan, messages} = harness();
  players.movie_player = {getPlayerResponse:()=>null};
  assert.equal((await scan()).videoId,A);
  context.location = new URL(url(B)+"?si=share&v="+A);
  players["shorts-player"] = {getPlayerResponse:()=>response(B)};
  const current = await scan();
  assert.equal(current.videoId,B);
  assert.equal(current.url,"https://www.youtube.com/watch?v="+B);
  assert.equal(messages.at(-1).payload.title,"Title "+B);
  assert.deepEqual(Array.from(current.options,o=>o.value),["v:1080","v:360"]);
  assert.equal(current.options[0].desktopOnly,true);
  assert.equal(current.options[0].url,"");
  assert.match(current.options[0].sub,/1080×1920/);
  assert.equal(current.options[1].url,"https://example.invalid/av");
  context.location = new URL(url(A));
  assert.equal((await scan()).videoId,A);
});

test("player not ready: show this ID, never offer the previous video",async()=>{
  const {context,players,scan} = harness();
  context.location = new URL(url(B));
  players["shorts-player"] = {getPlayerResponse(){throw Error("detached");}};
  const wait = await scan();
  assert.equal(wait.needsYouTubeParse,true);
  assert.equal(wait.videoId,B);
  assert.equal(wait.options.length,0);
  assert.ok(!wait.title.includes(A));
  players.other = {getPlayerResponse:()=>({videoDetails:response(B).videoDetails})};
  players.reel = {getPlayerResponse:()=>response(B)};
  const now = await scan();
  assert.equal(now.needsYouTubeParse,false);
  assert.equal(now.options.length,2);
});

test("URL validation, mobile and normal YouTube watch pages",async()=>{
  const {context,yt,players,scan} = harness();
  assert.equal(yt.target(url(B).replace("www.","m.")+"/?t=2").videoId,B);
  for (const input of [url(A)+"x",url(A)+"/other",url("123"),url(A).replace("youtube.com","notyoutube.com"),
                       "https://www.youtube.com/watch","https://www.youtube.com/shorts/"]) {
    assert.equal(yt.target(input),null);
  }
  context.location = new URL("https://www.youtube.com/watch?v="+B);
  players.movie_player = {getPlayerResponse:()=>({
    videoDetails:response(B).videoDetails,
    streamingData:{formats:[{width:1920,height:1080,signatureCipher:"opaque"}]}
  })};
  const data = await scan();
  assert.equal(data.videoId,B);
  assert.equal(data.options[0].value,"v:1080");
  assert.equal(data.options[0].desktopOnly,true);
});

test("a denied or non-media Shorts URL is never advertised as a direct download",async()=>{
  const {context,yt} = harness();
  context.AbortSignal = AbortSignal;
  const direct="https://rr.example.googlevideo.com/videoplayback?id=example";
  let calls=0;
  context.fetch = async (u, options)=>{
    calls++;
    assert.equal(u.href,direct);
    assert.equal(options.headers.Range,"bytes=0-0");
    return new Response("x",{status:206,headers:{"content-type":"video/mp4"}});
  };
  assert.equal(await yt.canDownload("https://notgooglevideo.com/videoplayback"),false);
  assert.equal(await yt.canDownload(direct),true);
  assert.equal(calls,1);
  context.fetch = async ()=>new Response("denied",{status:403});
  assert.equal(await yt.canDownload(direct),false);
  context.fetch = async ()=>new Response("<html/>",{headers:{"content-type":"text/html"}});
  assert.equal(await yt.canDownload(direct),false);
});

test("browser 403 handoff reuses the record and releases the storage lock",{timeout:1500},async()=>{
  const events = {addListener(){}};
  let changed, submitted;
  const store={history:[]};
  const context=vm.createContext({
    importScripts(){}, AbortController, setTimeout:()=>{},
    fetch:async (url,opts)=>{
      if(url.endsWith("/ping"))return {ok:true};
      submitted=JSON.parse(opts.body);
      return {json:async()=>({ok:true,task_id:"task"})};
    },
    chrome:{
      runtime:{onInstalled:events,onStartup:events,onMessage:events},
      downloads:{onChanged:{addListener(fn){changed=fn;}},download:async()=>20,
        search:async()=>[{state:"interrupted",error:"SERVER_FORBIDDEN"}]},
      storage:{local:{get:async()=>structuredClone(store),set:async st=>Object.assign(store,st)}}
    }
  });
  script("background.js",context);
  const video={site:"YouTube",url:url(B),title:"Test"};
  await context.startBrowserDownload(video,{value:"v:360",label:"360P",url:"https://example.invalid/av"});
  changed({id:20});
  await vm.runInContext("storageLock",context);
  assert.equal(submitted.url,video.url);
  assert.equal(submitted.direct_url,"");
  assert.equal(store.history.length,1);
  assert.equal(store.history[0].status,"desktop_queued");
  assert.equal(store.history[0].downloadId,null);
});

test("a late message carrying a previous reel is ignored by the isolated script",()=>{
  const events = {}, sent=[];
  const context=vm.createContext({
    location:new URL(url(B)), URL, document:{getElementById:()=>null},
    chrome:{runtime:{sendMessage:m=>sent.push(m),onMessage:{addListener(){}}}},
    addEventListener:(name,cb)=>{events[name]=cb;}
  });
  context.window=context;
  script("youtube.js",context);
  script("content.js",context);
  for (const id of [A,B]) {
    context.payload=context.__wzYouTube.fallback(context.__wzYouTube.target(url(id)));
    context.receive=events.message;
    vm.runInContext('receive({source:window,data:{__vd_ext:true,type:"VD_VIDEO_DETECTED",payload}})',context);
  }
  assert.deepEqual(sent.map(m=>m.payload.videoId),[B]);
});

test("the userscript follows SPA navigation even after loading from the homepage",()=>{
  const events = {};
  let player = null;
  const context = vm.createContext({
    URLSearchParams, location:new URL("https://www.youtube.com/"), ytInitialPlayerResponse:response(A),
    document:{addEventListener(){},querySelectorAll:()=>[{getPlayerResponse:()=>player}]},
    addEventListener:(name,cb)=>{events[name]=cb;}, setInterval(){},
  });
  context.window=context;
  const source=fs.readFileSync(path.join(__dirname,"../extension/wzdownloader.user.js"),"utf8");
  assert.match(source,/\/\/ @match\s+\*:\/\/\*\.youtube\.com\/\*\s/);
  vm.runInContext(source.replace("    currentVideo = info;","    currentVideo = window.observed = info;"),context);
  context.location=new URL(url(B));
  events["yt-navigate-finish"]();
  assert.equal(context.observed.id,B);
  assert.equal(context.observed.streams[0].desktopOnly,true);
  player=response(B);
  events["yt-navigate-finish"]();
  assert.equal(context.observed.streams[0].height,1080);
  assert.equal(context.observed.streams[1].url,"https://example.invalid/av");
});

test("visible fallback is infrequent and stops on a hidden page", async () => {
  const {context,timers,listeners} = harness();
  assert.equal([...timers.values()].filter(ms => ms===12000).length, 1);
  context.document.hidden = true;
  listeners.visibilitychange();
  assert.equal([...timers.values()].filter(ms => ms===12000).length, 0);
  context.document.hidden = false;
  listeners.visibilitychange();
  assert.equal([...timers.values()].filter(ms => ms===12000).length, 1);
});
