// 網站版：分析程式直接在瀏覽器執行，不需要伺服器，也不使用任何金鑰
const BASE=window.WR_BASE||new URL('./',location.href).href;
const PYO='https://cdn.jsdelivr.net/pyodide/v314.0.8/full/',BUILD='__BUILD__';
const file=async p=>{const r=await fetch(`${BASE}${p}?v=${BUILD}`);if(!r.ok)throw Error('網站資料讀取失敗，請重新整理再試一次。');return r.text()};
const mainText=file('market.json'),mainData=mainText.then(JSON.parse);
let pyReady=false;
const engine=(async()=>{
 const {loadPyodide}=await import(PYO+'pyodide.mjs');
 const [py,...src]=await Promise.all([loadPyodide({indexURL:PYO,packages:['numpy']}),mainText,...['data.py','engine.py','webmain.py','calibration.json','calendar.json'].map(f=>file('py/'+f))]);
 const names=['data.py','engine.py','webmain.py','calibration.json','calendar.json'];py.FS.mkdirTree('/home/pyodide/w');
 names.forEach((f,i)=>py.FS.writeFile('/home/pyodide/w/'+f,src[i+1]));
 py.runPython('import sys;sys.path.insert(0,"/home/pyodide/w")');const w=py.pyimport('webmain');w.boot(src[0]);pyReady=true;return w})();
engine.catch(()=>{});mainData.catch(()=>{});
const got=new Map();
// FinMind 每小時限制查詢次數，所以同一天查過的財報存在瀏覽器裡，不重複下載
const day='wr-'+new Date().toLocaleDateString('sv');
const box=(async()=>{try{for(const k of await caches.keys())if(k.startsWith('wr-')&&k!=day)await caches.delete(k);return await caches.open(day)}catch{return null}})();
async function finmind(u){const c=await box;const hit=c&&await c.match(u).catch(()=>null);if(hit)return hit.text();
 let r;try{r=await fetch(u)}catch{}
 // 額度用完時，對方的回應沒有跨網域標頭，瀏覽器只會回報連線失敗，看不到真正的代碼
 if(!r&&!navigator.onLine)throw Error('手機或電腦目前沒有連上網路。');
 if(!r||r.status==402||r.status==429)throw Error('財報資料暫時查不到，多半是這個網路這一小時的免費查詢次數用完了。請約一小時後再試，或換一個網路。');
 if(!r.ok)throw Error('財報資料暫時抓不到，請稍後再試。');
 const t=await r.text();if(c&&JSON.parse(t).data?.length)c.put(u,new Response(t)).catch(()=>{});return t}
async function load(w,code){
 if(got.has(code))return;let part=false;const t=new Date(),y=t.getFullYear(),ago=new Date(t-45*864e5).toISOString().slice(0,10);
 const sets=[['FinancialStatements',`${y-4}-01-01`,1],['BalanceSheet',`${y-4}-01-01`,1],['CashFlowsStatement',`${y-4}-01-01`,1],['MonthRevenue',`${y-4}-01-01`,1],['PER',`${y-3}-01-01`,0],['InstitutionalInvestorsBuySell',ago,0]];
 await Promise.all([file(`prices/${code}.json`).then(x=>w.put_prices(code,x),()=>{throw Error('這檔股票沒有足夠的股價資料，無法分析。')}),...sets.map(async([d,s,must])=>{
  try{w.put_fm('TaiwanStock'+d,code,await finmind(`https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStock${d}&data_id=${code}&start_date=${s}`))}catch(e){if(must){e.fm=1;throw e}part=true}})]);
 if(!part)got.set(code,1)}
const parse=t=>{const j=JSON.parse(t);if(j.error)throw Error(j.error);return j};
// 分析程式還在下載時，先顯示每天算好的燈號與骨架屏，使用者不必空等空白頁
function peek(m,s,note,withSkel=true){const k=s.replaceAll('臺','台').toUpperCase(),x=m.market[k]||Object.values(m.market).find(v=>v.name.replaceAll('臺','台').toUpperCase()==k),q=x&&m.quick[x.code];
 return q?`<section class="card verdict ${q.verdict.light} fade-in"><div><div class="hero-top"><div class="name"><b class="stock-title">${esc(x.name)}</b><span class="code-pill">${esc(x.code)}</span></div><div class="price-block"><div class="kpi-price">${n(x.price,2)}<span class="kpi-unit">元</span></div></div></div><div style="margin-top:14px"><h2 class="v-title"><span class="lamp-badge ${q.verdict.light}"><i class="lamp-dot"></i>${n(q.score)} 分</span>${esc(q.verdict.title)}</h2><p class="lead">分數相近的股票，過去 100 次約 <b>${Math.round(q.win*100)}</b> 次賺錢。</p><p class="sub" style="margin-top:8px">${esc(note)}</p></div>${withSkel?LOADER:''}</div></section>${withSkel&&typeof skeleton=='function'?skeleton('analyze','正在啟動瀏覽器分析引擎並抓取近 4 年財報','初步結果如上，完整財報與圖表載入後會自動切換…'):''}`:''}
async function api(u){
 const q=new URL(u,'http://x'),s=q.searchParams.get('q')||'';
 if(q.pathname=='/api/analyze'&&!pyReady){const h=peek(await mainData,s.trim(),'這是初步結果，正在載入完整財報分析，燈號可能因財報警訊調降。',true);if(h)out.innerHTML=h}
 let w;try{w=await engine}catch{await mainData;throw Error('分析程式下載失敗，請檢查網路後重新整理。')}
 if(q.pathname=='/api/method')return parse(w.method());if(q.pathname=='/api/calendar')return parse(w.calendar());
 const codes=[];for(const t of s.split(',').filter(x=>x.trim()).slice(0,3)){const r=parse(w.resolve(t));if(r.choices)return r;if(!codes.includes(r.code))codes.push(r.code)}
 if(q.pathname=='/api/compare'&&codes.length<2)throw Error('請至少輸入兩檔不同的股票。');
 try{await Promise.all(codes.map(c=>load(w,c)))}catch(e){
  // 財報查不到時，仍給每天算好的初步結果
  if(e.fm){const m=await mainData,h=codes.map(c=>peek(m,c,'這是初步結果，還沒有檢查財報警訊，實際燈號可能更差。',false)).join('');if(h)e.html=`<section class="card err-card"><h2>只能先看初步結果</h2><p>${esc(e.message)}</p></section>${h}`}throw e}await new Promise(r=>setTimeout(r,30));
 return parse(q.pathname=='/api/compare'?w.compare(codes.join(',')):w.analyze(codes[0]))}
mainData.then(m=>{window.__WR_MARKET=m.market;if(typeof setAcFromMarket=='function')setAcFromMarket(m.market);const e=$('#fresh');if(!e)return;const old=(Date.now()-new Date(m.price_date))/864e5>12;e.textContent=`資料更新至 ${m.price_date.replaceAll('-','/')} 收盤${old?'（已久未更新）':''}`});
