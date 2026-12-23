/* ===== 連接明牌招財貓：張震怎麼說＋同裝置共用「觀察」清單（原始檔 github.com/brickainotbi/mingpai/dashboard/connect.js） ===== */
(()=>{
const U='https://brickainotbi.github.io/mingpai/';
let V=null,at=0,last='';
async function get(){
  if(V&&Date.now()-at<6e5)return V;
  try{
    const r=await fetch(U+'data/videos.json',{cache:'no-cache'});
    if(r.ok){
      V=await r.json();at=Date.now();
      try{localStorage.setItem('catSay',JSON.stringify(V.map(v=>({date:v.date,stocks:v.stocks.map(s=>({code:s.code,stance:s.stance,reason:s.reason,levels:s.levels||[]}))}))))}catch(e){}
    }
  }catch(e){}
  if(!V)try{V=JSON.parse(localStorage.getItem('catSay')||'null')}catch(e){}
  return V||[];
}
async function draw(id){
  const g=document.getElementById('gran');if(!g)return;
  let b=document.getElementById('catSay');
  if(!b){b=document.createElement('div');b.id='catSay';b.className='gr';g.after(b)}
  const L=(await get()).flatMap(v=>v.stocks.filter(s=>s.code===id).map(s=>({d:v.date,...s}))).sort((a,b)=>b.d.localeCompare(a.d));
  if(!S.cur||S.cur.id!==id)return;
  const c=s=>s==='看好'?'#ff4d4d':s==='保守'?'#2fd06b':'var(--dim)';
  b.innerHTML='<h3 style="margin:14px 0 6px;font-size:16px;border-left:4px solid #ffb52e;padding-left:8px">招財貓：張震怎麼說 <small style="font-weight:400;color:var(--dim);font-size:12px">'+(L.length?'出現 '+L.length+' 場':'還沒提到這檔')+'</small></h3>'
    +L.slice(0,3).map(s=>'<div style="padding:6px 0;border-top:1px solid var(--line)"><b>'+esc(s.d.slice(5).replace('-','/'))+'</b> <b style="color:'+c(s.stance)+'">'+esc(s.stance)+'</b> '+esc(s.reason||'')+(s.levels&&s.levels.length?'<div style="color:var(--dim);font-size:13px">'+s.levels.map(esc).join('｜')+'</div>':'')+'</div>').join('')
    +(L.length?'<a href="/mingpai/#stock-'+encodeURIComponent(id)+'" target="_blank" rel="noopener" style="display:inline-block;padding:10px 0;color:#ffb52e">看完整說法</a>':'');
}
setInterval(()=>{const id=S.cur&&S.cur.id;if(id&&(id!==last||!document.getElementById('catSay'))){last=id;draw(id)}},800);
})();
/* 招財貓（同網址的 /mingpai/）改了觀察清單，這裡馬上跟著變；只讀寫這台裝置，不經雲端、不影響其他裝置 */
(()=>{
const pull=()=>{const a=store.get('wl2',[]);if(!Array.isArray(a)||JSON.stringify(a)===JSON.stringify(S.wl2))return;S.wl2=a;renderWl();try{renderPeers();pushSyncSoon()}catch(e){}};
addEventListener('storage',e=>{if(e.key==='wl2')pull()});
addEventListener('focus',pull);addEventListener('pageshow',pull);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)pull()});
/* 按 👁 前先讀最新清單，避免用舊清單蓋掉剛加的股票 */
document.addEventListener('click',pull,true);
})();
