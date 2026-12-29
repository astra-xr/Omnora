'use strict';
const loc={refs:[],plan:null,selected:new Set(),ctrl:null,saving:false};
function locationMessage(text){$('locMessage').textContent=text}
function locationControls(){
 const all=$('locAll'),n=loc.selected.size,total=loc.plan?.Rows.filter(r=>!r.Reason).length||0;
 const busy=!!loc.ctrl||loc.saving;
 $('locPage').disabled=$('locPick').disabled=busy;
 $('locateClose').disabled=loc.saving;
 $('locStop').hidden=!loc.ctrl;
 $('locApply').disabled=busy||!n;
 $('locApply').textContent=loc.saving?'正在复核…':n?'更新所选路径 ('+n+')':'更新所选路径';
 $('locReview').hidden=$('locRows').hidden=$('locRoot').hidden=!loc.plan;
 all.indeterminate=n>0&&n<total;all.checked=n>0&&n===total;all.disabled=busy||!total;
 $('locCount').textContent='已选 '+n+' / 匹配 '+total+' / 检查 '+(loc.plan?.Rows.length||0)+' 条';
 $('locMatched').disabled=busy||!total;
 $('locRows').querySelectorAll('input').forEach(c=>{c.checked=loc.selected.has(c.value);c.disabled=busy})
}
function resetLocationPreview(){
 loc.plan=null;loc.selected.clear();$('locRows').replaceChildren();$('locMatched').checked=false;
 $('locRoot').textContent='';locationControls()
}
function showLocations(){
 const box=$('locRows'),frag=document.createDocumentFragment();
 const rows=loc.plan.Rows.filter(r=>!$('locMatched').checked||!r.Reason);
 rows.sort((a,b)=>Number(!!a.Reason)-Number(!!b.Reason));
 for(const r of rows){
  const item=el('article','locRow'),head=el('label'),name=el('b','',r.Title||r.From);
  if(!r.Reason){
   const c=el('input');c.type='checkbox';c.value=r.Ref;head.append(c);
  }
  head.append(name);item.append(head);
  if(r.Reason){item.append(el('small','',r.Reason))}
  else{
   head.append(el('span','locTag',r.Count+' 个文件 · '+(r.Content?'SHA-256 一致':r.PerFile?'逐个核对大小':'核对总大小')));
   for(const [label,value] of [['原路径',r.From],['新路径',r.To]]){
    const line=el('div','locPath');line.append(el('span','',label),el('span','',value));item.append(line)
   }
  }
  frag.append(item)
 }
 box.replaceChildren(frag);box.scrollTop=0;locationControls()
}
$('locateHistory').onclick=()=>{
 loc.refs=historyMatches().map(r=>r.Ref);
 if(!loc.refs.length||hist.working)return;
 const select=$('locPage');select.replaceChildren();
 for(let i=0;i<loc.refs.length;i+=200){
  const label=loc.refs.length<=200?'当前筛选 · '+loc.refs.length+' 条':'当前筛选 · 第 '+(i+1)+'–'+Math.min(i+200,loc.refs.length)+' 条';
  select.add(new Option(label,String(i)))
 }
 resetLocationPreview();
 locationMessage('请选择尽量具体的文件夹。原位置仍有文件、存在多处匹配或文件不齐的记录会跳过。');
 $('locatePane').showModal()
};
$('locPage').onchange=()=>{resetLocationPreview();locationMessage('范围已更新，请重新选择文件夹。')};
$('locPick').onclick=async()=>{
 if(loc.ctrl||loc.saving)return;
 const offset=Number($('locPage').value),ctrl=new AbortController();loc.ctrl=ctrl;
 resetLocationPreview();locationMessage('请选择新文件夹。将核对文件名、大小及已有校验值，大文件需稍候。');
 try{
  const d=await historyCall('locateHistory',loc.refs.slice(offset,offset+200),ctrl.signal);
  if(loc.ctrl!==ctrl)return;
  if(d.Cancelled){locationMessage('已取消，记录保持不变。');return}
  loc.plan=d.Plan;$('locRoot').textContent='查找范围　'+loc.plan.Root;
  showLocations();locationMessage(loc.plan.Rows.some(r=>!r.Reason)?'请勾选要关联的记录。预览有效期为 10 分钟。':'没有可更新的记录，请查看原因或另选目录。')
 }catch(e){if(loc.ctrl===ctrl)locationMessage(e.name==='AbortError'?'已停止，未更新路径。':e.message)}
 finally{if(loc.ctrl===ctrl){loc.ctrl=null;locationControls()}}
};
$('locRows').onchange=e=>{
 if(e.target.type!=='checkbox')return;
 if(e.target.checked)loc.selected.add(e.target.value);else loc.selected.delete(e.target.value);
 locationControls()
};
$('locAll').onchange=e=>{
 loc.selected.clear();
 if(e.target.checked)for(const r of loc.plan.Rows)if(!r.Reason)loc.selected.add(r.Ref);
 locationControls()
};
$('locMatched').onchange=showLocations;
$('locStop').onclick=()=>loc.ctrl?.abort();
$('locateClose').onclick=()=>$('locatePane').close();
$('locatePane').oncancel=e=>{if(loc.saving)e.preventDefault()};
$('locatePane').onclose=()=>{loc.ctrl?.abort();loc.ctrl=null;resetLocationPreview();loc.refs=[]};
$('locApply').onclick=async()=>{
 if(loc.saving||!loc.plan||!loc.selected.size)return;
 loc.saving=true;locationControls();locationMessage('正在复核文件和队列…');
 let updated;
 try{
  const d=await historyCall('applyLocations',[...loc.selected],undefined,loc.plan.ID);
  updated=d.Updated
 }catch(e){locationMessage(e.message+' 请重新查找或刷新历史。');loc.selected.clear()}
 finally{loc.saving=false;locationControls()}
 if(!updated)return;
 $('locatePane').close();$('histStatus').value='';$('histFilter').value='';
 const generation=hist.generation+1;
 await loadHistory(true);
 if(generation===hist.generation)histNotice('已更新 '+updated+' 条路径。'+$('histMessage').textContent);
 await api('status')
};
