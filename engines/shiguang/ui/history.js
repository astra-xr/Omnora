'use strict';
const historyStates={verified:'校验通过',changed:'内容变化',unverified:'无校验记录',ready:'文件齐全',partial:'部分缺失',missing:'全部缺失',blocked:'无法检查',unknown:'未检查',pending:'已提交'};
const hist={rows:[],checks:new Map(),selected:new Set(),shown:60,control:null,working:'',generation:0};
function stateOf(h){return hist.checks.get(h.Ref)?.State||'unknown'}
function canRepair(h){return ['partial','missing','changed'].includes(stateOf(h))}
function historyMatches(){
 const term=$('histFilter').value.trim().toLowerCase(),mode=$('histStatus').value;
 return hist.rows.filter(h=>(!mode||(mode==='canRepair'?canRepair(h):stateOf(h)===mode))&&
  (!term||[h.Title,h.Author,h.Link,h.ID,h.File,h.Note,...(h.Files||[])].join(' ').toLowerCase().includes(term)))
}
function histNotice(text){$('histMessage').textContent=text}
async function historyCall(op,refs,signal,text=''){
 const r=await fetch('/api',{...options({Op:op,Refs:refs,Text:text}),signal});
 if(!r.ok)throw Error('本地请求失败，请刷新历史后重试');
 const d=await r.json();if(d.Error)throw Error(d.Error);return d
}
function historyControls(rows=historyMatches()){
 const eligible=rows.filter(canRepair),sel=hist.selected.size,busy=!!hist.working;
 $('histAll').disabled=busy||!eligible.length;
 $('histAll').checked=!!sel&&eligible.length===sel;
 $('histAll').indeterminate=sel>0&&sel<eligible.length;
 $('histPicked').textContent='已选 '+sel+' / '+eligible.length+' 项';
 $('histRepair').disabled=!sel||busy;
 $('histRepair').textContent=sel?'补齐所选 ('+sel+')':'补齐所选';
 $('scanHistory').disabled=!hist.rows.length||busy&&hist.working!=='scan';
 $('scanHistory').textContent=hist.working==='scan'?'停止检查':'检查文件';
 $('verifyHistory').disabled=hist.working!=='verify'&&(busy||!rows.length);
 $('verifyHistory').textContent=hist.working==='verify'?'停止校验':'校验内容';
 $('forget').disabled=busy||!hist.rows.length;
 $('histExport').disabled=busy||!rows.length;
 $('locateHistory').disabled=busy||!rows.length;
 $('historyClose').disabled=hist.working==='submit';
 $('histFilter').disabled=$('histStatus').disabled=['submit','verify'].includes(hist.working);
 $('records').querySelectorAll('.enroll').forEach(n=>n.disabled=busy);
 $('records').querySelectorAll('input').forEach(n=>{n.disabled=busy;n.checked=hist.selected.has(n.value)});
}
function historyCard(h){
 const row=el('article','histRow'),body=el('div','histBody'),state=stateOf(h),check=hist.checks.get(h.Ref);
 const title=el('div','histTitle'),name=el('b','',h.Title||h.Link);
 if(canRepair(h)){
  const n=el('input');n.type='checkbox';n.value=h.Ref;n.setAttribute('aria-label','补齐 '+(h.Title||h.Link));title.append(n)
 }
 const badge=state==='changed'?'内容变化':state==='partial'&&check.Found===check.Total?'上次未完成':historyStates[state]+(check?.Total&&state!=='blocked'?' '+check.Found+'/'+check.Total:'');
 title.append(name,el('span','histBadge '+state,badge));
 body.append(title,el('small','',[h.Author?'@'+h.Author:'',h.When,h.Quality,size(h.Bytes||0),h.ID||h.Link].filter(Boolean).join(' · ')));
 if(h.Note)body.append(el('div','histProblem',h.Note));
 if(check?.Problems?.length)body.append(el('div','histProblem',check.Problems.join('；')));
 const details=el('details'),files=h.Files?.length?h.Files:[h.File];
 details.append(el('summary','',(h.Hashes?.length?'路径与 SHA-256':'查看路径')+' ('+files.length+')'));
 for(const [i,path] of files.entries()){
  details.append(el('small','histPath',path));
  if(h.Hashes?.[i])details.append(el('code','histSum',h.Hashes[i]))
 }
 const actions=el('div','histActions'),link=el('button','','复制链接'),open=el('button','','打开目录');
 link.onclick=async()=>{
  const k=h.ID||h.Link,url=/^(BV|av)/.test(k)?'https://www.bilibili.com/video/'+k:k;
  try{await navigator.clipboard.writeText(url);link.textContent='已复制'}catch{histNotice('请手动复制 '+url)}
 };
 open.onclick=async()=>{try{await historyCall('openHistory',[h.Ref])}catch(e){histNotice(e.message)}};
 actions.append(details);
 if(!h.Hashes?.length&&['ready','unverified'].includes(state)){
  const enroll=el('button','enroll','建立校验记录');enroll.onclick=()=>enrollRecord(h);actions.append(enroll)
 }
 actions.append(link,open);body.append(actions);row.append(body);return row
}
function drawHistory(reset=false){
 const box=$('records'),rows=historyMatches(),scroll=reset?0:box.scrollTop;
 if(reset)hist.shown=60;
 const eligible=new Set(rows.filter(canRepair).map(h=>h.Ref));
 for(const k of hist.selected)if(!eligible.has(k))hist.selected.delete(k);
 const counts={};
 for(const h of hist.rows){const k=stateOf(h);counts[k]=(counts[k]||0)+1}
 $('histSummary').textContent=['显示 '+rows.length+' / '+hist.rows.length+' 条',...Object.keys(historyStates).filter(k=>counts[k]).map(k=>historyStates[k]+' '+counts[k])].join(' · ');
 const frag=document.createDocumentFragment();
 for(const h of rows.slice(0,hist.shown))frag.append(historyCard(h));
 if(!rows.length)frag.append(el('p','histEmpty',hist.rows.length?'没有符合当前筛选条件的记录':'暂无下载历史'));
 if(rows.length>hist.shown){
  const more=el('button','','再显示 60 条');more.onclick=()=>{hist.shown+=60;drawHistory()};frag.append(more)
 }
 box.replaceChildren(frag);box.scrollTop=scroll;historyControls(rows)
}
async function loadHistory(scan=false){
 const seq=++hist.generation;
 hist.control?.abort();hist.control=new AbortController();
 hist.working=scan?'scan':'load';hist.selected.clear();hist.checks.clear();
 histNotice(scan?'正在读取历史记录…':'「检查文件」快速核对路径和大小。「校验内容」读取当前筛选结果，按 SHA-256 比对。');historyControls();
 try{
  const {History}=await request('history','',hist.control.signal);if(seq!==hist.generation)return;
  hist.rows=(History||[]).reverse().sort((a,b)=>(b.When||'').localeCompare(a.When||''));drawHistory(true);
  if(!scan)return;
  for(let i=0;i<hist.rows.length;i+=80){
   const refs=hist.rows.slice(i,i+80).map(h=>h.Ref);
   histNotice('正在检查原路径 · '+i+' / '+hist.rows.length);
   const d=await historyCall('checkHistory',refs,hist.control.signal);if(seq!==hist.generation)return;
   for(const [ref,c] of Object.entries(d.Checks||{}))hist.checks.set(ref,c);
  }
  histNotice('检查完成。整组文件已移动时，请先点「重新定位」，避免重复下载。')
 }catch(e){if(seq===hist.generation)histNotice(e.name==='AbortError'?'已停止，保留已检查的结果。':e.message)}
 finally{if(seq===hist.generation){hist.working='';hist.control=null;drawHistory(true)}}
}
$('verifyHistory').onclick=async()=>{
 if(hist.working==='verify'){hist.control?.abort();return}
 const rows=historyMatches();if(hist.working||!rows.length)return;
 const seq=++hist.generation,ctrl=new AbortController();
 hist.control=ctrl;hist.working='verify';hist.selected.clear();
 for(const h of rows)hist.checks.delete(h.Ref);
 historyControls(rows);
 try{
  for(const [i,h] of rows.entries()){
   histNotice('正在校验 '+(i+1)+' / '+rows.length+' · '+(h.Title||h.Link)+' · '+size(h.Bytes||0));
   const d=await historyCall('verifyHistory',[h.Ref],ctrl.signal);if(seq!==hist.generation)return;
   hist.checks.set(h.Ref,d.Checks[h.Ref]||{State:'blocked',Problems:['历史已变化，请重新打开']});
  }
  histNotice('内容校验完成。变化可能来自手动修改。旧记录可在确认文件可信后建立校验记录。')
 }catch(e){if(seq===hist.generation)histNotice(e.name==='AbortError'?'已停止校验，保留已完成的结果。':e.message)}
 finally{if(seq===hist.generation){hist.working='';hist.control=null;drawHistory(true)}}
};
async function enrollRecord(h){
 if(hist.working||!confirm('将把当前文件作为日后校验的依据。请先确认文件未损坏且来源可信。继续吗？'))return;
 hist.working='submit';historyControls();histNotice('正在读取文件并保存校验值…');
 try{
  const d=await historyCall('enrollHistory',[h.Ref]);
  const index=hist.rows.indexOf(h);hist.rows[index]=d.Record;
  hist.checks.delete(h.Ref);
  const n=d.Record.Hashes.length;
  hist.checks.set(d.Record.Ref,{State:'ready',Total:n,Found:n,Verified:0});
  histNotice('已建立校验记录，可在下次校验时比对内容。')
 }catch(e){histNotice(e.message)}
 finally{hist.working='';drawHistory()}
}
$('historyBtn').onclick=()=>{
 $('histFilter').value=$('histStatus').value='';hist.rows=[];$('records').replaceChildren();$('histSummary').textContent='';
 $('historyPane').showModal();loadHistory()
};
$('historyPane').oncancel=e=>{if(hist.working==='submit')e.preventDefault()};
$('historyPane').onclose=()=>{hist.control?.abort();hist.generation++};
$('scanHistory').onclick=()=>{if(hist.working==='scan')hist.control?.abort();else loadHistory(true)};
$('histFilter').oninput=$('histStatus').onchange=()=>drawHistory(true);
$('records').onchange=e=>{
 const n=e.target;if(n.type!=='checkbox')return;
 if(n.checked&&hist.selected.size>=200){n.checked=false;histNotice('每批最多选择 200 项');return}
 if(n.checked)hist.selected.add(n.value);else hist.selected.delete(n.value);
 historyControls()
};
$('histAll').onchange=e=>{
 hist.selected.clear();
 if(e.target.checked){
  const items=historyMatches().filter(canRepair);
  for(const h of items.slice(0,200))hist.selected.add(h.Ref);
  if(items.length>200)histNotice('已选择当前筛选中的前 200 项，请分批补齐。')
 }
 historyControls()
};
$('histRepair').onclick=async()=>{
 const refs=[...hist.selected];if(!refs.length||hist.working)return;
 const full=hist.rows.filter(h=>hist.selected.has(h.Ref)&&stateOf(h)==='missing').length;
 const changed=hist.rows.filter(h=>hist.selected.has(h.Ref)&&stateOf(h)==='changed').length;
 if((full||changed)&&!confirm([full?full+' 项可能需要完整下载。':'',changed?changed+' 项文件有变化，可能经过手动编辑。原文件会保留，重新获取的文件另存。':'','继续补齐所选 '+refs.length+' 项？'].join('')))return;
 hist.working='submit';historyControls();histNotice('正在复查文件和队列…');
 try{
  const d=await historyCall('repairHistory',refs);
  for(const [ref,check] of Object.entries(d.Checks||{}))hist.checks.set(ref,check);
  for(const ref of d.Accepted||[]){hist.selected.delete(ref);hist.checks.set(ref,{State:'pending'})}
  const skipped=Object.values(d.Skipped||{});
  histNotice(['已提交 '+d.Added+' 项',skipped.length?'跳过 '+skipped.length+' 项，'+[...new Set(skipped)].join('；'):'',d.Warning].filter(Boolean).join(' · '));
  if(d.Added){filter='all';$('queueSearch').value='';await api('status');render(true)}
 }catch(e){histNotice('提交未确认，请检查队列。'+e.message)}
 finally{hist.working='';drawHistory()}
};
$('forget').onclick=async()=>{
 if(!confirm('清除全部本机下载历史？成品和队列会保留，跨次去重将失效。'))return;
 hist.working='submit';historyControls();
 try{const d=await request('forget','');hist.rows=[];hist.selected.clear();hist.checks.clear();drawHistory(true);histNotice(d.Warning||'已清除下载历史，成品未删除。')}catch(e){histNotice(e.message)}finally{hist.working='';historyControls()}
};
$('histExport').onclick=()=>exportTable(historyMatches().map(h=>{
 const c=hist.checks.get(h.Ref);
 return {标题:h.Title,作者:h.Author,链接:h.Link,下载时间:h.When,画质:h.Quality,总字节:h.Bytes,本地状态:historyStates[stateOf(h)],通过校验:c?.Verified,校验值:(h.Hashes||[]).join('\n'),可用文件:c?.Found,记录文件:c?.Total,检查说明:c?.Problems?.join('；'),保存文件:(h.Files?.length?h.Files:[h.File]).join('\n'),输出设置:JSON.stringify(h.Recipe),未完成项:h.Note}
}),'csv').catch(e=>histNotice(e.message));
