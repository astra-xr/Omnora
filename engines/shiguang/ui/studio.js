'use strict';
let stopScan=false;
for(const b of document.querySelectorAll('[data-close]'))b.onclick=()=>b.closest('dialog').close();
$('listTab').onclick=()=>showSource('webList');
$('laterTab').onclick=()=>showSource('webLater');
$('pauseAll').onclick=()=>api('pauseAll');
$('resumeAll').onclick=()=>api('resumeAll');
$('stopPages').onclick=()=>{stopScan=true;$('message').textContent='正在停止，等待当前请求完成'};
discovery.onclose=()=>stopScan=true;
function thumb(row,url){
 if(!url)return;
 try{const u=new URL(url,'https://www.bilibili.com');
 if(!/\.(hdslb|biliimg)\.com$/.test(u.hostname))return;
 u.protocol='https:';const image=el('img','cover');image.alt='';image.loading='lazy';image.referrerPolicy='no-referrer';image.onerror=()=>image.remove();image.src=u.href;row.append(image)
 }catch{}
}
function seconds(v){return v.Seconds||String(v.Duration||'').split(':').reduce((s,n)=>s*60+(+n||0),0)}
function filteredCards(){
 const words=$('exclude').value.toLowerCase().split(/[\s,，]+/).filter(Boolean);
 const min=+$('mins').value*60,max=+$('maxs').value*60;
 const f=$('fromDate').value,t=$('toDate').value;
 const rows=[...pool().items.values()].filter(v=>{
 const txt=(v.Title+' '+v.Author).toLowerCase(),sec=seconds(v);
 if(words.some(w=>txt.includes(w))||sec<min||(max&&sec>max))return false;
 if(f||t){if(!v.Pubdate)return false;const date=new Date(v.Pubdate*1000);if(f&&date<new Date(f+'T00:00:00')||t&&date>new Date(t+'T23:59:59'))return false}
 return true
 });
 const k=$('order').value;if(k)rows.sort((a,b)=>k==='Seconds'?seconds(b)-seconds(a):(b[k]||0)-(a[k]||0));return rows;
}
for(const id of ['mins','maxs','order','exclude','fromDate','toDate'])$(id).oninput=drawCards;
$('enrich').onclick=async()=>{
 if(busyWeb)return;
 const b=pool(),rows=[...b.items.values()].filter(v=>v.View==null);
 busyWeb=true;stopScan=false;$('stopPages').hidden=false;cardCount();
 let errors=0,n=0;
 try{
 for(const item of rows){
 if(stopScan||!discovery.open)break;
 try{
 const {Video:v}=await request('inspect',item.Bvid);
 Object.assign(item,{Author:v.Owner.Name,Title:v.Title,Pic:v.Pic,Pubdate:v.Pubdate,Seconds:v.Pages.reduce((sum,p)=>sum+p.Duration,0),View:v.Stat.View,Like:v.Stat.Like})
 }catch{errors++}
 $('message').textContent='统计 '+(++n)+' / '+rows.length+' · 失败 '+errors;
 if(n%5===0)drawCards();if(n<rows.length)await new Promise(r=>setTimeout(r,750))
 }
 }finally{busyWeb=false;$('stopPages').hidden=true;drawCards()}
};
const schema={
 netFields:[['Workers','同时下载',[1,2,3,4,5]],['Retries','网络重试次数',[0,1,2,3,4,5,6,7,8]],['Rate','总限速 KB/s · 0 不限',null]],
 outFields:[['Video','视频',['mp4','mkv']],['Audio','音频',['m4a','mp3','flac']],['Cover','封面',['jpg','png','webp']],['Sub','字幕',['srt','ass','txt']],['Dan','弹幕',['xml','ass']],['Desc','简介',['txt','md']],['Meta','作品信息',['json','csv']]],
 qualityFields:[['Height','分辨率',[360,480,720,1080,1440,2160,4320]],['FPS','帧率',[24,25,30,50,60,120]],['Codec','编码',{avc:'H.264',hev:'H.265',av01:'AV1'}],['Range','动态范围',{sdr:'SDR',hdr:'HDR',dv:'杜比视界'}],['Bitrate','音频转码 kbps',[96,128,192,256,320]]],
 flowFields:[['Workflow','下载后处理',{archive:'按平台 / 作者 / 合集归档',compress:'另存压缩视频',study:'学习资料 · 音频与字幕',handoff:'生成万象交接清单'}]]
};
const numeric=new Set(['Workers','Retries','Rate','Height','FPS','Bitrate']);
for(const [group,params] of Object.entries(schema)){
 for(const [id,txt,choices] of params){
  const label=el('label','',txt),c=el(choices?'select':'input');c.id='cfg'+id;
  if(choices){
   if(group!=='netFields')c.add(new Option(group==='qualityFields'?'自动':'关闭',''));
   for(const [val,name] of Array.isArray(choices)?choices.map(x=>[x,x]):Object.entries(choices))c.add(new Option(String(name).toUpperCase()+(id==='Height'?'P':''),val))
  }else{c.type='number';c.min=0;c.max=1000000;c.required=true}
  label.append(c);$(group).append(label)
 }
}
async function settingsCall(Config){
 const res=await fetch('/api',options({Op:Config?'configure':'config',Config}));if(!res.ok)throw Error('无法读取下载设置');
 const data=await res.json();if(data.Error||data.Warning)throw Error(data.Error||data.Warning);
 const c=data.Config,r=c.Recipe;
 for(const [group,params] of Object.entries(schema))for(const [id] of params)$('cfg'+id).value=group==='netFields'?c[id]:r[id]||'';
 $('Template').value=r.Template;$('Strict').checked=r.Strict;
 $('ffHint').textContent=(data.FFmpeg?'已检测到 FFmpeg。':'未检测到 FFmpeg。请将 ffmpeg.exe 放在拾光同目录或加入 PATH。')+' MKV、音频转码、压缩及部分封面需要它。B 站分轨 M4A 选自动码率可直接保存。字幕取首条公开字幕。';
 $('configHint').textContent=[r.Video,r.Audio,r.Cover,r.Sub,r.Dan,r.Desc,r.Meta].filter(Boolean).join(' / ').toUpperCase()+' · '+c.Workers+' 路';
}
$('settingsBtn').onclick=async()=>{$('settingsPane').showModal();$('cfgError').textContent='';try{await settingsCall()}catch(e){$('cfgError').textContent=e.message}};
$('settingsForm').onsubmit=async e=>{
 e.preventDefault();const c={Recipe:{Template:$('Template').value.trim(),Strict:$('Strict').checked}};
 for(const [group,params] of Object.entries(schema))for(const [id] of params){
 const v=$('cfg'+id).value;(group==='netFields'?c:c.Recipe)[id]=numeric.has(id)?Number(v):v
 }
 if(c.Recipe.Workflow==='study'){c.Recipe.Audio||='m4a';c.Recipe.Sub||='srt'}
 if(c.Recipe.Workflow==='compress'&&!c.Recipe.Video){$('cfgError').textContent='压缩工作流需要选择视频格式';return}
 try{await settingsCall(c);$('settingsPane').close();toast('设置已保存')}catch(err){$('cfgError').textContent=err.message}
};
settingsCall().catch(e=>$('configHint').textContent=e.message);
$('probe').onclick=async()=>{
 const box=$('estimate');box.hidden=false;box.textContent='正在读取首条作品可用画质…';$('probe').disabled=true;
 try{const d=await (await fetch('/api',options({Op:'probe',Text:field.value,Compat:$('quality').value==='compat'}))).json();
 box.textContent=d.Error||[d.Title+' '+d.Part,d.Selected,d.Estimate?'估算原始流 '+size(d.Estimate):'无法估算体积',d.Free?'磁盘可用 '+size(d.Free):'',d.Available].filter(Boolean).join(' · ')
 }catch{box.textContent='估算失败，请检查网络'}finally{$('probe').disabled=false}
};
field.addEventListener('input',()=>$('estimate').hidden=true);
let previousClipboard='',reading=false;
async function listen(){
 if(!$('watch').checked||reading||!document.hasFocus()||document.querySelector('dialog[open]'))return;
 reading=true;
 try{
 const raw=(await navigator.clipboard.readText()).slice(0,50000);
 if(!$('watch').checked||raw===previousClipboard)return;
 previousClipboard=raw;
 const found=raw.match(/https?:\/\/(?:(?:(?:www|m|v)\.)?(?:ies)?douyin\.com|(?:www\.|m\.)?bilibili\.com\/video|b23\.tv)\/[^\s，。；]+|BV[a-zA-Z0-9]{10}(?:\?p=\d+)?|\bav\d+(?:\?p=\d+)?/gi)||[];
 const value=[...new Set([...field.value.split('\n'),...found])].filter(Boolean).join('\n');
 if(found.length&&value.length<=50000&&value!==field.value){field.value=value;inputChanged();toast('已填入剪贴板链接，请核对后下载')}
 }catch{$('watch').checked=false;toast('无法读取剪贴板，请允许访问或手动粘贴')}finally{reading=false}
}
$('watch').onchange=()=>{previousClipboard='';listen()};setInterval(listen,2000);
async function exportTable(rows,fmt){
 if(!rows.length)return toast('没有可导出内容');
 let blob;
 if(fmt==='json')blob=new Blob([JSON.stringify(rows,null,2)],{type:'application/json'});
 else{
 const data=[Object.keys(rows[0]),...rows.map(r=>Object.values(r).map(v=>String(v??'')))];
 const res=await fetch('/api',options({Op:fmt,Rows:data}));if(!res.ok)throw Error('导出失败，请缩小范围');blob=await res.blob()
 }
 const a=el('a');a.href=URL.createObjectURL(blob);a.download='Shiguang-'+Date.now()+'.'+fmt;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),6000)
}
function rowData(v){return {标题:v.Title,作者:v.Author,链接:v.Bvid.startsWith('https:')?v.Bvid:'https://www.bilibili.com/video/'+v.Bvid,时长:v.Duration,播放:v.View,点赞:v.Like,发布时间:v.Pubdate?new Date(v.Pubdate*1000).toLocaleString():'',封面:v.Pic}}
$('cardExport').onclick=()=>exportTable((pool().checked.size?[...pool().checked].map(k=>pool().items.get(k)):filteredCards()).map(rowData),$('cardFmt').value).catch(e=>alert(e.message));
function txtExport(){
 const s=orderedKeys().map(k=>k.startsWith('https:')?k:'https://www.bilibili.com/video/'+k).join('\r\n');
 const a=el('a');a.href=URL.createObjectURL(new Blob([s],{type:'text/plain;charset=utf-8'}));a.download='Shiguang-links.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
}
$('export').onclick=()=>{
 if($('partFmt').value==='txt')return txtExport();
 const rows=orderedKeys().map(k=>{const a=review.rows.get(k),v=a.video;return rowData({...v,...v.Stat,Bvid:k,Title:a.title,Author:v.Owner.Name,Duration:a.duration})});
 exportTable(rows,$('partFmt').value).catch(e=>alert(e.message))
};

function showJob(key){
 const j=jobs.find(row=>row.Key===key);if(!j)return;
 const detail=$('jobBody');detail.replaceChildren();
 const info=[['作品',j.Title||j.Link],['来源',j.Link],['状态',labels[j.State]],['当前进度',size(j.Received)+(j.Size>0?' / '+size(j.Size):'')],['画质',j.Quality],['尝试重试',j.Attempt?j.Attempt+' 次':''],['处理结果',j.Note],['保存目录',j.Dir],['已保存文件',(j.Files||[]).join('\n')]].filter(a=>a[1]);
 if(['failed','partial'].includes(j.State)){
  const reason=diagnose(j);info.push(['可能原因',reason.name],['处理建议',reason.tip])
 }
 for(const [label,value] of info){detail.append(el('b','',label),el('span','',value))}
 const copy=$('copyInfo');copy.textContent='复制详情';
 copy.onclick=async()=>{try{await navigator.clipboard.writeText(info.map(a=>a.join('　')).join('\n'));copy.textContent='已复制'}catch{copy.textContent='请手动选择文字复制'}};
 $('showSaved').onclick=()=>{ $('jobInfo').close();api('open',{Key:key}) };
 $('jobInfo').showModal();
}
// Batch selection is independent of the visible 100-row page.
function markChoice(key,checked){
 if(review.chosen.has(key)!==checked)draftChanged();
 (review.manual??=new Set()).add(key);
 if(checked)review.chosen.add(key);else review.chosen.delete(key)
}
function resetReviewUI(){
 $('batchReport').textContent='';$('undoExisting').hidden=true;
 $('find').value='';$('onlyPicked').checked=false;$('rangeInput').value='';
 $('problems').open=false;$('draftStatus').textContent='';$('rangeTarget').replaceChildren();
 $('partList').scrollTop=0
}
function refreshRanges(b){
 const select=$('rangeTarget'),previous=select.value,byID=new Map();
 for(const row of b.rows.values()){
  const v=row.video;
  if(v.Pages.length>1&&v.Platform!=='抖音')byID.set(v.Bvid,v)
 }
 $('rangeTools').hidden=!byID.size;
 if(select.options.length!==byID.size){
  select.replaceChildren();
  for(const [id,v] of byID)select.add(new Option(v.Title+' · 共 '+v.Pages.length+' P',id));
  if(byID.has(previous))select.value=previous
 }
}
function parseRange(text,total){
 const chosen=new Set();
 for(const term of text.trim().split(/[,，、;；]/)){
  const m=term.trim().match(/^p?(\d+)(?:\s*[-~至–—]\s*p?(\d+))?$/i);
  if(!m)throw Error('请按 1-5,8,12 的格式输入分 P');
  const start=Number(m[1]),end=Number(m[2]||m[1]);
  if(start<1||end>total||end<start)throw Error('范围无效，请按从小到大输入 1 至 '+total+' 之间的分 P');
  for(let i=start;i<=end;i++)chosen.add(i)
 }
 return chosen
}
function resetSelection(def){
 for(const key of review.rows.keys())markChoice(key,def&&review.defaults.has(key));
 $('onlyPicked').checked=false;drawRows()
}
$('onlyPicked').onchange=()=>{review.shown=100;drawRows()};
$('resetParts').onclick=()=>resetSelection(false);
$('defaults').onclick=()=>resetSelection(true);
$('invert').onclick=()=>{for(const row of visibleRows())markChoice(row.key,!review.chosen.has(row.key));drawRows()};
$('setRange').onclick=()=>{
 const id=$('rangeTarget').value,v=review.rows.get(id+'?p=1')?.video;if(!v)return;
 try{
  const selected=parseRange($('rangeInput').value,v.Pages.length);
  v.Pages.forEach((_,i)=>markChoice(id+'?p='+(i+1),selected.has(i+1)));
  $('find').value='';$('onlyPicked').checked=true;review.shown=100;drawRows();$('partList').scrollTop=0
 }catch(e){$('partError').textContent=e.message}
};
$('rangeInput').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('setRange').click()};
$('rangeTarget').onchange=()=>{$('rangeInput').value='';totals()};
function clearFilters(){
 for(const id of ['mins','maxs','order','exclude','fromDate','toDate'])$(id).value=''
}
$('resetFilters').onclick=()=>{clearFilters();drawCards()};
$('clearDone').onclick=()=>api('clearDone');
function encodeDraft(b){
 const videos=new Map();
 for(const row of b.rows.values()){
  const v=row.video;if(videos.has(v.Bvid))continue;
  videos.set(v.Bvid,{Bvid:v.Bvid,Title:v.Title,Owner:v.Owner,Platform:v.Platform,Stat:v.Stat,Pubdate:v.Pubdate,Pages:v.Pages.map(({Part,Duration})=>({Part,Duration}))})
 }
 return {Links:[...b.links],Pending:[...b.pending],Failed:[...b.errors.keys()],Chosen:[...b.chosen],Defaults:[...b.defaults],Manual:[...(b.manual||[])],More:[...b.more],Videos:[...videos.values()]}
}
function draftBanner(d){
 $('draftBanner').hidden=!d.Saved&&!d.Error;
 $('loadDraft').disabled=!!d.Error;
 $('draftTime').textContent=d.Error||('本地草稿 · '+d.Saved+' · 已选 '+d.Count+' 项 · 待解析 '+d.Pending+' 条')
}
$('saveDraft').onclick=async()=>{
 const button=$('saveDraft'),b=review;button.disabled=true;const revision=b.revision;
 try{
  const data=encodeDraft(review);
  const res=await fetch('/api',options({Op:'saveDraft',Draft:data}));
  if(!res.ok)throw Error('无法保存，草稿过大或本地连接中断');
  const d=await res.json();if(d.Error)throw Error(d.Error);
  draftBanner(d);if(b===review){b.saved=true;$('draftStatus').textContent='已保存当前进度 · '+d.Saved+' · 再次保存会更新这份草稿';if(b.revision!==revision)showDirty()}
 }catch(e){$('draftStatus').textContent=e.message}finally{button.disabled=false}
};
$('loadDraft').onclick=async()=>{
 try{
  const {Draft:d}=await request('loadDraft','');if(!d)return draftBanner({});
  const b={text:d.Links.join('\n'),links:new Set(d.Links),known:new Set(d.Links.map(k=>k.split('?')[0])),more:new Set(d.More),pending:d.Pending||[],ignored:[],success:new Set(d.Links),errors:new Map(),rows:new Map(),chosen:new Set(),defaults:new Set(d.Defaults),shown:100};
  for(const key of d.Failed||[]){b.success.delete(key);b.errors.set(key,'上次解析失败，可重新尝试')}
  for(const key of b.pending)b.success.delete(key);
  for(const video of d.Videos||[])acceptResult(b,{Video:video,P:0});
  for(const key of d.Chosen||[])if(b.rows.has(key))b.chosen.add(key);
  b.manual=new Set(d.Manual);
  review=b;b.saved=true;resetReviewUI();$('draftStatus').textContent='恢复自 '+d.Saved+' · 变更后请重新保存';
  $('parts').showModal();updateReview()
 }catch(e){toast(e.message)}
};
$('deleteDraft').onclick=async()=>{
 if(!confirm('删除这份本地采集草稿？下载队列与文件不受影响。'))return;
 try{draftBanner(await request('deleteDraft',''))}catch(e){toast(e.message)}
};
request('draftInfo','').then(draftBanner).catch(e=>draftBanner({Error:e.message}));
