document.addEventListener('DOMContentLoaded',()=>{
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const api=async(u,o={})=>{const r=await fetch(u,{headers:{'Content-Type':'application/json'},...o});let d={};try{d=await r.json()}catch(e){}if(!r.ok)throw Error(d.error||'ارتباط با سرور برقرار نشد');return d};
const msg=(f,t,err=false)=>{const x=f.querySelector('.msg');if(x){x.textContent=t;x.className='msg '+(err?'error':'success')}};
const show=id=>{$$('main .p').forEach(s=>s.hidden=s.id!==id);$$('nav button[data-t]').forEach(b=>b.setAttribute('aria-current',String(b.dataset.t===id)));if(id==='gd')guides()};
$$('nav button[data-t]').forEach(b=>b.addEventListener('click',()=>show(b.dataset.t)));
const data=f=>Object.fromEntries(new FormData(f).entries());
const bind=(id,url,make,ok)=>{const f=$(id);if(!f)return;f.addEventListener('submit',async e=>{e.preventDefault();const b=f.querySelector('[type=submit]');if(b)b.disabled=true;msg(f,'در حال ارسال…');try{const d=await api(url,{method:'POST',body:JSON.stringify(make(data(f)))});msg(f,ok(d));f.reset()}catch(x){msg(f,x.message,true)}finally{if(b)b.disabled=false}})};
(async()=>{try{const d=await api('/api/meta');const a=$('.aud'),t=$('.fbt');if(a){a.add(new Option('انتخاب کنید',''));d.audiences.forEach(v=>a.add(new Option(v,v)))}if(t){t.add(new Option('انتخاب کنید',''));d.fb_types.forEach(v=>t.add(new Option(v,v)))}}catch(e){console.error(e)}})();
bind('#fr','/api/requests',d=>d,d=>'درخواست ثبت شد. کد پیگیری: '+d.code+' — این کد را نگه دارید.');
bind('#ff','/api/feedback',d=>d,()=>'پیام شما ثبت شد. سپاس از بازخورد شما.');
bind('#fs','/api/survey',d=>({rating:d.rating,comment:d.comment}),()=>'نظر شما ثبت شد. سپاسگزاریم.');
bind('#fa','/api/assistant',d=>({q:d.q}),d=>d.answer+' '+(d.note||''));
const tf=$('#ft');if(tf)tf.addEventListener('submit',async e=>{e.preventDefault();try{const d=await api('/api/track/'+encodeURIComponent($('#t1').value.trim()));msg(tf,'وضعیت: '+d.status+(d.note?' — '+d.note:''))}catch(x){msg(tf,x.message,true)}});
let loaded=false;async function guides(){const c=$('#gl');if(!c||loaded)return;c.textContent='در حال دریافت راهنما…';try{const a=await api('/api/guides');c.replaceChildren();a.forEach(g=>{const x=document.createElement('article'),h=document.createElement('h3'),p=document.createElement('p');x.className='box';h.textContent=g.title;p.textContent=g.body;x.append(h,p);c.append(x)});if(!a.length)c.textContent='راهنمایی ثبت نشده است.';loaded=true}catch(e){c.textContent=e.message}}
show('home');
});