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
   const circle=source?.querySelector('.primary-marker');
   zoomButton.hidden=!presenting;zoomButton.disabled=!circle;zoomButton.setAttribute('aria-pressed',String(zoomed&&!!circle));
   if(!presenting||!zoomed||!circle)return;
   if(!box.querySelector('svg')){
    const w=source.viewBox.baseVal.width,h=source.viewBox.baseVal.height;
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
   fontControl.hidden=!value;notice.hidden=!value;toggle.hidden=value;jump.parentElement.hidden=value;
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
    requestAnimationFrame(layoutLecture);
   });
   zoomButton.addEventListener('click',()=>{zoomed=!zoomed;showZoom();requestAnimationFrame(layoutLecture);});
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
 const modes=new Map(),histories=new Map();
 const drawingError='그림이 너무 많거나 형식이 잘못되었습니다. 그림을 줄여 다시 시도해 주세요. 현재 입력은 유지됩니다.';
 const bytes=value=>new TextEncoder().encode(value).length;
 let gesture=null;
 function cancelGesture(){
  if(!gesture)return;
  const old=gesture;gesture=null;
  if(old.stage.hasPointerCapture(old.id))old.stage.releasePointerCapture(old.id);
  paint(old.card,old.step);
 }
 window.addEventListener('pointerdown',e=>{if(e.pointerType==='touch'&&!e.isPrimary)cancelGesture();},{passive:true});
 function savePayload(){return {title:title.value,revision:data.revision,steps:data.steps.map(s=>({id:s.id,heading:s.heading,caption:s.caption,marker:s.marker,drawings:s.drawings||[]}))};}
 function withinBudget(step,marks){
  const rows=data.steps.map(s=>s.id===step.id?marks:(s.drawings||[]));
  if(marks.length>24||bytes(JSON.stringify(rows))>48*1024)return false;
  const payload=savePayload();payload.steps.find(s=>s.id===step.id).drawings=marks;
  return bytes(JSON.stringify(payload))<=128*1024;
 }
 function commitDrawings(card,step,marks){
  if(busy)return;
  if(!withinBudget(step,marks)){say(drawingError);paint(card,step);return;}
  const history=histories.get(step.id)||[];
  history.push(structuredClone(step.drawings||[]));if(history.length>25)history.shift();histories.set(step.id,history);
  step.drawings=marks;paint(card,step);changed();
 }
 // Iterative RDP retains endpoints and sharp check corners, never truncates.
 function simplify(points){
  const keep=new Set([0,points.length-1]),ranges=[[0,points.length-1]];
  while(ranges.length){
   const [a,b]=ranges.pop(),start=points[a],end=points[b],dx=end[0]-start[0],dy=end[1]-start[1],den=dx*dx+dy*dy;
   let furthest=-1,maximum=.0015*.0015;
   for(let i=a+1;i<b;i++){
    const p=points[i],t=den?clamp(((p[0]-start[0])*dx+(p[1]-start[1])*dy)/den):0;
    const d=(p[0]-start[0]-t*dx)**2+(p[1]-start[1]-t*dy)**2;
    if(d>maximum){maximum=d;furthest=i;}
   }
   if(furthest>=0){keep.add(furthest);ranges.push([a,furthest],[furthest,b]);}
  }
  return [...keep].sort((a,b)=>a-b).map(i=>points[i]);
 }
 function primitive(svg,shape,step){
  const node=document.createElementNS('http://www.w3.org/2000/svg',shape.kind==='ellipse'?'ellipse':'polyline');
  node.setAttribute('class',shape.kind==='ellipse'?'drawing-ellipse':'drawing-pen');
  const attrs=shape.kind==='ellipse'?{cx:shape.x*step.width,cy:shape.y*step.height,rx:shape.rx*step.width,ry:shape.ry*step.height}:
   {points:shape.points.map(p=>`${p[0]*step.width},${p[1]*step.height}`).join(' ')};
  Object.entries({...attrs,fill:'none',stroke:'#e92323','stroke-width':4,'stroke-linecap':'round','stroke-linejoin':'round','vector-effect':'non-scaling-stroke'}).forEach(([k,v])=>node.setAttribute(k,String(v)));
  svg.append(node);
 }
 function pendingShape(g){
  if(g.mode==='pen')return {kind:'pen',points:g.points};
  const a=g.points[0],b=g.points[g.points.length-1];
  return {kind:'ellipse',x:(a[0]+b[0])/2,y:(a[1]+b[1])/2,rx:Math.abs(a[0]-b[0])/2,ry:Math.abs(a[1]-b[1])/2};
 }
 function say(message){status.textContent=message;}
 function changed(){dirty=true;say('미저장 변경 사항이 있습니다. 저장해 주세요.');}
 function setBusy(value){if(value)cancelGesture();busy=value;root.querySelectorAll('input,textarea,button').forEach(e=>e.disabled=value);
  if(!value)list.querySelectorAll('.edit-step').forEach((card,index)=>{
   card.querySelector('.move-up').disabled=index===0;
   card.querySelector('.move-down').disabled=index===data.steps.length-1;
  });
 }
 function clamp(n){return Math.max(0,Math.min(1,n));}
 function paint(card,step){
  const svg=card.querySelector('svg'); svg.setAttribute('viewBox',`0 0 ${step.width} ${step.height}`);
  const pending=gesture?.step===step&&gesture.mode!=='target'?pendingShape(gesture):null;
  svg.toggleAttribute('hidden',!step.marker&&!step.drawings?.length&&!pending);
  svg.querySelectorAll('.marker-halo,.marker-circle').forEach(c=>{
   c.style.display=step.marker?'':'none';
   if(step.marker){c.setAttribute('cx',String(step.marker.x*step.width));c.setAttribute('cy',String(step.marker.y*step.height));
    c.setAttribute('r',String(step.marker.r*step.width));}
  });
  svg.querySelectorAll('.drawing-ellipse,.drawing-pen').forEach(n=>n.remove());
  (step.drawings||[]).forEach(shape=>primitive(svg,shape,step));
  if(pending)primitive(svg,pending,step);
 }
 function render(){
  cancelGesture();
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
   let suppressClick=false;
   function mode(){return modes.get(step.id)||'target';}
   function syncMode(){
    stage.dataset.drawMode=mode();
    card.querySelectorAll('.drawing-mode').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode())));
   }
   card.querySelectorAll('.drawing-mode').forEach(button=>button.addEventListener('click',()=>{
    if(busy)return;cancelGesture();modes.set(step.id,button.dataset.mode);syncMode();
   }));
   card.querySelector('.drawing-clear').addEventListener('click',()=>{if(busy)return;cancelGesture();commitDrawings(card,step,[]);});
   card.querySelector('.drawing-undo').addEventListener('click',()=>{
    if(busy)return;cancelGesture();const history=histories.get(step.id);
    if(!history?.length){say('되돌릴 그림이 없습니다.');return;}
    const previous=history[history.length-1];if(!withinBudget(step,previous)){say(drawingError);return;}
    step.drawings=history.pop();paint(card,step);changed();
   });
   function point(e){const box=image.getBoundingClientRect();return [clamp((e.clientX-box.left)/box.width),clamp((e.clientY-box.top)/box.height)].map(n=>Math.round(n*100000)/100000);}
   stage.addEventListener('pointerdown',e=>{
    if(busy||mode()==='scroll'||!e.isPrimary||e.button!==0){cancelGesture();return;}
    const box=image.getBoundingClientRect();if(!box.width||!box.height)return;
    cancelGesture();suppressClick=false;
    gesture={id:e.pointerId,stage,card,step,mode:mode(),points:[point(e)],overflow:false,startX:e.clientX,startY:e.clientY,moved:false};
    stage.setPointerCapture(e.pointerId);
   });
   function sample(e){
    const g=gesture;if(!g||g.id!==e.pointerId)return;
    if(Math.hypot(e.clientX-g.startX,e.clientY-g.startY)>5)g.moved=true;
    const p=point(e),last=g.points[g.points.length-1];
    if(p[0]===last[0]&&p[1]===last[1])return;
    if(g.points.length>=2048){g.overflow=true;return;}
    g.points.push(p);
   }
   stage.addEventListener('pointermove',e=>{if(busy)return;if(gesture?.id===e.pointerId){sample(e);paint(card,step);}});
   stage.addEventListener('pointerup',e=>{
    if(busy||!gesture||gesture.id!==e.pointerId)return;
    sample(e);const g=gesture;gesture=null;suppressClick=g.moved||g.mode!=='target';
    if(stage.hasPointerCapture(e.pointerId))stage.releasePointerCapture(e.pointerId);
    if(g.mode==='target'){paint(card,step);return;}
    let shape=pendingShape(g);
    if(g.mode==='pen')shape.points=simplify(g.points);
    if(g.overflow||(shape.kind==='pen'&&shape.points.length>128)){paint(card,step);say(drawingError);return;}
    if(!g.moved||(shape.kind==='ellipse'&&(shape.rx<.001||shape.ry<.001))){paint(card,step);return;}
    // Quantize parametric centers/radii together without rounding outside bounds.
    if(shape.kind==='ellipse'){
     for(const key of ['x','y'])shape[key]=Math.round(shape[key]*100000)/100000;
     for(const key of ['rx','ry'])shape[key]=Math.floor(shape[key]*100000)/100000;
    }
    commitDrawings(card,step,[...(step.drawings||[]),shape]);
   });
   for(const name of ['pointercancel','lostpointercapture'])stage.addEventListener(name,e=>{if(gesture?.id===e.pointerId){suppressClick=true;cancelGesture();}});
   stage.addEventListener('click',event=>{
    if(busy||mode()!=='target'||suppressClick){suppressClick=false;return;}
    const box=image.getBoundingClientRect();if(!box.width||!box.height)return;
    step.marker={x:clamp((event.clientX-box.left)/box.width),y:clamp((event.clientY-box.top)/box.height),r:Number(size.value)/100};
    paint(card,step);changed();
   });
   syncMode();
   stage.addEventListener('keydown',event=>{
    if(busy||mode()!=='target'||!['Enter','ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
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
  const payload=savePayload();
  const body=JSON.stringify(payload);
  if(bytes(body)>128*1024||bytes(JSON.stringify(payload.steps.map(s=>s.drawings)))>48*1024)throw new Error(drawingError);
  const result=await post(root.dataset.saveUrl,body,true);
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
