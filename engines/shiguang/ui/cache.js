'use strict';
(()=>{
 const pane=$('cachePane'),list=$('cacheList'),msg=$('cacheMessage'),button=$('cacheScan'),bar=$('cacheProgress');
 let current;
 function card(job,data){
  const row=el('article','cacheRow'),head=el('div','histTitle'),tracks=data.Tracks||[];
  head.append(el('b','',job.Title||job.Link),el('span','histBadge unknown',labels[job.State]));
  row.append(head);
  if(data.Error||!tracks.length)row.append(el('div','histProblem',data.Error||'没有断点记录，可能尚未开始传输。'));
  for(const t of tracks){
   const line=el('div','cacheLine'),full=t.State==='complete',bad=t.State==='invalid'||t.State==='restart';
   const name=t.Name==='audio'?'音频':'视频';
   line.append(el('span','histBadge '+(bad?'blocked':full?'verified':'ready'),name+' · '+t.Note));
   if(t.Total>0){
    const ratio=Math.min(100,Math.floor(100*t.Written/t.Total));
    const amount=el('span','',size(t.Written)+' / '+size(t.Total)+' · '+ratio+'%');
    line.append(amount)
   }
   row.append(line);
  }
  if(data.Moved)row.append(el('div','cacheAlert','默认目录已切换。本次可沿用原目录，避免清除缓存。原目录为 '+job.Dir));
  if(!data.Error){
   const act=el('button','cacheAction',job.State==='paused'?'继续此任务':data.Moved?'在原目录重试':'重试此任务');
   act.onclick=async()=>{
    act.disabled=true;
    const res=await api(job.State==='paused'?'resume':'retryOriginal',{Key:job.Key,Text:job.Token});
    const state=res?.Jobs?.find(j=>j.Key===job.Key)?.State;
    act.textContent=res?.Retry?.Duplicates?'已有相同任务':!state?'请刷新队列确认':state===job.State?'状态未变，请重新检查':'已提交';
   };
   row.append(act);
  }
  list.append(row)
 }
 async function run(){
  if(current){current.abort();return}
  const ctrl=new AbortController(),rows=jobs.filter(j=>matches(j)&&['paused','failed'].includes(j.State));
  current=ctrl;button.textContent='停止检查';list.replaceChildren();bar.max=rows.length||1;bar.value=0;
  let count=0,complete=0,resume=0;
  try{
   for(const j of rows){
    msg.textContent='检查中 '+(count+1)+' / '+rows.length+' · '+(j.Title||j.Link);
    const r=await fetch('/api',{...options({Op:'checkCache',Key:j.Key}),signal:ctrl.signal});
    if(!r.ok)throw Error();
    const data=await r.json();
    if(ctrl!==current||ctrl.signal.aborted)return;
    for(const t of data.Tracks||[]){
     if(t.State==='complete')complete++;
     if(t.State==='resume')resume++;
    }
    card(j,data);bar.value=++count;
   }
   msg.textContent=count?'已检查 '+count+' 项 · 完整缓存 '+complete+' 个 · 待来源确认 '+resume+' 个':'当前筛选没有可检查的任务。';
  }catch(e){
   if(ctrl===current)msg.textContent=(e.name==='AbortError'?'已停止':'本地检查中断')+' · 已检查 '+count+' / '+rows.length+' 项';
  }finally{
   if(ctrl===current){current=null;button.textContent='重新检查'}
  }
 }
 pane.onclose=()=>{current?.abort();current=null};
 button.onclick=run;
 $('cacheBtn').onclick=()=>{pane.showModal();run()};
})();
