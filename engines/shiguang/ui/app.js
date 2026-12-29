'use strict';
const $=id=>document.getElementById(id);
const field=$('input');
let token=location.hash.slice(1);
try{
  if(token)sessionStorage.setItem('token',token);
  else token=sessionStorage.getItem('token');
  history.replaceState(null,'','/');
}catch{}
const labels={skipped:'已跳过',partial:"部分完成",paused:'已暂停',queued:'等待中',parsing:'解析中',downloading:'下载中',cancelled:'已取消',done:'已完成',failed:'失败'};
let filter='all',jobs=[],timer,toastTimer,polling=false,sending=false,closing=false,prev='',ready=false;
const busy=j=>['queued','parsing','downloading'].includes(j.State);
function jobMatches(j,term){
 if(!term)return true;
 const haystack=[j.Title,j.Author,j.Link,j.ID,j.Key,j.File,j.Note,j.Warning,labels[j.State]].join(' ').toLowerCase();
 return term.toLowerCase().split(/\s+/).every(t=>haystack.includes(t))
}
const matches=j=>(filter==='all'||(filter==='active'?busy(j):j.State===filter))&&jobMatches(j,$('queueSearch').value.trim());
$('queueSearch').oninput=()=>render(true);
function toast(msg,stay=false){
  clearTimeout(toastTimer);
  $('toast').textContent=msg;$('toast').hidden=false;
  if(!stay)toastTimer=setTimeout(()=>$('toast').hidden=true,3100);
}
function icon(name){
  const v=document.createElementNS('http://www.w3.org/2000/svg','svg');
  const u=document.createElementNS(v.namespaceURI,'use');
  u.setAttribute('href','#i-'+name);v.append(u);v.setAttribute('aria-hidden','true');return v;
}
function el(tag,cls,text){
  const n=document.createElement(tag);n.className=cls||'';
  if(text)n.textContent=text;return n;
}
function size(n){
  if(n<1024)return n+' B';
  if(n<(1<<20))return (n/1024).toFixed(0)+' KB';
  if(n<(1<<30))return (n/(1<<20)).toFixed(1)+' MB';
  return (n/(1<<30)).toFixed(2)+' GB';
}
function jobNode(j){
  const row=el('div','job '+j.State);
  const image=el('div','jicon'); image.append(icon(j.State==='done'?'check':j.State==='failed'?'x':'play'));
  const info=el('div','info');
  const title=el('b','',j.Title||j.Link);title.className='inspectJob';title.tabIndex=0;title.setAttribute('role','button');title.dataset.op='details';title.dataset.key=j.Key;title.onkeydown=e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();title.click()}};title.title='查看任务详情 · '+(j.File||j.Title||j.Link);info.append(title);
  const meta=el('div','subrow');
  if(j.Attempt)meta.append(el('span','','第 '+j.Attempt+' 次重试'));
  if(j.Estimate>0&&busy(j))meta.append(el('span','','预计 '+size(j.Estimate)));
  if(j.Author)meta.append(el('span','','@'+j.Author));
  if(j.Quality&&j.State!=='failed')meta.append(el('span','',j.Quality));
  if(['done','partial'].includes(j.State)){
    meta.append(el('span','',size(j.Received)));if(j.Warning)meta.append(el('span','note',j.Warning));
  }else if(j.State==='downloading'&&j.Received>0){
    meta.append(el('span','',j.Note));const pct=j.Size>0?Math.floor(j.Received*100/j.Size)+'% · ':'';
    meta.append(el('span','',pct+size(j.Received)+(j.Size>0?' / '+size(j.Size):'')));
    if(j.Speed)meta.append(el('span','',size(j.Speed)+'/s'));
  }else if(!['queued','cancelled'].includes(j.State)||window.innerWidth<760){meta.append(el('span','note',j.Note))}
  if(meta.childNodes.length)info.append(meta);
  if(j.State==='parsing'||j.State==='downloading'){
    const bar=el('div',j.Size>0?'track':'track wait'),fill=el('i');
    if(j.Size>0)fill.style.width=Math.min(100,j.Received*100/j.Size)+'%';
    bar.append(fill);info.append(bar);
  }
  const state=el('span','status',j.Warning&&j.State==='done'?'部分完成':labels[j.State]);
  const [op,txt,sym]=j.State==='skipped'?['details','详情','copy']:busy(j)||j.State==='paused'?['cancel','取消','x']:j.State==='partial'?['retry','补齐缺项','retry']:j.State==='done'?['open','打开目录','folder']:['retry','重试','retry'];
  const action=el('button');action.type='button';action.dataset.op=op;action.dataset.key=j.Key;
  action.title=op==='open'?j.Dir:txt;action.setAttribute('aria-label',txt);action.append(icon(sym),document.createTextNode(txt));
  row.append(image,info,state);
  if(busy(j)||j.State==='paused'){const b=el('button','',busy(j)?'暂停':'继续');b.dataset.op=busy(j)?'pause':'resume';b.dataset.key=j.Key;row.append(b)}
  if(j.State==='partial'){const open=el('button','','打开目录');open.dataset.op='open';open.dataset.key=j.Key;row.append(open)}
  row.append(action);return row;
}
function render(force=false){
  const key=JSON.stringify([jobs,filter]);if(key===prev&&!force)return;
  prev=key;
  if($('parts').open&&review)updateCapacity();
  if($('discover').open)cardCount();
  const list=$('list'),shown=jobs.filter(matches);
  const searching=!!$('queueSearch').value.trim();
  $('queueSearch').hidden=!jobs.length&&!searching;
  $('total').textContent=searching?shown.length+' / '+jobs.length:jobs.length;
  const issues=jobs.filter(j=>j.State==='partial'||j.State==='failed');
  $('exportIssues').hidden=$('issuesBtn').hidden=!issues.length;
  $('issuesBtn').textContent='处理异常 · '+issues.length;
  $('retryAll').hidden=!issues.length||searching||filter!=='all';
  if($('issuesPane').open)refreshIssues(issues);
  $('cacheBtn').hidden=!shown.some(j=>j.State==='paused'||j.State==='failed');
  $('clearDone').disabled=!jobs.some(j=>j.State==='done'||j.State==='skipped');
  $('clear').disabled=!jobs.some(j=>!busy(j)&&j.State!=='paused');
  for(const n of document.querySelectorAll('[data-tab]'))n.setAttribute('aria-pressed',n.dataset.tab===filter);
  $('empty').hidden=shown.length>0;
  $('emptyTitle').textContent=({partial:'没有部分完成的任务',all:'还没有下载任务',paused:'没有已暂停任务',active:'没有进行中的任务',done:'还没有完成的下载',failed:'没有失败的任务'})[filter];
  if(searching)$('emptyTitle').textContent='没有匹配的任务';
  $('emptyText').hidden=filter!=='all'||searching;
  const nodes=new Map([...list.children].map(n=>[n.dataset.id,n]));
  const present=new Set(shown.map(j=>String(j.Key)));
  for(const [k,n] of nodes)if(!present.has(k))n.remove();
  shown.forEach((j,i)=>{
    const id=String(j.Key),old=nodes.get(id),key=JSON.stringify(j);
    if(old&&old._key===key)return;
    const n=jobNode(j);n._key=key;n.dataset.id=id;
    if(old){
      const focus=old.contains(document.activeElement);
      old.replaceWith(n);if(focus)n.querySelector('button').focus({preventScroll:true});
    }else list.insertBefore(n,list.children[i]||null);
  });
}
let issued=0,displayed=0;
function options(body){
  return {method:'POST',headers:{'Content-Type':'application/json','X-Session':token},body:JSON.stringify(body)};
}
async function api(op,extra={}){
  const seq=++issued;
  try{
    const res=await fetch('/api',options({Op:op,Compat:$('quality').value==='compat',...extra}));
    if(!res.ok)throw new Error();
    const data=await res.json();
    if(!ready){ready=true;$('toast').hidden=true}
    if(seq>=displayed){
      displayed=seq;jobs=data.Jobs||[];$('queueInfo').textContent=data.Warning||[jobs.filter(busy).length+' 项进行中',jobs.filter(j=>j.State==='done').length+' 项已保存',...jobs.some(j=>j.State==='skipped')?[jobs.filter(j=>j.State==='skipped').length+' 项跳过']:[],jobs.filter(j=>j.State==='partial').length+' 项待补齐',jobs.filter(j=>j.State==='failed').length+' 项失败',size(jobs.reduce((s,j)=>s+(j.Speed||0),0))+'/s'].join(' · ');
      $('path').textContent=data.Dir;$('open').title='打开 '+data.Dir;render();
    }
    if(data.Error){if($('issuesPane').open)$('issueMessage').textContent=data.Error;else if($('parts').open)$('partError').textContent=data.Error;else toast(data.Error);return null}
    return data;
  }catch{
    if(!closing){ready=false;toast('与本地程序失去连接，请重新打开拾光。',true);if($('parts').open)$('partError').textContent='未收到本地程序确认，勾选已保留。请检查队列后重试。'}
    return null;
  }
}
async function poll(){
  if(closing||polling)return;
  polling=true;await api('status');polling=false;
  clearTimeout(timer);timer=setTimeout(poll,!ready?5000:jobs.some(busy)?550:2200);
}
function inputChanged(){
  const t=field.value;
  const links=t.match(/(?:[a-z]+\.)?(?:ies)?douyin\.com\/[^\s，。]+|b23\.tv\/[\w-]+|BV[a-z0-9]{10}\b(?:\/?\?[^\s，。]*)?|av\d+\b/gi)||[];
  $('counter').textContent=links.length?'检测到 '+new Set(links).size+' 个链接':'Ctrl + Enter 快速下载';
  $('reset').hidden=!t;
}
async function add(){
  if(sending)return;
  const text=field.value;
  if(!text.trim()){field.focus();toast('请先粘贴 B 站或抖音分享链接');return}
  sending=true;$('add').disabled=true;
  const data=await api('add',{Text:text});
  sending=false;$('add').disabled=false;
  if(!data||!data.Added)return;
  if(field.value===text)field.value='';
  filter='all';$('queueSearch').value='';inputChanged();render(true);
  toast('已添加 '+data.Added+' 条任务');
  clearTimeout(timer);poll();
}
$('add').onclick=add;
field.oninput=inputChanged;field.onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();add()}};
$('reset').onclick=()=>{field.value='';inputChanged();field.focus()};
$('paste').onclick=async()=>{
  try{
    const text=await navigator.clipboard.readText();
    if(!text.trim()){toast('剪贴板里没有文字');return}
    field.value=(field.value.trim()?field.value.trimEnd()+'\n':'')+text;
    inputChanged();field.focus();field.scrollTop=field.scrollHeight;
  }catch{field.focus();toast('请在输入框里按 Ctrl + V 粘贴')}
};
$('choose').onclick=async()=>{$('choose').disabled=true;await api('pick');$('choose').disabled=false;await api('status')};
$('open').onclick=()=>api('open');
$('clear').onclick=()=>{if(!jobs.some(j=>['failed','partial'].includes(j.State))||confirm('将清理已结束任务和失败缓存。部分完成项将无法一键补齐，已保存的文件不受影响。继续吗？'))api('clear')};
for(const n of document.querySelectorAll('[data-tab]'))n.onclick=()=>{filter=n.dataset.tab;render()};
$('list').onclick=async e=>{
  const n=e.target.closest('[data-op]');if(!n)return;
  const op=n.dataset.op;
  if(op==='details'){showJob(Number(n.dataset.key));return}if(op==='retry'||op==='resume'){filter='all'}
  await api(op,{Key:Number(n.dataset.key)});render();
};
$('help').onclick=()=>$('manual').showModal();
$('dismiss').onclick=()=>$('manual').close();
$('manual').onclick=e=>{if(e.target===e.currentTarget){const b=e.target.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)e.target.close()}};
function setDark(dark){
  document.documentElement.classList.toggle('dark',dark);
  $('themeIcon').setAttribute('href',dark?'#i-sun':'#i-moon');
}
const hostTheme=document.documentElement.dataset.hostTheme;
setDark(hostTheme?hostTheme==='dark':matchMedia('(prefers-color-scheme: dark)').matches);
$('theme').onclick=()=>setDark(!document.documentElement.classList.contains('dark'));
// pagehide keepalive may be dropped by the last Edge app window. Get an
// acknowledgement first, and never close while the queue is active.
$('quitApp').onclick=async()=>{
  if(closing)return;
  if(sending||jobs.some(busy)){toast('请先暂停或完成正在进行的任务，再退出拾光。');return}
  closing=true;clearTimeout(timer);
  try{
    while(polling)await new Promise(resolve=>setTimeout(resolve,40));
    const state=await api('status');
    if(!state)throw new Error('连接中断，请检查本机服务。');
    if(jobs.some(busy))throw new Error('任务正在进行，请先暂停或完成任务。');
    if(!await api('close'))throw new Error('未确认退出，请稍后重试。');
    toast('拾光已退出，可关闭此窗口。',true);
    window.close();
  }catch(e){closing=false;toast(e.message,true);poll()}
};
window.addEventListener('beforeunload',e=>{if(jobs.some(busy)&&ready){e.preventDefault();e.returnValue=''}});
window.addEventListener('pagehide',()=>{
  if(closing)return;
  closing=true;clearTimeout(timer);
  fetch('/api',{...options({Op:'close'}),keepalive:true}).catch(()=>{});
});
window.addEventListener('pageshow',()=>{if(closing){closing=false;poll()}});
inputChanged();poll();

// Batch review runs independently of the download queue.
$('import').onclick=()=>$('txt').click();
$('txt').onchange=async e=>{
 const file=e.target.files[0];if(!file)return;e.target.value='';
 try{
  if(file.size>200000)throw Error('文件过大，请拆分为较小的 TXT');
  const s=[field.value,await file.text()].filter(Boolean).join('\n');
  if(s.length>field.maxLength)throw Error('导入后超过 5 万字符，请分批处理');
  field.value=s;inputChanged();
 }catch(err){toast(err.message)}
};
$('retryAll').onclick=async()=>{
 const btn=$('retryAll');btn.disabled=true;
 try{const d=await api('retryFailed');if(d){filter='all';render(true);toast(retrySummary(d))}}finally{btn.disabled=false}
};
async function request(op,text,signal){
 const r=await fetch('/api',{...options({Op:op,Text:text}),signal});
 if(!r.ok)throw Error('本地请求失败，请检查程序是否仍在运行');
 const data=await r.json();if(data.Error)throw Error(data.Error);return data;
}
let review;
const limit=200;
function visibleRows(){
 const term=$('find').value.trim().toLowerCase();
 return [...review.rows.values()].filter(row=>row.search.includes(term)&&(!$('onlyPicked').checked||review.chosen.has(row.key)));
}
function totals(){
 const b=review,n=b.chosen.size;
 const hidden=n-visibleRows().filter(r=>b.chosen.has(r.key)).length;
 $('hiddenCount').textContent=hidden?'含筛选外 '+hidden+' 项':'';
 $('apply').title=hidden?'下载全部已选项，含筛选外 '+hidden+' 项':'下载所选';
 $('selected').textContent='已选 '+n+' / '+b.rows.size+' 项';
 updateCapacity();
 $('export').disabled=!n;
 $('partError').textContent='';
}
function drawRows(){
 const b=review,rows=visibleRows(),box=$('partList'),scroll=box.scrollTop;
 const frag=document.createDocumentFragment();
 for(const row of rows.slice(0,b.shown)){
  const label=el('label'),cb=el('input');cb.type='checkbox';cb.value=row.key;cb.checked=b.chosen.has(row.key);
  const info=el('div');info.append(el('b','',row.title),el('div','by',row.by));
  label.append(cb);thumb(label,row.video.Pic);label.append(info,el('small','',row.duration));frag.append(label);
 }
 if(!rows.length)frag.append(el('p','',b.ctrl?'正在读取视频信息…':'没有匹配的视频'));
 if(rows.length>b.shown){
  const more=el('button','','再显示 100 项');more.onclick=()=>{b.shown+=100;drawRows()};frag.append(more)
 }
 box.replaceChildren(frag);box.scrollTop=scroll;totals();
}
function updateReview(){
 const b=review,run=!!b.ctrl;refreshRanges(b);
 $('summary').textContent='已解析 '+b.success.size+' 条 · 失败 '+b.errors.size+' 条 · 待处理 '+b.pending.length+' 条';
 $('scan').max=Math.max(1,b.links.size);$('scan').value=b.links.size-b.pending.length;
 $('stop').hidden=!run&&!b.pending.length;$('stop').textContent=run?'停止采集':'继续采集';
 $('retryScan').hidden=run||!b.errors.size;
 $('expand').hidden=run||!b.more.size||b.links.size>=limit;
 $('expand').textContent='采集合集中的其他视频（'+Math.min(limit-b.links.size,b.more.size)+'）';
 const issues=$('problems');issues.hidden=!b.errors.size&&!b.ignored.length;
 issues.querySelector('summary').textContent='查看未识别行和失败原因';
 const list=issues.querySelector('div');list.replaceChildren();
 if(b.ignored.length)list.append(el('p','','未识别的行号：'+b.ignored.join('、')));
 for(const [key,message] of b.errors)list.append(el('p','',key+' · '+message));
 drawRows();
}
function acceptResult(b,data){
 const v=data.Video;
 b.known.add(v.Bvid);b.more.delete(v.Bvid);
 for(const section of v.Season?.Sections||[]){
  for(const ep of section.Episodes||[]){
   if(/^BV[a-zA-Z0-9]{10}$/.test(ep.Bvid)&&!b.known.has(ep.Bvid))b.more.add(ep.Bvid);
  }
 }
 v.Pages.forEach((p,i)=>{
  const key=v.Platform==='抖音'?v.Bvid:v.Bvid+'?p='+(i+1);
  const title=v.Title+(v.Pages.length>1?' · P'+(i+1)+' '+p.Part:'');
  const by=(v.Platform||'B站')+' · @'+v.Owner.Name+' · '+v.Bvid+(v.Stat?' · '+v.Stat.View+' 播放 · '+v.Stat.Like+' 赞':'');
  const duration=Math.floor(p.Duration/60)+':'+String(p.Duration%60).padStart(2,'0');
  if(!b.rows.has(key))b.rows.set(key,{title,key,by,duration,video:v,search:(title+' '+by).toLowerCase()});
  if(i+1===data.P&&!b.defaults.has(key)){b.defaults.add(key);if(!b.manual?.has(key))b.chosen.add(key)}
 });
}
async function scanBatch(){
 const b=review;if(b.ctrl||b.saving)return;
 const ctrl=new AbortController();b.ctrl=ctrl;updateReview();
 try{
  while(b.pending.length&&!ctrl.signal.aborted){
   const key=b.pending[0];
   try{
    const d=await request('inspect',key,ctrl.signal);
    if(ctrl.signal.aborted)break;
    acceptResult(b,d);b.success.add(key);
   }catch(e){
    if(ctrl.signal.aborted)break;
    b.errors.set(key,e.message);
   }
   b.pending.shift();draftChanged();updateReview();
   if(b.pending.length)await new Promise(resolve=>setTimeout(resolve,600));
  }
 }finally{b.ctrl=null;if(review===b)updateReview()}
}
$('inspect').onclick=()=>openReview(field.value);
async function openReview(text){
 if(!text.trim())return toast('请先粘贴视频链接或导入 TXT');
 if(review&&review.text===text){$('parts').showModal();updateReview();return}
 $('inspect').disabled=true;
 try{
  const plan=await request('plan',text);
  review={text,links:new Set(plan.Links),known:new Set(plan.Links.map(k=>k.split('?')[0])),more:new Set(),pending:plan.Links,ignored:plan.Ignored||[],success:new Set(),errors:new Map(),rows:new Map(),chosen:new Set(),defaults:new Set(),shown:100};
  resetReviewUI();$('parts').showModal();scanBatch();
 }catch(e){toast(e.message)}finally{$('inspect').disabled=false}
};
$('back').onclick=()=>$('parts').close();
$('parts').oncancel=e=>{if(review?.saving)e.preventDefault()};
$('parts').onclose=()=>{review?.ctrl?.abort();updateReturn()};
$('returnReview').onclick=()=>{if(review){$('parts').showModal();updateReview()}};
$('stop').onclick=()=>{if(review.ctrl)review.ctrl.abort();else scanBatch()};
$('retryScan').onclick=()=>{if(review.saving)return;draftChanged();review.pending.push(...review.errors.keys());review.errors.clear();scanBatch()};
$('expand').onclick=()=>{
 const b=review;if(b.saving)return;
 draftChanged();for(const id of [...b.more]){
  if(b.links.size>=limit)break;
  b.more.delete(id);b.known.add(id);b.links.add(id+'?p=1');b.pending.push(id+'?p=1');
 }scanBatch()
};
$('find').oninput=()=>{review.shown=100;drawRows();$('partList').scrollTop=0};
$('partList').onchange=e=>{
 const c=e.target;if(c.type!=='checkbox')return;
 markChoice(c.value,c.checked);if($('onlyPicked').checked)drawRows();else totals();
};
$('checkAll').onclick=()=>{for(const r of visibleRows())markChoice(r.key,true);drawRows()};
$('none').onclick=()=>{for(const r of visibleRows())markChoice(r.key,false);drawRows()};
function showDirty(){
 $('draftStatus').textContent='采集或选择已更改 · 退出前请重新保存草稿'
}
function draftChanged(){
 review.revision=(review.revision||0)+1;
 if(review.saved){review.saved=false;showDirty()}
}
function orderedKeys(){
 return [...review.rows.keys()].filter(k=>review.chosen.has(k))
}
function updateReturn(){
 const n=review?.chosen.size||0;
 $('returnReview').hidden=!review||!(n||review.pending.length||review.errors.size||review.rows.size);
 $('returnReview').textContent=n?'返回采集 · '+n+' 项':'返回采集'
}
function updateCapacity(){
 const b=review,n=b.chosen.size,left=Math.max(0,limit-jobs.length);
 const done=jobs.filter(j=>j.State==='done'||j.State==='skipped').length;
 $('room').textContent='队列空位 '+left+' / '+limit+(n>left?(left?' · 余下 '+(n-left)+' 项保留勾选':' · 暂无空位'):'');
 $('freeSpace').hidden=!done;
 $('freeSpace').textContent='移除已完成 ('+done+')';
 $('freeSpace').disabled=!!b.saving;
 $('excludeExisting').disabled=!n||!!b.ctrl||!!b.saving;
 $('undoExisting').hidden=!b.excluded?.length;
 $('apply').disabled=!n||!left||!!b.ctrl||!!b.saving;
 $('apply').textContent=!left?'队列已满':n>left?'提交前 '+left+' 项':'下载所选'
}
function report(text){
 $('batchReport').textContent=text
}
async function withSelection(fn){
 const b=review;
 if(b.saving)return;
 b.saving=true;
 $('parts').inert=true;
 $('partError').textContent='';
 try{await fn(b)}
 catch(e){$('partError').textContent=e.message}
 finally{
  b.saving=false;$('parts').inert=false;
  if(b===review){updateCapacity();updateReturn()}
 }
}
$('freeSpace').onclick=()=>withSelection(async()=>{
 const d=await api('clearDone');
 if(d)report('已移除完成和跳过的记录，文件和下载历史已保留')
});
$('excludeExisting').onclick=()=>withSelection(async b=>{
 const keys=orderedKeys(),matched=[],counts=new Map();
 report('正在核对队列和本地文件…');
 try{
  for(let i=0;i<keys.length;i+=10000){
   const res=await fetch('/api',options({Op:'checkExisting',Text:keys.slice(i,i+10000).join('\n'),Compat:$('quality').value==='compat'}));
   if(!res.ok)throw Error('无法核对本地文件，原选择已保留');
   const data=await res.json();if(data.Error)throw Error(data.Error);
   for(const [k,reason] of Object.entries(data.Existing)){
    if(!b.chosen.has(k))continue;
    matched.push(k);counts.set(reason,(counts.get(reason)||0)+1)
   }
  }
 }catch(e){report('');throw e}
 if(!matched.length){report('本次勾选中没有找到相同设置的已有项目');return}
 b.excluded=matched;
 for(const k of matched)markChoice(k,false);
 drawRows();
 report('已排除 '+matched.length+' 项 · '+[...counts].map(([r,n])=>r+' '+n).join(' · ')+(counts.has('待补齐')?' · 可回队列补齐缺项':''))
});
$('undoExisting').onclick=()=>{
 for(const k of review.excluded||[])markChoice(k,true);
 review.excluded=[];drawRows();report('已恢复上次排除的勾选')
};
$('apply').onclick=()=>withSelection(async b=>{
 const keys=orderedKeys().slice(0,Math.max(0,limit-jobs.length));
 if(!keys.length||b.ctrl)return;
 const d=await api('add',{Text:keys.join('\n'),Reviewed:true});
 if(!d)return;
 for(const k of keys)markChoice(k,false);
 b.excluded=[];
 filter='all';$('queueSearch').value='';render(true);
 const msg='已加入 '+d.Added+' 项 · 已有 '+(keys.length-d.Added)+' 项';
 if(b.chosen.size){
  $('onlyPicked').checked=true;$('find').value='';b.shown=100;
  drawRows();$('partList').scrollTop=0;
  report(msg+' · 剩余 '+b.chosen.size+' 项，可保存草稿后继续');
 }else{
  report('');$('parts').close();toast(msg)
 }
});

// The browser window owns the Bilibili session. The local UI receives only a display name.
const discovery=$('discover'),signin=$('signin');
let mode='webSearch',busyWeb=false;
const pools={};
function pool(){return pools[mode]??={term:'',items:new Map(),checked:new Set(),note:''}}
function accountStatus(d){
 $('account').textContent=d.User?'@'+d.User:'扫码登录';
 $('loginState').textContent=d.User?'当前账号 · '+d.User:(d.Open?'官网窗口已打开，尚未确认登录':'当前为访客模式');
 $('logout').disabled=!d.Open;$('verify').disabled=!d.Open;$('login').hidden=!!d.User;
}
async function auth(op){
 if(busyWeb)return;
 busyWeb=true;
 $('loginState').textContent='正在连接官网窗口…';
 try{accountStatus(await request(op,''))}catch(e){$('loginState').textContent=e.message}
 finally{busyWeb=false}
}
$('account').onclick=()=>{signin.showModal();auth('webState')};
$('leaveAccount').onclick=()=>signin.close();
$('login').onclick=()=>auth('webLogin');
$('verify').onclick=()=>auth('webVerify');
$('logout').onclick=()=>auth('webEnd');
$('links').onclick=()=>field.focus();
function cardCount(){
 const b=pool(),n=b.checked.size,rows=filteredCards(),left=Math.max(0,limit-jobs.length);
 const hidden=n-rows.filter(v=>b.checked.has(v.Bvid)).length;
 $('cardCount').textContent='已选 '+n+' · 显示 '+rows.length+' / '+b.items.size+' 条'+(hidden?' · 含筛选外 '+hidden+' 条':'')+(n>left?' · 空位 '+left:'');
 $('reviewCards').disabled=busyWeb||!n;
 $('downloadCards').disabled=busyWeb||!n||!left;
 $('downloadCards').textContent=!left?'队列已满':n>left?'提交前 '+left+' 项':'下载所选';
 $('cardFree').hidden=!jobs.some(j=>j.State==='done'||j.State==='skipped');
 $('cardFree').disabled=busyWeb;
}
function drawCards(){
 const b=pool(),box=$('cards'),frag=document.createDocumentFragment();
 for(const v of filteredCards()){
  const line=el('label'),check=el('input');check.type='checkbox';check.value=v.Bvid;check.checked=b.checked.has(v.Bvid);
  const info=el('div');info.append(el('b','',v.Title||v.Bvid),el('small','',[v.Author,v.Bvid].filter(Boolean).join(' · ')));
  if(v.View!=null)info.append(el('small','',v.View+' 播放 · '+v.Like+' 赞 · '+new Date(v.Pubdate*1000).toLocaleDateString()));
  line.append(check);thumb(line,v.Pic);line.append(info,el('span','',v.Duration));frag.append(line)
 }
 if(b.items.size&&!frag.childNodes.length)frag.append(el('p','','没有匹配项，可重置筛选或补全统计后再试。'));if(!b.items.size)frag.append(el('p','','结果将在这里显示，可跨页勾选，最多 200 条。'));
 box.replaceChildren(frag);cardCount()
}
function showSource(type){
 if(busyWeb)return toast('请等当前官网请求结束');
 if(type!==mode)clearFilters();mode=type;const space=type==='webSpace',b=pool();$('term').disabled=type==='webLater';
 $('discoverTitle').textContent=space?'UP 主投稿':'关键词搜索';
 $('term').placeholder=space?'粘贴个人空间链接或输入 UID':'输入要搜索的视频关键词';
 if(type==='webList'){$('discoverTitle').textContent='B 站收藏夹、合集与系列';$('term').placeholder='粘贴 B 站空间的列表链接'}
 if(type==='webLater'){$('discoverTitle').textContent='稍后再看';b.term='我的稍后再看'}
 $('term').value=b.term;$('go').textContent=space?'读取投稿':type==='webSearch'?'搜索':'读取列表';
 $('message').textContent=b.note||'将在独立浏览器打开 B 站。若遇验证，请在官网完成后读取当前页。';
 drawCards();discovery.showModal();$('term').focus()
}
$('searchTab').onclick=()=>showSource('webSearch');
$('spaceTab').onclick=()=>showSource('webSpace');
$('leaveSearch').onclick=()=>discovery.close();
$('cards').onchange=e=>{
 const c=e.target,b=pool();if(c.checked)b.checked.add(c.value);else b.checked.delete(c.value);cardCount()
};
$('bulk').onclick=()=>{filteredCards().forEach(v=>pool().checked.add(v.Bvid));drawCards()};
$('unpick').onclick=()=>{pool().checked.clear();drawCards()};
let activeSource='';
async function collect(op){
 if(busyWeb)return;
 const b=pool(),term=$('term').value.trim(),msg=$('message');
 if(!term)return msg.textContent='请先填写搜索词或 UP 主主页';
 if(op!==mode&&b.items.size>=limit)return msg.textContent='已达 200 条，请先处理本批或更换搜索条件';
 if(op!==mode&&activeSource!==mode+'|'+term)return msg.textContent='请先点击搜索或读取投稿，打开对应官网页面';
 busyWeb=true;cardCount();msg.textContent='正在读取官网页面，请保留新打开的浏览器窗口…';
 $('term').disabled=true;
 try{
  if(op===mode){
   activeSource=mode+'|'+term;

  }
  stopScan=false;$('stopPages').hidden=false;
  const maxPages=Math.min(20,Math.max(1,+$('pages').value||1)),cap=Math.min(200,Math.max(1,+$('cap').value||200));
  let total=0;
  for(let i=0;i<maxPages&&!stopScan&&discovery.open;i++){
   const d=await request(i===0?op:'webNext',term);accountStatus(d);
   if(!d.Items?.length){msg.textContent='未读取到新视频，已保留原有列表';break}
   if(i===0&&op===mode&&b.term!==term){b.term=term;b.items.clear();b.checked.clear()}
   let n=0;
   for(const item of d.Items||[]){
    if(b.items.size>=cap)break;
    if(!b.items.has(item.Bvid)){b.items.set(item.Bvid,item);n++}
   }
   total+=n;msg.textContent='本次新增 '+total+' 条 · 已读取 '+(i+1)+' 页 · 补全统计后可按日期和播放量筛选';
   drawCards();if(!n||b.items.size>=cap)break;
   if(i+1<maxPages)await new Promise(r=>setTimeout(r,900));
  }
 }catch(e){msg.textContent=e.message+(b.term!==term&&b.items.size?' · 已保留上次结果：'+b.term:'')}
 finally{$('stopPages').hidden=true;b.note=msg.textContent;busyWeb=false;$('term').disabled=mode==='webLater';drawCards()}
}
$('go').onclick=()=>collect(mode);
$('term').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)collect(mode)};
$('readPage').onclick=()=>collect('webRead');
$('nextPage').onclick=()=>collect('webNext');
$('reviewCards').onclick=()=>{
 const value=[...pool().checked].join('\n');discovery.close();openReview(value)
};
$('cardFree').onclick=async()=>{
 if(busyWeb)return;
 busyWeb=true;cardCount();
 const d=await api('clearDone');
 busyWeb=false;cardCount();
 $('message').textContent=d?'已移除完成和跳过的记录，文件和下载历史已保留':$('toast').textContent
};
$('downloadCards').onclick=async()=>{
 const b=pool();if(busyWeb)return;
 const visible=filteredCards().map(v=>v.Bvid).filter(id=>b.checked.has(id));
 const submitted=[...new Set([...visible,...b.checked])].slice(0,Math.max(0,limit-jobs.length));
 if(!submitted.length)return;
 busyWeb=true;cardCount();discovery.inert=true;
 try{
  const d=await api('add',{Text:submitted.map(k=>k+'?p=1').join('\n'),Reviewed:true});
  if(!d){$('message').textContent=$('toast').textContent;return}
  submitted.forEach(k=>b.checked.delete(k));
  const summary='已加入队列 '+d.Added+' 条 · 已有 '+(submitted.length-d.Added)+' 条';
  filter='all';$('queueSearch').value='';render(true);
  if(b.checked.size){drawCards();$('message').textContent=summary+' · 剩余 '+b.checked.size+' 条仍保留勾选'}
  else{discovery.close();toast(summary)}
 }finally{discovery.inert=false;busyWeb=false;cardCount()}
};

const browserDialog=$('browserDialog');
async function refreshBrowsers(save=false){
 const current=$('browserOptions').querySelector('input:checked');
 if(save&&!current)return;
 $('saveBrowser').disabled=true;$('rescan').disabled=true;
 $('browserNote').textContent=save?'正在保存…':'正在检测…';
 try{
  const d=await request(save?'setBrowser':'browsers',save?current.value:'');
  const name=id=>d.Choices.find(item=>item.ID===id)?.Name||'系统默认浏览器';
  $('browserNow').textContent='当前主界面 · '+name(d.Initial);
  const box=$('browserOptions');box.replaceChildren();
  for(const c of d.Choices){
   const label=el('label'),r=el('input');r.type='radio';r.name='browser';r.value=c.ID;
   r.checked=c.Available&&c.ID===d.Effective;r.disabled=!c.Available;
   label.append(r,el('span','',c.Name),el('small','',!c.Available?'未检测到':c.ID===d.Preferred?'首选':c.ID==='edge'?'默认':'已安装'));
   box.append(label)
  }
  $('browserNote').textContent=save?'已保存 · '+name(d.Preferred):!d.Effective?'未检测到支持的浏览器，请安装 Edge 后重新检测。':d.Effective!==d.Preferred?'未找到 '+name(d.Preferred)+'，暂用 '+name(d.Effective):'仅影响拾光，不更改系统默认浏览器。';
 }catch(e){$('browserNote').textContent=e.message}
 finally{$('saveBrowser').disabled=!$('browserOptions').querySelector('input:checked');$('rescan').disabled=false}
}
$('browserSettings').onclick=()=>{browserDialog.showModal();refreshBrowsers()};
$('browserClose').onclick=()=>browserDialog.close();
$('rescan').onclick=()=>refreshBrowsers();
$('saveBrowser').onclick=()=>refreshBrowsers(true);
$('browserOptions').onchange=()=>$('browserNote').textContent='点击「保存选择」后生效。';
