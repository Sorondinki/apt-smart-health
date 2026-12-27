'use strict';
const key=document.getElementById('setup-key');
const copy=document.getElementById('copy-key');
if(key&&copy)copy.addEventListener('click',async()=>{
 const status=document.getElementById('copy-status');
 try{await navigator.clipboard.writeText(key.value);status.textContent='Copied. Paste directly into Google Authenticator.'}
 catch{key.focus();key.select();key.setSelectionRange(0,key.value.length);status.textContent='Select Copy from your device menu.'}
});
