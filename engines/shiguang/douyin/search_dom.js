(word,scroll)=>{
 if(location.hostname!=='www.douyin.com')return {};
 const text=(document.body?.innerText||'').slice(0,4500);
 if(/验证码中间页|安全验证|请完成验证|请拖动滑块|登录后搜索|登录后查看更多|请先登录/.test(document.title+text))return {Gate:true};
 if(decodeURIComponent(location.pathname).replace(/\/$/,'')!=='/search/'+word)return {Other:true};
 const nodes=[...document.querySelectorAll('a[href*="/video/"],a[href*="modal_id="],li[id^="waterfall_item_"],[data-e2e*="search-video"][data-id]')];
 const seen=new Set(),items=[];
 for(const n of nodes){
  const a=n.matches('a')?n:n.querySelector('a[href*="/video/"]');
  const u=a?new URL(a.href,location.href):null;
  if(u&&u.hostname!=='www.douyin.com')continue;
  const id=u?(u.pathname.match(/^\/video\/(\d+)/)?.[1]||u.searchParams.get('modal_id')):(n.id.match(/waterfall_item_(\d+)/)?.[1]||n.dataset.id);
  if(!/^\d{8,22}$/.test(id)||seen.has(id))continue;
  const card=n.closest('li,[data-e2e="search-video-card"],[class*="video-card"]')||n;
  if(!card.getClientRects().length||card.querySelector('a[href*="/note/"]'))continue;
  const img=card.querySelector('img'),title=card.querySelector('[data-e2e="video-desc"],[data-e2e="search-card-desc"]');
  const lines=(card.innerText||'').split('\n').map(x=>x.trim()).filter(Boolean);
  const ts=lines.find(x=>/^(\d+:)?\d{1,2}:\d{2}$/.test(x))||(a?.innerText||'').match(/(?:^|[^0-9:])((?:[0-9]+:)?[0-9]{1,2}:[0-5][0-9])(?=$|[^0-9:])/)?.[1];
  const name=card.querySelector('a[href*="/user/"]')?.innerText||lines.find(x=>x.startsWith('@'))||'';
  const caption=title?.innerText||a?.title||img?.alt||lines.filter(x=>x!==ts&&x!==name&&!/^[\d.]+[万亿wW]?$/.test(x)).sort((a,b)=>b.length-a.length)[0]||'';
  seen.add(id);
  items.push({ID:id,Title:caption.slice(0,150),Author:name.replace(/^@/,'').slice(0,48),Cover:(img?.currentSrc||img?.src||'').slice(0,3000),Seconds:ts?ts.split(':').reduce((v,x)=>v*60+Number(x),0):0});
  if(items.length>=100)break;
 }
 if(scroll){
  let parent=nodes.at(-1)?.parentElement;
  while(parent&&!(parent.scrollHeight>parent.clientHeight+20&&/auto|scroll/.test(getComputedStyle(parent).overflowY)))parent=parent.parentElement;
  (parent||document.scrollingElement)?.scrollBy({top:Math.max(700,(parent?.clientHeight||innerHeight)*1.3),behavior:'smooth'});
 }
 return {Items:items,Empty:/暂无搜索结果|未找到相关|没有搜到|没有相关结果/.test(text)};
}
