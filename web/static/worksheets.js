/* Private worksheet editor. Original images stay on the server; markers are relative. */
(() => {
 'use strict';
 document.querySelectorAll('[data-print]').forEach(b=>b.addEventListener('click',()=>window.print()));
 const shareCopy=document.getElementById('worksheet-share-copy');
 if(shareCopy)shareCopy.addEventListener('click',async()=>{
  const input=document.getElementById('worksheet-share-url'),status=document.getElementById('worksheet-share-status');
  shareCopy.disabled=true;
  try{await navigator.clipboard.writeText(input.value);status.textContent='공유 링크를 복사했습니다.';}
  catch{input.focus();input.select();status.textContent='자동 복사를 사용할 수 없습니다. 선택된 링크를 직접 복사해 주세요.';}
  finally{shareCopy.disabled=false;}
 });
 const viewer=document.querySelector('.worksheet-document');
 const controls=document.getElementById('worksheet-viewer-controls');
 if(viewer&&controls){
  const slides=Array.from(viewer.querySelectorAll('.worksheet-page-step'));
  const prev=document.getElementById('worksheet-step-prev'),next=document.getElementById('worksheet-step-next');
  const position=document.getElementById('worksheet-step-position'),jump=document.getElementById('worksheet-step-jump');
  const toggle=document.getElementById('worksheet-view-all');
  const lectureStart=document.getElementById('worksheet-lecture-start'),fontControl=document.getElementById('worksheet-font-control');
  const fontScale=document.getElementById('worksheet-font-scale'),zoomButton=document.getElementById('worksheet-target-zoom');
  const notice=document.getElementById('worksheet-lecture-notice');
  let presenting=false,zoomed=false,nativeOwned=false,restoreAll=false;
  function layoutLecture(){
   if(!presenting||matchMedia('print').matches)return;
   document.documentElement.style.setProperty('--lecture-controls-height',`${Math.ceil(controls.getBoundingClientRect().height)}px`);
   const slide=slides[current],stage=slide.querySelector('.preview-image'),image=stage.querySelector('img');
   const style=getComputedStyle(slide),width=parseFloat(style.gridTemplateColumns),height=parseFloat(style.gridTemplateRows);
   const ratio=Number(image.getAttribute('width'))/Number(image.getAttribute('height'));
   if(Number.isFinite(ratio)&&ratio>0&&width>0&&height>0)stage.style.width=`${Math.floor(Math.min(width,height*ratio))}px`;
  }
  function showZoom(){
   slides.forEach(slide=>slide.querySelector('.worksheet-zoom').hidden=true);
   const slide=slides[current],source=slide.querySelector('.preview-image svg'),box=slide.querySelector('.worksheet-zoom');
   zoomButton.hidden=!presenting;zoomButton.disabled=!source;zoomButton.setAttribute('aria-pressed',String(zoomed));
   if(!presenting||!zoomed||!source)return;
   if(!box.querySelector('svg')){
    const w=source.viewBox.baseVal.width,h=source.viewBox.baseVal.height,circle=source.querySelector('circle');
    const x=Number(circle.getAttribute('cx')),y=Number(circle.getAttribute('cy')),r=Number(circle.getAttribute('r'));
    const url=new URL(slide.querySelector('.preview-image img').src,location.href);
    if(url.origin!==location.origin||![w,h,x,y,r].every(Number.isFinite)||w<=0||h<=0)return;
    const side=Math.min(w,h,Math.max(r*6,w*.25));
    const svg=source.cloneNode(true);svg.removeAttribute('class');svg.removeAttribute('aria-hidden');
    svg.setAttribute('role','img');svg.setAttribute('aria-label','누를 곳 확대 화면');
    svg.setAttribute('viewBox',`${Math.max(0,Math.min(w-side,x-side/2))} ${Math.max(0,Math.min(h-side,y-side/2))} ${side} ${side}`);
    const image=document.createElementNS('http://www.w3.org/2000/svg','image');
    image.setAttribute('href',url.href);image.setAttribute('width',String(w));image.setAttribute('height',String(h));
    svg.prepend(image);box.append(svg);
   }
   box.hidden=false;
  }
  function setLecture(value){
   presenting=value;document.body.classList.toggle('worksheet-presenting',value);
   lectureStart.textContent=value?'강의 종료':'강의 시작';lectureStart.setAttribute('aria-pressed',String(value));
   fontControl.hidden=!value;notice.hidden=!value;toggle.hidden=value;
   notice.textContent=value?'자동으로 넘어가지 않습니다. ← → 이동 · Esc 종료':'';
   if(value){restoreAll=all;all=false;}else{
    all=restoreAll;zoomed=false;
    slides.forEach(slide=>slide.querySelector('.preview-image').style.removeProperty('width'));
    if(nativeOwned&&document.fullscreenElement===document.documentElement)document.exitFullscreen().catch(()=>{});
    nativeOwned=false;
   }
   show();requestAnimationFrame(layoutLecture);
   if(!value)lectureStart.focus();
  }
  let current=0,all=false,touch=null;
  slides.forEach((slide,index)=>jump.add(new Option(`${index+1}단계`,String(index+1))));
  function show(){
   slides.forEach((slide,index)=>slide.hidden=!all&&index!==current);
   position.textContent=`${current+1} / ${slides.length}`;jump.value=String(current+1);
   prev.disabled=all||current===0;next.disabled=all||current===slides.length-1;jump.disabled=all;
   toggle.textContent=all?'한 단계씩 보기':'전체 보기';toggle.setAttribute('aria-pressed',String(all));
   showZoom();requestAnimationFrame(layoutLecture);
  }
  function go(index){
   const target=Math.max(0,Math.min(slides.length-1,index));
   if(all||target===current)return;
   current=target;show();if(!presenting)viewer.scrollIntoView({block:'start'});
  }
  if(slides.length){
   lectureStart.addEventListener('click',()=>{
    if(presenting){setLecture(false);return;}
    setLecture(true);
    if(document.documentElement.requestFullscreen){
     document.documentElement.requestFullscreen().then(()=>{
      if(presenting)nativeOwned=true;
      else if(document.fullscreenElement===document.documentElement)document.exitFullscreen().catch(()=>{});
     }).catch(()=>{
      if(presenting)notice.textContent='브라우저 전체화면을 사용할 수 없어 창 안의 강의 모드를 사용합니다. Esc 종료';
     });
    }else notice.textContent='브라우저 전체화면 미지원: 창 안의 강의 모드를 사용합니다. Esc 종료';
   });
   document.addEventListener('fullscreenchange',()=>{
    if(nativeOwned&&!document.fullscreenElement){nativeOwned=false;if(presenting)setLecture(false);}
   });
   fontScale.addEventListener('input',()=>{
    const scale=Math.max(.8,Math.min(1.6,Number(fontScale.value)/100));
    document.documentElement.style.setProperty('--lecture-scale',String(scale));
    document.getElementById('worksheet-font-value').textContent=`${Math.round(scale*100)}%`;
   });
   zoomButton.addEventListener('click',()=>{zoomed=!zoomed;showZoom();});
   document.addEventListener('keydown',event=>{
    if(!presenting||event.isComposing||event.altKey||event.ctrlKey||event.metaKey)return;
    if(event.key==='Escape'){event.preventDefault();setLecture(false);return;}
    if(event.target.closest('input,textarea,select,[contenteditable]'))return;
    if(['ArrowRight','PageDown','ArrowLeft','PageUp','Home','End'].includes(event.key)){
     event.preventDefault();
     go(event.key==='Home'?0:event.key==='End'?slides.length-1:current+(['ArrowRight','PageDown'].includes(event.key)?1:-1));
    }
   });
   if(window.ResizeObserver)new ResizeObserver(layoutLecture).observe(controls);
   window.addEventListener('resize',layoutLecture);
   prev.addEventListener('click',()=>go(current-1));next.addEventListener('click',()=>go(current+1));
   jump.addEventListener('change',()=>go(Number(jump.value)-1));
   toggle.addEventListener('click',()=>{all=!all;show();});
   viewer.addEventListener('keydown',event=>{
    if(presenting||all||event.altKey||event.ctrlKey||event.metaKey||event.target.closest('input,textarea,select,button,[contenteditable]'))return;
    if(event.key==='ArrowLeft'||event.key==='ArrowRight'){
     event.preventDefault();go(current+(event.key==='ArrowRight'?1:-1));
    }
   });
   viewer.addEventListener('touchstart',event=>{
    touch=event.touches.length===1?{x:event.touches[0].clientX,y:event.touches[0].clientY}:null;
   },{passive:true});
   viewer.addEventListener('touchend',event=>{
    if(!touch||!event.changedTouches.length)return;
    const dx=event.changedTouches[0].clientX-touch.x,dy=event.changedTouches[0].clientY-touch.y;touch=null;
    if(Math.abs(dx)>=60&&Math.abs(dx)>Math.abs(dy)*1.5)go(current+(dx<0?1:-1));
   },{passive:true});
   viewer.addEventListener('touchcancel',()=>{touch=null;},{passive:true});
   show();controls.hidden=false;viewer.dataset.paged='true';
  }
 }
 const root=document.getElementById('worksheet-editor'); if(!root)return;
 let data=JSON.parse(document.getElementById('worksheet-data').textContent), dirty=false, busy=false;
 const list=document.getElementById('worksheet-steps'), status=document.getElementById('worksheet-status');
 const template=document.getElementById('worksheet-step-template');
 const title=document.getElementById('edit-title'), files=document.getElementById('screenshots');
 const csrf=root.querySelector('[name=csrfmiddlewaretoken]').value;
 // Transient per-step/source attempts survive DOM renders, never page storage.
 const rewriteAttempts=new Map();
 function say(message){status.textContent=message;}
 function changed(){dirty=true;say('미저장 변경 사항이 있습니다. 저장해 주세요.');}
 function setBusy(value){busy=value;root.querySelectorAll('input,textarea,button').forEach(e=>e.disabled=value);
  if(!value)list.querySelectorAll('.edit-step').forEach((card,index)=>{
   card.querySelector('.move-up').disabled=index===0;
   card.querySelector('.move-down').disabled=index===data.steps.length-1;
  });
 }
 function clamp(n){return Math.max(0,Math.min(1,n));}
 function paint(card,step){
  const svg=card.querySelector('svg'); svg.setAttribute('viewBox',`0 0 ${step.width} ${step.height}`);
  svg.toggleAttribute('hidden',!step.marker);
  if(step.marker)svg.querySelectorAll('circle').forEach(c=>{
   c.setAttribute('cx',String(step.marker.x*step.width));c.setAttribute('cy',String(step.marker.y*step.height));
   c.setAttribute('r',String(step.marker.r*step.width));
  });
 }
 function render(){
  list.replaceChildren();
  data.steps.forEach((step,index)=>{
   const card=template.content.firstElementChild.cloneNode(true);card.dataset.stepId=step.id;
   card.querySelector('.step-number').textContent=`${index+1}단계`;
   const image=card.querySelector('img'), url=new URL(step.image_url,location.href);
   if(url.origin!==location.origin)throw new Error('이미지 경로 오류');
   image.src=url.href;image.width=step.width;image.height=step.height;
   image.alt=`${index+1}단계 화면 캡처`;
   const heading=card.querySelector('.step-heading'),caption=card.querySelector('.step-caption');
   heading.value=step.heading;caption.value=step.caption;
   heading.addEventListener('input',()=>{if(busy)return;step.heading=heading.value;changed();});
   caption.addEventListener('input',()=>{if(busy)return;step.caption=caption.value;changed();});
   const aiResult=card.querySelector('.ai-result');
   card.querySelector('.ai-rewrite').addEventListener('click',async()=>{
    if(busy)return;
    if(!caption.value.trim()){say('먼저 다듬을 설명 문장을 입력해 주세요.');caption.focus();return;}
    const attemptKey=JSON.stringify([step.id,caption.value]);
    if(!rewriteAttempts.has(attemptKey))rewriteAttempts.set(attemptKey,crypto.randomUUID());
    setBusy(true);say('입력 문장만 다듬고 있습니다. 이미지와 누를 곳은 바꾸지 않습니다.');
    try{
     const answer=await post(root.dataset.rewriteUrl,JSON.stringify({request_id:rewriteAttempts.get(attemptKey),text:caption.value}),true);
     card.querySelector('.ai-suggestion').textContent=answer.suggestion;aiResult.hidden=false;
     say('AI 제안을 확인한 뒤 적용해 주세요.');
    }catch(e){say(e.message);}finally{setBusy(false);}
   });
   card.querySelector('.ai-apply').addEventListener('click',()=>{
    if(busy)return;caption.value=card.querySelector('.ai-suggestion').textContent;step.caption=caption.value;aiResult.hidden=true;changed();
   });
   const size=card.querySelector('.marker-size');size.value=String((step.marker?.r||.06)*100);
   const stage=card.querySelector('.image-stage');
   stage.addEventListener('click',event=>{
    if(busy)return;const box=image.getBoundingClientRect();if(!box.width||!box.height)return;
    step.marker={x:clamp((event.clientX-box.left)/box.width),y:clamp((event.clientY-box.top)/box.height),r:Number(size.value)/100};
    paint(card,step);changed();
   });
   stage.addEventListener('keydown',event=>{
    if(busy||!['Enter','ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
    event.preventDefault();step.marker ||= {x:.5,y:.5,r:Number(size.value)/100};
    const delta=event.shiftKey ? 0.05 : 0.01;
    if(event.key==='ArrowLeft')step.marker.x=clamp(step.marker.x-delta);
    if(event.key==='ArrowRight')step.marker.x=clamp(step.marker.x+delta);
    if(event.key==='ArrowUp')step.marker.y=clamp(step.marker.y-delta);
    if(event.key==='ArrowDown')step.marker.y=clamp(step.marker.y+delta);
    paint(card,step);changed();
   });
   size.addEventListener('input',()=>{if(busy)return;if(step.marker){step.marker.r=Number(size.value)/100;paint(card,step);changed();}});
   card.querySelector('.clear-marker').addEventListener('click',()=>{if(busy)return;step.marker=null;paint(card,step);changed();});
   function move(offset){if(busy)return;const next=index+offset;if(next<0||next>=data.steps.length)return;
    [data.steps[index],data.steps[next]]=[data.steps[next],data.steps[index]];changed();render();}
   card.querySelector('.move-up').disabled=index===0;
   card.querySelector('.move-down').disabled=index===data.steps.length-1;
   card.querySelector('.move-up').addEventListener('click',()=>move(-1));
   card.querySelector('.move-down').addEventListener('click',()=>move(1));
   card.querySelector('.remove-step').addEventListener('click',()=>{
    if(busy)return;
    if(window.confirm('이 단계를 초안에서 제거할까요? 기존 확정본과 원본 이미지는 유지됩니다.')){
     data.steps.splice(index,1);changed();render();
    }
   });
   paint(card,step);list.append(card);
  });
  setBusy(busy);
 }
 async function post(url,body,json=false){
  const headers={'X-CSRFToken':csrf,'Accept':'application/json'};
  if(json)headers['Content-Type']='application/json';
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),60000);
  try{
   const r=await fetch(url,{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',headers,body,
    signal:controller.signal});
   if(!r.headers.get('content-type')?.includes('application/json'))throw new Error('로그인·연결 상태를 확인해 주세요. 현재 입력은 유지됩니다.');
   const result=await r.json();if(!r.ok)throw new Error(result.error||'저장하지 못했습니다.');return result;
  }finally{clearTimeout(timeout);}
 }
 async function save(){
  data.title=title.value;
  const payload={title:data.title,revision:data.revision,steps:data.steps.map(s=>({id:s.id,heading:s.heading,caption:s.caption,marker:s.marker}))};
  const result=await post(root.dataset.saveUrl,JSON.stringify(payload),true);
  // Carry only the saved source's attempt to the server-normalized caption.
  result.steps.forEach(step=>{
   const source=payload.steps.find(s=>s.id===step.id);if(!source)return;
   const attempt=rewriteAttempts.get(JSON.stringify([source.id,source.caption]));
   if(attempt)rewriteAttempts.set(JSON.stringify([step.id,step.caption]),attempt);
  });
  data=result;dirty=false;render();say('저장했습니다.');
 }
 title.addEventListener('input',()=>{if(busy)return;data.title=title.value;changed();});
 document.getElementById('save-worksheet').addEventListener('click',async()=>{
  if(busy)return;setBusy(true);try{await save();}catch(e){say(e.message);}finally{setBusy(false);}
 });
 document.getElementById('preview-worksheet').addEventListener('click',async()=>{
  if(busy)return;setBusy(true);try{if(dirty)await save();location.assign(root.dataset.previewUrl);}catch(e){say(e.message);}finally{setBusy(false);}
 });
 files.addEventListener('change',async()=>{
  if(busy||!files.files.length)return;
  const filenameOrder=new Intl.Collator('ko',{numeric:true,sensitivity:'base'});
  const selected=Array.from(files.files).sort((a,b)=>filenameOrder.compare(a.name,b.name));setBusy(true);let uploaded=0;
  try{
   if(dirty)await save();
   for(const file of selected){
    if(file.size>8*1024*1024)throw new Error('한 장당 8MB 이하로 올려 주세요.');
    say(`${uploaded+1}/${selected.length} 이미지 업로드 중…`);
    const form=new FormData();form.append('revision',String(data.revision));form.append('image',file);
    data=await post(root.dataset.uploadUrl,form);uploaded++;render();
   }
   say(`${uploaded}장 업로드 완료. 누를 곳을 클릭하고 설명을 입력해 주세요.`);
  }catch(e){say(`${uploaded}장 업로드됨. ${e.message}`);}finally{files.value='';setBusy(false);}
 });
 window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
 render();setBusy(false);root.dataset.ready='true';
})();
