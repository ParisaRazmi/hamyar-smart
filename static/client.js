document.addEventListener('DOMContentLoaded',()=>{
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const api=async(u,o={})=>{const r=await fetch(u,{headers:{'Content-Type':'application/json'},...o});let d={};try{d=await r.json()}catch(e){}if(!r.ok)throw Error(d.error||'ارتباط با سرور برقرار نشد');return d};
const msg=(f,t,err=false)=>{const x=f.querySelector('.msg');if(x){x.textContent=t;x.className='msg '+(err?'error':'success')}};
const msgWithCode=(f,prefix,code,suffix='')=>{const x=f.querySelector('.msg');if(!x)return;x.replaceChildren();x.className='msg success reference-result';x.append(document.createTextNode(prefix+' '));const strong=document.createElement('strong');strong.className='reference-code';strong.dir='ltr';strong.textContent=code;x.append(strong);if(suffix)x.append(document.createTextNode(' '+suffix));};
const show=id=>{$$('main .p').forEach(s=>s.hidden=s.id!==id);$$('nav button[data-t]').forEach(b=>b.setAttribute('aria-current',String(b.dataset.t===id)));if(id==='gd')guides()};
$$('nav button[data-t]').forEach(b=>b.addEventListener('click',()=>show(b.dataset.t)));
const data=f=>Object.fromEntries(new FormData(f).entries());
const bind=(id,url,make,ok)=>{const f=$(id);if(!f)return;f.addEventListener('submit',async e=>{e.preventDefault();const b=f.querySelector('[type=submit]');if(b)b.disabled=true;msg(f,'در حال ارسال…');try{const d=await api(url,{method:'POST',body:JSON.stringify(make(data(f)))});msg(f,ok(d));f.reset()}catch(x){msg(f,x.message,true)}finally{if(b)b.disabled=false}})};
(async()=>{try{const d=await api('/api/meta');const a=$('.aud'),t=$('.fbt');if(a){a.add(new Option('انتخاب کنید',''));d.audiences.forEach(v=>a.add(new Option(v,v)))}if(t){t.add(new Option('انتخاب کنید',''));d.fb_types.forEach(v=>t.add(new Option(v,v)))}}catch(e){console.error(e)}})();
// ضبط و ارسال اختیاری پیام صوتی برای مراجعه‌کننده
let recordedAudio=null, recorder=null, recorderStream=null, recorderChunks=[], recordTimer=null;
const recordBox=$('#fr .record-box'), startRec=recordBox?.querySelector('.record-start'), stopRec=recordBox?.querySelector('.record-stop'), deleteRec=recordBox?.querySelector('.record-delete'), preview=recordBox?.querySelector('.record-preview'), recStatus=recordBox?.querySelector('.record-status');
const reqConfirm=recordBox?.querySelector('.audio-confirm'), reqCheck=recordBox?.querySelector('.audio-confirm-check');
startRec?.addEventListener('click',async()=>{
  try{
    if(!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw Error('ضبط صدا در این مرورگر پشتیبانی نمی‌شود.');
    if(recordedAudio){recordedAudio=null;preview.pause();preview.removeAttribute('src');preview.hidden=true;deleteRec.disabled=true;if(reqConfirm)reqConfirm.hidden=true;if(reqCheck)reqCheck.checked=false;}
    recorderStream=await navigator.mediaDevices.getUserMedia({audio:true});
    const types=['audio/mp4','audio/webm;codecs=opus','audio/webm','audio/ogg'];
    const mime=types.find(t=>MediaRecorder.isTypeSupported(t));
    recorder=new MediaRecorder(recorderStream,mime?{mimeType:mime}:{});
    recorderChunks=[];
    recorder.ondataavailable=e=>{if(e.data.size)recorderChunks.push(e.data)};
    recorder.onstop=()=>{
      recordedAudio=new Blob(recorderChunks,{type:recorder.mimeType||'audio/webm'});
      preview.src=URL.createObjectURL(recordedAudio);preview.hidden=false;
      if(reqConfirm)reqConfirm.hidden=false;if(reqCheck)reqCheck.checked=false;
      recStatus.textContent='صدای شما ضبط شد. می‌توانید گوش کنید، حذف کنید یا با ضبط دوباره جایگزین کنید.';deleteRec.disabled=false;
      recorderStream?.getTracks().forEach(t=>t.stop());recorderStream=null;
    };
    recorder.start();startRec.disabled=true;stopRec.disabled=false;
    recStatus.textContent='در حال ضبط… برای پایان، دکمه پایان ضبط را بزنید.';
    recordTimer=setTimeout(()=>{if(recorder?.state==='recording')recorder.stop();startRec.disabled=false;stopRec.disabled=true},90000);
  }catch(e){recStatus.textContent=e.message||'دسترسی به میکروفون ممکن نشد.';startRec.disabled=false}
});
stopRec?.addEventListener('click',()=>{
  clearTimeout(recordTimer);
  if(recorder?.state==='recording')recorder.stop();
  startRec.disabled=false;stopRec.disabled=true;
});
deleteRec?.addEventListener('click',()=>{
  recordedAudio=null;
  if(preview){preview.pause();preview.removeAttribute('src');preview.hidden=true}
  if(reqConfirm)reqConfirm.hidden=true;if(reqCheck)reqCheck.checked=false;
  deleteRec.disabled=true;
  recStatus.textContent='صدای ضبط‌شده حذف شد. می‌توانید دوباره ضبط کنید.';
});
const requestForm=$('#fr');
requestForm?.addEventListener('submit',async e=>{
  e.preventDefault();const button=requestForm.querySelector('[type=submit]');button.disabled=true;msg(requestForm,'در حال ثبت درخواست…');
  try{
    if(recordedAudio&&(!reqCheck||!reqCheck.checked))throw Error('لطفاً ابتدا صدای ضبط‌شده را گوش کنید و گزینه تأیید ارسال را علامت بزنید.');
    const requestData=data(requestForm);if(recordedAudio&&!requestData.message.trim())requestData.message='پیام صوتی مراجعه‌کننده (بدون متن تایپ‌شده)';const d=await api('/api/requests',{method:'POST',body:JSON.stringify(requestData)});
    if(recordedAudio){
      const fd=new FormData();fd.append('audio',recordedAudio,'voice-message');fd.append('audio_token',d.audio_token);
      const response=await fetch('/api/requests/'+encodeURIComponent(d.code)+'/audio',{method:'POST',body:fd});
      let result={};try{result=await response.json()}catch(e){}
      if(!response.ok)throw Error(result.error||'درخواست ثبت شد اما بارگذاری صدا انجام نشد. کد پیگیری: '+d.code);
    }
    msgWithCode(requestForm,'درخواست ثبت شد. کد پیگیری شما:',d.code,recordedAudio?'پیام صوتی شما نیز ارسال شد.':'این کد را برای پیگیری و حذف ویس نگه دارید.');
    if(recordedAudio) window.alert('ویس شما با موفقیت ارسال شد.\nکد پیگیری: '+d.code+'\nبرای حذف ویس، همین کد کافی است.');
    requestForm.reset();recordedAudio=null;if(deleteRec)deleteRec.disabled=true;if(reqConfirm)reqConfirm.hidden=true;if(reqCheck)reqCheck.checked=false;
    if(preview){preview.pause();preview.removeAttribute('src');preview.hidden=true}
    if(recStatus)recStatus.textContent='حداکثر زمان ضبط: ۹۰ ثانیه؛ پیش از ارسال می‌توانید صدا را گوش کنید.';
  }catch(x){msg(requestForm,x.message,true)}finally{button.disabled=false}
});
// ضبط صدای پیشنهاد، انتقاد یا شکایت
let feedbackAudio=null, feedbackRecorder=null, feedbackStream=null, feedbackChunks=[], feedbackTimer=null;
const fbBox=$('[data-audio-box="feedback"]'), fbStart=fbBox?.querySelector('.record-start'), fbStop=fbBox?.querySelector('.record-stop'), fbDelete=fbBox?.querySelector('.record-delete'), fbPreview=fbBox?.querySelector('.record-preview'), fbStatus=fbBox?.querySelector('.record-status');
const fbConfirm=fbBox?.querySelector('.audio-confirm'), fbCheck=fbBox?.querySelector('.audio-confirm-check');
fbStart?.addEventListener('click',async()=>{
  try{
    if(!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw Error('ضبط صدا در این مرورگر پشتیبانی نمی‌شود.');
    if(feedbackAudio){feedbackAudio=null;fbPreview.pause();fbPreview.removeAttribute('src');fbPreview.hidden=true;fbDelete.disabled=true;if(fbConfirm)fbConfirm.hidden=true;if(fbCheck)fbCheck.checked=false;}
    feedbackStream=await navigator.mediaDevices.getUserMedia({audio:true});
    const types=['audio/mp4','audio/webm;codecs=opus','audio/webm','audio/ogg'];
    const mime=types.find(t=>MediaRecorder.isTypeSupported(t));
    feedbackRecorder=new MediaRecorder(feedbackStream,mime?{mimeType:mime}:{});
    feedbackChunks=[];
    feedbackRecorder.ondataavailable=e=>{if(e.data.size)feedbackChunks.push(e.data)};
    feedbackRecorder.onstop=()=>{
      feedbackAudio=new Blob(feedbackChunks,{type:feedbackRecorder.mimeType||'audio/webm'});
      fbPreview.src=URL.createObjectURL(feedbackAudio);fbPreview.hidden=false;
      if(fbConfirm)fbConfirm.hidden=false;if(fbCheck)fbCheck.checked=false;
      fbStatus.textContent='صدای شما ضبط شد. می‌توانید گوش کنید، حذف کنید یا با ضبط دوباره جایگزین کنید.';fbDelete.disabled=false;
      feedbackStream?.getTracks().forEach(t=>t.stop());feedbackStream=null;
    };
    feedbackRecorder.start();fbStart.disabled=true;fbStop.disabled=false;
    fbStatus.textContent='در حال ضبط… برای پایان، دکمه پایان ضبط را بزنید.';
    feedbackTimer=setTimeout(()=>{if(feedbackRecorder?.state==='recording')feedbackRecorder.stop();fbStart.disabled=false;fbStop.disabled=true},90000);
  }catch(e){fbStatus.textContent=e.message||'دسترسی به میکروفون ممکن نشد.';fbStart.disabled=false}
});
fbStop?.addEventListener('click',()=>{
  clearTimeout(feedbackTimer);
  if(feedbackRecorder?.state==='recording')feedbackRecorder.stop();
  fbStart.disabled=false;fbStop.disabled=true;
});
fbDelete?.addEventListener('click',()=>{
  feedbackAudio=null;
  if(fbPreview){fbPreview.pause();fbPreview.removeAttribute('src');fbPreview.hidden=true}
  if(fbConfirm)fbConfirm.hidden=true;if(fbCheck)fbCheck.checked=false;
  fbDelete.disabled=true;
  fbStatus.textContent='صدای ضبط‌شده حذف شد. می‌توانید دوباره ضبط کنید.';
});
const feedbackForm=$('#ff');
feedbackForm?.addEventListener('submit',async e=>{
  e.preventDefault();const button=feedbackForm.querySelector('[type=submit]');button.disabled=true;sayFeedback('در حال ارسال پیام…');
  try{
    if(feedbackAudio&&(!fbCheck||!fbCheck.checked))throw Error('لطفاً ابتدا صدای ضبط‌شده را گوش کنید و گزینه تأیید ارسال را علامت بزنید.');
    const payload=data(feedbackForm);
    if(!payload.message.trim()&&!feedbackAudio)throw Error('متن پیام یا صدای ضبط‌شده را وارد کنید.');
    if(!payload.message.trim())payload.message='پیام صوتی مراجعه‌کننده (بدون متن تایپ‌شده)';
    const result=await api('/api/feedback',{method:'POST',body:JSON.stringify(payload)});
    if(feedbackAudio){
      const fd=new FormData();fd.append('audio',feedbackAudio,'voice-message');fd.append('audio_token',result.audio_token);fd.append('feedback_id',result.feedback_id);
      const response=await fetch('/api/feedback/audio',{method:'POST',body:fd});let uploaded={};try{uploaded=await response.json()}catch(e){}
      if(!response.ok)throw Error(uploaded.error||'پیام ثبت شد اما بارگذاری صدا انجام نشد.');
    }
    if(feedbackAudio) window.alert('ویس شما با موفقیت ارسال شد.\nکد پیام: '+result.feedback_id+'\nبرای حذف ویس، همین کد کافی است.');
    msgWithCode(feedbackForm,'پیام شما ثبت شد. کد مرجع:',result.feedback_id,feedbackAudio?'صدای شما نیز ارسال شد.':'سپاس از بازخورد شما.');
    feedbackForm.reset();feedbackAudio=null;if(fbDelete)fbDelete.disabled=true;if(fbConfirm)fbConfirm.hidden=true;if(fbCheck)fbCheck.checked=false;
    if(fbPreview){fbPreview.pause();fbPreview.removeAttribute('src');fbPreview.hidden=true}
    if(fbStatus)fbStatus.textContent='حداکثر زمان ضبط: ۹۰ ثانیه؛ پیش از ارسال می‌توانید صدا را گوش کنید.';
  }catch(x){sayFeedback(x.message,true)}finally{button.disabled=false}
});
const audioDeleteForm=$('#fad');
audioDeleteForm?.addEventListener('submit',async e=>{
  e.preventDefault();
  const button=audioDeleteForm.querySelector('[type=submit]');
  if(!window.confirm('آیا مطمئن هستید؟ فایل صوتی از فضای ذخیره‌سازی حذف می‌شود و این کار برگشت‌پذیر نیست.'))return;
  button.disabled=true;msg(audioDeleteForm,'در حال حذف فایل صوتی…');
  try{
    const d=data(audioDeleteForm);
    const result=await api('/api/audio/delete',{method:'POST',body:JSON.stringify(d)});
    msg(audioDeleteForm,result.message||'فایل صوتی حذف شد.');
    audioDeleteForm.reset();
  }catch(x){msg(audioDeleteForm,x.message,true)}
  finally{button.disabled=false}
});
function sayFeedback(t,bad=false){const x=feedbackForm?.querySelector('.msg');if(x){x.textContent=t;x.className='msg '+(bad?'error':'success')}}
bind('#fs','/api/survey',d=>({rating:d.rating,comment:d.comment}),()=>'نظر شما ثبت شد. سپاسگزاریم.');
bind('#fa','/api/assistant',d=>({q:d.q}),d=>d.answer+' '+(d.note||''));
const tf=$('#ft'), trackingDetails=$('#tracking-details');if(tf)tf.addEventListener('submit',async e=>{e.preventDefault();if(trackingDetails){trackingDetails.hidden=true;trackingDetails.replaceChildren()}try{const code=$('#t1').value.trim();if(!code)throw Error('کد پیگیری را وارد کنید.');const d=await api('/api/track/'+encodeURIComponent(code));msg(tf,'وضعیت: '+d.status+(d.note?' — '+d.note:''));if(trackingDetails){trackingDetails.hidden=false;const add=(tag,label,value)=>{if(!value)return;const p=document.createElement(tag);if(label){const b=document.createElement('b');b.textContent=label+' ';p.append(b)}p.append(document.createTextNode(value));trackingDetails.append(p)};const title=document.createElement('h3');title.textContent=d.kind==='feedback'?'جزئیات پیشنهاد یا شکایت شما':'جزئیات درخواست شما';trackingDetails.append(title);add('p','کد مرجع:',d.code);add('p',d.kind==='feedback'?'نوع پیام:':'موضوع:',d.subject);add('p','متن پیام ثبت‌شده:',d.message);add('p','تاریخ ثبت:',d.created);if(d.has_audio){const heading=document.createElement('p'),strong=document.createElement('b');strong.textContent='پیام صوتی شما';heading.append(strong);trackingDetails.append(heading);const audio=document.createElement('audio');audio.controls=true;audio.preload='none';audio.src='/api/track/'+encodeURIComponent(d.code)+'/audio';audio.style.width='100%';trackingDetails.append(audio);const note=document.createElement('small');note.textContent='پخش این فایل توسط خود شما، به معنی شنیده‌شدن توسط کارشناس نیست و امکان حذف ویس را نمی‌بندد.';trackingDetails.append(note)}else{add('p','پیام صوتی:','برای این درخواست فایل صوتی ثبت نشده است.')}}}catch(x){msg(tf,x.message,true)}});
let loaded=false;async function guides(){const c=$('#gl');if(!c||loaded)return;c.textContent='در حال دریافت راهنما…';try{const a=await api('/api/guides');c.replaceChildren();a.forEach(g=>{const x=document.createElement('article'),h=document.createElement('h3'),p=document.createElement('p');x.className='box';h.textContent=g.title;p.textContent=g.body;x.append(h,p);c.append(x)});if(!a.length)c.textContent='راهنمایی ثبت نشده است.';loaded=true}catch(e){c.textContent=e.message}}

// تبدیل گفتار فارسی به متن با ضبط امن در مرورگر و پردازش سمت سرور
$$('[data-voice-for]').forEach(button=>{
  let recording=false, stream=null, audioContext=null, source=null, processor=null;
  let chunks=[], timer=null;
  const target=document.getElementById(button.dataset.voiceFor);
  const form=button.closest('form');
  if(!target||!form)return;
  const setStatus=(text,bad=false)=>msg(form,text,bad);
  const stopTracks=()=>{
    try{processor?.disconnect();source?.disconnect()}catch(e){}
    stream?.getTracks().forEach(track=>track.stop());
    stream=null;processor=null;source=null;
    if(audioContext){audioContext.close().catch(()=>{});audioContext=null;}
  };
  const encodeWav=(input,inputRate)=>{
    const rate=16000, ratio=inputRate/rate;
    const length=Math.floor(input.length/ratio);
    const samples=new Float32Array(length);
    for(let i=0;i<length;i++){
      const pos=i*ratio, index=Math.floor(pos), next=Math.min(index+1,input.length-1);
      const fraction=pos-index;
      samples[i]=input[index]*(1-fraction)+input[next]*fraction;
    }
    const buffer=new ArrayBuffer(44+samples.length*2), view=new DataView(buffer);
    const write=(offset,value)=>{for(let i=0;i<value.length;i++)view.setUint8(offset+i,value.charCodeAt(i));};
    write(0,'RIFF');view.setUint32(4,36+samples.length*2,true);write(8,'WAVE');
    write(12,'fmt ');view.setUint32(16,16,true);view.setUint16(20,1,true);
    view.setUint16(22,1,true);view.setUint32(24,rate,true);view.setUint32(28,rate*2,true);
    view.setUint16(32,2,true);view.setUint16(34,16,true);write(36,'data');
    view.setUint32(40,samples.length*2,true);
    for(let i=0;i<samples.length;i++){
      const value=Math.max(-1,Math.min(1,samples[i]));
      view.setInt16(44+i*2,value<0?value*0x8000:value*0x7fff,true);
    }
    return new Blob([buffer],{type:'audio/wav'});
  };
  const finish=async()=>{
    if(!recording)return;
    recording=false;clearTimeout(timer);
    button.disabled=true;button.textContent='در حال تبدیل گفتار…';
    const rate=audioContext?.sampleRate||48000;
    stopTracks();
    try{
      const total=chunks.reduce((sum,item)=>sum+item.length,0);
      if(total<1600)throw Error('صدای کافی دریافت نشد؛ دوباره صحبت کنید.');
      const merged=new Float32Array(total);let offset=0;
      chunks.forEach(item=>{merged.set(item,offset);offset+=item.length;});
      chunks=[];
      const wav=encodeWav(merged,rate);
      if(wav.size>8*1024*1024)throw Error('حجم صدای ضبط‌شده بیش از حد مجاز است.');
      setStatus('صدای شما دریافت شد؛ در حال تبدیل به متن فارسی…');
      const response=await fetch('/api/speech/transcribe',{
        method:'POST',headers:{'Content-Type':'audio/wav','Accept':'application/json'},
        credentials:'same-origin',body:wav
      });
      let result={};try{result=await response.json()}catch(e){}
      if(!response.ok)throw Error(result.error||'تبدیل گفتار به متن انجام نشد.');
      const transcript=(result.text||'').trim();
      if(!transcript)throw Error('متنی از صدای شما تشخیص داده نشد؛ کمی آهسته‌تر و نزدیک‌تر به میکروفن صحبت کنید.');
      const existing=target.value.trim();
      target.value=existing?existing+' '+transcript:transcript;
      target.dispatchEvent(new Event('input',{bubbles:true}));
      target.focus();
      setStatus('متن فارسی وارد شد. آن را بررسی و در صورت نیاز اصلاح کنید.');
    }catch(error){setStatus(error.message||'تبدیل گفتار انجام نشد؛ دوباره تلاش کنید.',true);}
    finally{button.disabled=false;button.textContent='🎙 شروع گفتار فارسی';}
  };
  button.addEventListener('click',async()=>{
    if(recording){await finish();return;}
    if(!navigator.mediaDevices?.getUserMedia||!(window.AudioContext||window.webkitAudioContext)){
      setStatus('این مرورگر امکان دسترسی به میکروفن را فراهم نمی‌کند. از مرورگر به‌روز و اتصال امن سایت استفاده کنید.',true);return;
    }
    try{
      chunks=[];
      stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
      const AudioContextClass=window.AudioContext||window.webkitAudioContext;
      audioContext=new AudioContextClass();
      await audioContext.resume();
      source=audioContext.createMediaStreamSource(stream);
      processor=audioContext.createScriptProcessor(4096,1,1);
      const silent=audioContext.createGain();silent.gain.value=0;
      processor.onaudioprocess=event=>{
        if(recording)chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);processor.connect(silent);silent.connect(audioContext.destination);
      recording=true;button.textContent='⏹ پایان ضبط و تبدیل متن';
      setStatus('در حال ضبط؛ فارسی صحبت کنید. برای پایان، همین دکمه را بزنید.');
      timer=setTimeout(finish,45000);
    }catch(error){
      stopTracks();
      setStatus(error.name==='NotAllowedError'?'اجازه استفاده از میکروفن داده نشد؛ مجوز میکروفن Safari را فعال کنید.':'میکروفن شروع نشد. اتصال امن سایت و مجوز میکروفن را بررسی کنید.',true);
      button.textContent='🎙 شروع گفتار فارسی';button.disabled=false;
    }
  });
});
show('home');
});