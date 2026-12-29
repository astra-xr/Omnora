'use strict';
// Categories are presentation hints. Preserve the actual message for diagnosis.
const reasons=[
 ['访问频繁',/HTTP 429|过于频繁|请求频繁|风控|访问频繁|返回 -412/i,'请稍后再试，必要时在下载设置中降低并发数。'],
 ['保存与空间',/空间不足|磁盘可用|写入|缓存路径|创建.*目录|同名文件|文件夹|permission denied|no space left/i,'检查剩余空间和目录写入权限，关闭占用文件的程序。补齐任务需保留原目录。'],
 ['网络连接',/网络|超时|中断|连接失败|HTTP (408|5\d\d)|timeout|deadline exceeded/i,'检查网络，恢复连接后重试。有效的断点会继续使用。'],
 ['访问权限',/HTTP (401|403)|登录|播放权限|付费|加密|访问受限|验证码|验证页面|访客|地区限制/,'请在官网确认该作品能否正常播放。需要登录时先确认账号状态，付费或加密内容不支持。'],
 ['链接与分 P',/短链|分 P|不存在|地址无效|已删除|HTTP (400|404|410)|无效链接/,'核对作品地址与分 P。若链接有误，请修改后重新添加。'],
 ['画质与格式',/匹配.*画质|严格画质|帧率|编码不支持/,'调整画质、编码或严格匹配选项后重新添加。直接重试仍会使用原参数。'],
 ['处理工具',/FFmpeg|转码|合并失败|浏览器|Edge|Chromium/i,'检查所需工具是否可用。转码需要 FFmpeg，网页采集可在浏览器设置中重新检测。'],
 ['附件缺失',/字幕|封面|弹幕|简介|元数据|附件/,'检查作品是否提供该附件。平台未提供时，反复补齐也无法生成。'],
 ['媒体文件',/音视频|播放源|文件不完整|媒体|续传校验|MP4|分轨|资源为空|格式异常/i,'检查源视频能否播放。重试会重新解析来源并校验已有缓存。'],
 ['其他',/.*/,'打开任务详情查看完整提示，核对链接、保存位置和下载设置。']
];
function diagnose(j){
 const msg=j.State==='partial'?(j.Warning||j.Note):j.Note;
 const [name,,tip]=reasons.find(([,test])=>test.test(msg||''));
 return {name,tip}
}
function issueRows(list,paths){
 return list.map(j=>{
  const {name,tip}=diagnose(j);
  const data={作品:j.Title||j.Link,作者:j.Author,来源:j.Link,状态:labels[j.State],分类:name,原因:j.Note||j.Warning,建议:tip,任务号:j.Key};
  if(paths)data.已保存=(j.Files||[]).join('\n');
  return data
 })
}
function retrySummary(d){
 const {Duplicates=0,Changed=0}=d.Retry||{};
 return ['已重新排队 '+d.Added+' 项',Duplicates?'跳过重复 '+Duplicates+' 项':'',Changed?'状态已变化 '+Changed+' 项':''].filter(Boolean).join(' · ')
}
const pickedIssues=new Set();
let issueView=[],issueStamp='',retrying=false;
function issueActions(){
 const n=pickedIssues.size,m=issueView.length,all=$('pickIssues');
 $('issueCount').textContent='已选 '+n+' / '+m+' 项';
 all.checked=m>0&&n===m;all.indeterminate=n>0&&n<m;all.disabled=!m||retrying;
 $('retryPicked').disabled=!n||retrying;
 $('retryPicked').textContent=retrying?'正在提交…':n?'重试所选 ('+n+')':'重试所选';
 $('exportPicked').disabled=!m||retrying;
 $('exportPicked').textContent=n?'导出所选':'导出结果'
}
function issueCard(j){
 const row=el('article','issueRow'),label=el('label'),check=el('input');
 check.type='checkbox';check.value=j.Key;check.checked=pickedIssues.has(j.Key);
 const body=el('div'),head=el('div','issueTitle'),reason=diagnose(j);
 const title=el('b','',j.Title||j.Link);
 head.append(el('span','issueBadge '+j.State,labels[j.State]),title);
 body.append(head,el('small','',[j.Author?'@'+j.Author:'',j.ID||j.Link,'#'+j.Key].filter(Boolean).join(' · ')),
   el('div','issueText',j.Note||j.Warning),el('div','issueTip',reason.name+' · '+reason.tip));
 label.append(check,body);
 const detail=el('button','','详情');detail.onclick=()=>showJob(j.Key);
 row.append(label,detail);return row
}
function refreshIssues(list,force=false){
 const stamp=JSON.stringify(list);
 if(!force&&stamp===issueStamp)return;
 issueStamp=stamp;
 const state=$('issueState').value,category=$('issueReason'),term=$('issueQuery').value.trim();
 const base=list.filter(j=>(!state||j.State===state)&&jobMatches(j,term));
 const counts=new Map();
 for(const j of base){const name=diagnose(j).name;counts.set(name,(counts.get(name)||0)+1)}
 const old=category.value;
 category.replaceChildren(new Option('全部原因 ('+base.length+')',''));
 for(const [name] of reasons)if(counts.has(name)||name===old)category.add(new Option(name+' ('+(counts.get(name)||0)+')',name));
 category.value=old;
 issueView=base.filter(j=>!old||diagnose(j).name===old);
 const visible=new Set(issueView.map(j=>j.Key));
 for(const k of pickedIssues)if(!visible.has(k))pickedIssues.delete(k);
 const box=$('issueList'),scroll=box.scrollTop,focus=box.contains(document.activeElement)?document.activeElement.value:null;
 box.replaceChildren(...issueView.map(issueCard));
 if(!issueView.length)box.append(el('p','issueBlank',list.length?'没有匹配项，试试重置筛选。':'当前没有需要处理的异常任务。'));
 if(focus)box.querySelector('input[value="'+Number(focus)+'"]')?.focus({preventScroll:true});
 box.scrollTop=force?0:scroll;
 issueActions()
}
function filterIssues(){
 $('issueMessage').textContent='';
 refreshIssues(jobs.filter(j=>['partial','failed'].includes(j.State)),true)
}
function setIssueQuery(term,state){
 $('issueQuery').value=term;$('issueState').value=state;$('issueReason').value='';filterIssues()
}
$('issuesBtn').onclick=()=>{
 pickedIssues.clear();$('includePaths').checked=false;
 setIssueQuery($('queueSearch').value,['partial','failed'].includes(filter)?filter:'');
 $('issuesPane').showModal()
};
$('resetIssues').onclick=()=>setIssueQuery('','');
$('issueQuery').oninput=filterIssues;
$('issueState').onchange=$('issueReason').onchange=filterIssues;
$('issueList').onchange=e=>{
 if(e.target.type!=='checkbox')return;
 const key=Number(e.target.value);
 if(e.target.checked)pickedIssues.add(key);else pickedIssues.delete(key);
 issueActions()
};
$('pickIssues').onchange=e=>{
 const checked=e.target.checked;pickedIssues.clear();
 for(const input of $('issueList').querySelectorAll('input')){
  input.checked=checked;if(checked)pickedIssues.add(Number(input.value))
 }
 issueActions()
};
$('retryPicked').onclick=async()=>{
 if(!pickedIssues.size||retrying)return;
 const keys=[...pickedIssues];retrying=true;issueActions();
 $('issuesPane').inert=true;$('issueMessage').textContent='正在核对任务状态…';
 try{
  const d=await api('retrySelected',{Keys:keys});
  if(!d){
   if(!ready)$('issueMessage').textContent='未收到本地程序确认，请先核对队列。';
   return
  }
  $('issueMessage').textContent=retrySummary(d)
 }finally{retrying=false;$('issuesPane').inert=false;issueActions()}
};
$('issuesPane').oncancel=e=>{if(retrying)e.preventDefault()};
$('exportPicked').onclick=()=>{
 const list=issueView.filter(j=>!pickedIssues.size||pickedIssues.has(j.Key));
 exportTable(issueRows(list,$('includePaths').checked),$('issueFormat').value).catch(e=>$('issueMessage').textContent=e.message)
};
$('exportIssues').onclick=()=>exportTable(issueRows(jobs.filter(j=>['failed','partial'].includes(j.State)),true),'csv').catch(e=>toast(e.message));
