'use strict';
const $=id=>document.getElementById(id);let local=null,peer=null,remote=null,busy=false,mode='none';
const controls=['start','mute','camera','hangup','offer','answer','connect','copy'];
const status=t=>{$('status').textContent=t};
function refresh(){
 $('start').disabled=busy||!!local||!$('consent').checked;
 $('mute').disabled=busy||!local;$('camera').disabled=busy||!local;
 $('hangup').disabled=!local&&!peer&&!busy;
 $('offer').disabled=busy||!local||!!peer;
 $('answer').disabled=busy||!local||!!peer;
 $('connect').disabled=busy||!local||mode!=='offer'||!peer||peer.signalingState!=='have-local-offer';
 $('copy').disabled=busy||!$('outgoing').value;
}
function stop(){if(peer){peer.onconnectionstatechange=null;peer.ontrack=null;peer.close();peer=null}if(local){for(const t of local.getTracks())t.stop();local=null}if(remote){for(const t of remote.getTracks())t.stop();remote=null}$('local').srcObject=null;$('remote').srcObject=null;$('incoming').value='';$('outgoing').value='';$('consent').checked=false;$('mute').textContent='Mute microphone';$('camera').textContent='Turn camera off';mode='none';busy=false;status('Session ended. Camera and microphone are off.');refresh()}
async function task(fn){if(busy)return;busy=true;refresh();try{await fn()}catch(e){status('Could not complete: '+(e?.name==='NotAllowedError'?'camera/microphone permission denied.':e?.message||'check your browser and pairing code.'));if(!local)stop();}finally{busy=false;refresh()}}
$('consent').onchange=()=>{if(!$('consent').checked&&local)stop();refresh()};
$('start').onclick=()=>task(async()=>{if(!$('consent').checked)throw Error('Confirm test consent first.');if(!navigator.mediaDevices?.getUserMedia||!window.RTCPeerConnection)throw Error('This requires HTTPS and a compatible browser.');local=await navigator.mediaDevices.getUserMedia({video:true,audio:true});if(!$('consent').checked){stop();return} $('local').srcObject=local;status('Camera and microphone enabled locally. No remote participant connected.');});
function newPeer(){
 if(!local)throw Error('Enable camera and microphone first.');
 if(peer)throw Error('End the current test before starting another.');
 // No external ICE/STUN/TURN discovery. Lab targets local, trusted networking.
 const p=new RTCPeerConnection({iceServers:[],iceTransportPolicy:'all'});peer=p;remote=new MediaStream();
 for(const t of local.getTracks())p.addTrack(t,local);
 p.ontrack=e=>{if(peer!==p)return;remote.addTrack(e.track);$('remote').srcObject=remote};
 p.onconnectionstatechange=()=>{if(peer!==p)return;const s=p.connectionState;
 if(s==='connected')status('Connected: WebRTC connection established. Check both video and audio with your intended test participant.');
 else if(s==='failed')status('Connection failed. End the test and retry on the same trusted network.');
 else if(s==='disconnected')status('Connection interrupted. End the test if it does not recover.');
 else if(s==='connecting')status('Connecting… waiting for actual WebRTC connection.');
 refresh();};
 return p;
}
async function gather(p){if(p.iceGatheringState==='complete')return;await new Promise((resolve,reject)=>{let timer;const done=()=>{clearTimeout(timer);p.removeEventListener('icegatheringstatechange',check);resolve()};const check=()=>{if(p.iceGatheringState==='complete')done()};timer=setTimeout(()=>{p.removeEventListener('icegatheringstatechange',check);reject(Error('ICE gathering timed out; reset and try again.'));},10000);p.addEventListener('icegatheringstatechange',check);check()})}
const encode=d=>btoa(JSON.stringify({type:d.type,sdp:d.sdp}));
function read(type){const s=$('incoming').value.trim();if(!s||s.length>150000)throw Error('Pairing code is missing or too large.');let raw;try{raw=JSON.parse(atob(s));}catch{throw Error('Pairing code is invalid.')}if(raw?.type!==type||typeof raw?.sdp!=='string'||raw.sdp.length>100000||!raw.sdp.startsWith('v=0'))throw Error('Expected a valid '+type+' pairing code.');return {type:raw.type,sdp:raw.sdp};}
$('offer').onclick=()=>task(async()=>{const p=newPeer();mode='offer';await p.setLocalDescription(await p.createOffer());await gather(p);if(peer!==p)return;$('outgoing').value=encode(p.localDescription);status('Offer ready. Share this code only with browser B.');});
$('answer').onclick=()=>task(async()=>{const offer=read('offer'),p=newPeer();mode='answer';await p.setRemoteDescription(offer);await p.setLocalDescription(await p.createAnswer());await gather(p);if(peer!==p)return;$('outgoing').value=encode(p.localDescription);$('incoming').value='';status('Answer ready. Give this code to browser A.');});
$('connect').onclick=()=>task(async()=>{const a=read('answer');if(!peer||mode!=='offer'||peer.signalingState!=='have-local-offer')throw Error('Create an offer first.');await peer.setRemoteDescription(a);$('incoming').value='';$('outgoing').value='';status('Answer accepted. Waiting for the WebRTC connection.');});
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText($('outgoing').value);status('Code copied. Share only with the intended test participant.')}catch{$('outgoing').focus();$('outgoing').select();status('Select and copy the code manually.')}};
$('mute').onclick=()=>{if(!local)return;const tracks=local.getAudioTracks();if(!tracks.length)return;const v=!tracks[0].enabled;tracks.forEach(t=>{t.enabled=v});$('mute').textContent=v?'Mute microphone':'Unmute microphone';};
$('camera').onclick=()=>{if(!local)return;const tracks=local.getVideoTracks();if(!tracks.length)return;const v=!tracks[0].enabled;tracks.forEach(t=>{t.enabled=v});$('camera').textContent=v?'Turn camera off':'Turn camera on';};
$('hangup').onclick=stop;window.addEventListener('pagehide',stop);refresh();
