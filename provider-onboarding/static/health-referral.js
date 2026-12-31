(() => {
  'use strict';
  const box = document.getElementById('health-referral-choice');
  if (!box) return;
  const form = box.closest('form'), source=form.elements.referral_source, proof=form.elements.referral_proof;
  const query=document.getElementById('health-referral-query'), message=document.getElementById('health-referral-message'), matches=document.getElementById('health-referral-matches');
  const search=document.getElementById('health-referral-search');
  let serial=0;
  function reset(){
    serial++;proof.value='';matches.replaceChildren();message.textContent='';
    box.hidden=source.value!=='partner';
  }
  source.addEventListener('change',reset);
  query.addEventListener('input',()=>{serial++;proof.value='';matches.replaceChildren();message.textContent='';});
  async function lookup(exact=false){
    if(source.value!=='partner')return;
    const id=++serial;proof.value='';matches.replaceChildren();
    if(query.value.trim().length<3){message.textContent='Enter at least 3 characters.';return;}
    message.textContent='Searching…';search.disabled=true;
    try{
      const r=await fetch('/provider/referral-lookup/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':form.elements.csrfmiddlewaretoken.value},body:JSON.stringify({query:query.value.trim(),...(exact?{mode:'exact_code'}:{})})});
      const data=await r.json();
      if(id!==serial)return;
      if(!r.ok||!Array.isArray(data.matches))throw Error();
      message.textContent=data.matches.length?'Choose your referral partner.':'No matching partner. Search again or choose another source.';
      for(const row of data.matches){
        const b=document.createElement('button');b.type='button';b.className='button secondary';b.textContent=row.alias;b.setAttribute('aria-pressed','false');
        b.addEventListener('click',()=>{for(const el of matches.children)el.setAttribute('aria-pressed','false');b.setAttribute('aria-pressed','true');proof.value=row.selectionProof;message.textContent='Selected: '+row.alias;});matches.append(b);
      }
    }catch{if(id===serial)message.textContent='Referral search unavailable. Retry or choose another source.';}
    finally{search.disabled=false;}
  }
  search.addEventListener('click',()=>lookup());
  query.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();lookup();}});
  form.addEventListener('submit',e=>{if(source.value==='partner'&&!proof.value){e.preventDefault();message.textContent='Choose a listed referral partner before submitting.';query.focus();}});
  // On a validation error, deliberately require selecting again rather than
  // displaying a stale hidden choice without its corresponding public alias.
  reset();
  if(box.dataset.prefill){source.value='partner';box.hidden=false;query.value=box.dataset.prefill;lookup(true);}
})();
