'use strict';
const by=id=>document.getElementById(id), root=by('consult-room'), role=root.dataset.role, clinical=root.dataset.clinical==='true', operations=root.dataset.operations==='true';
const csrf=document.querySelector('[name=csrfmiddlewaretoken]').value;
let pc=null,local=null,cursor=0,started=false,ended=false,peerReady=false,offered=false,pending=[],deferredOffer=null,polling=false;
const state=s=>{by('call-status').textContent=s};
async function send(kind,payload={}){
 const r=await fetch('/consultation/signal/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify({kind,payload})});
 if(!r.ok)throw Error('Signal unavailable. Please request a fresh call if it persists.');
 return r.json();
}
function close(message){ended=true;pc?.close();if(local)local.getTracks().forEach(t=>t.stop());by('local').srcObject=null;by('remote').srcObject=null;for(const id of ['start','mute','camera','audio','end'])by(id).disabled=true;state(message)}
async function flush(){while(pending.length)await pc.addIceCandidate(pending.shift())}
async function completeIce(){
 if(pc.iceGatheringState==='complete')return;
 await new Promise(resolve=>{
  let timer; const finish=()=>{clearTimeout(timer);pc.removeEventListener('icegatheringstatechange',check);resolve()};
  const check=()=>{if(pc.iceGatheringState==='complete')finish()};
  pc.addEventListener('icegatheringstatechange',check);timer=setTimeout(finish,12000);check();
 });
}
async function maybeOffer(){
 if(role!=='doctor'||!started||!peerReady||offered||ended)return;
 offered=true;
 const offer=await pc.createOffer();await pc.setLocalDescription(offer);await completeIce();const desc=pc.localDescription;await send('offer',{type:desc.type,sdp:desc.sdp});
}
async function acceptOffer(p){await pc.setRemoteDescription(p);await flush();const answer=await pc.createAnswer();await pc.setLocalDescription(answer);await completeIce();const desc=pc.localDescription;await send('answer',{type:desc.type,sdp:desc.sdp})}
async function processEvent(e){
 if(e.kind==='ready'){peerReady=true;await maybeOffer();return}
 if(e.kind==='offer'&&role==='patient'){if(started)await acceptOffer(e.payload);else deferredOffer=e.payload;return}
 if(e.kind==='answer'&&role==='doctor'){if(!pc)throw Error('Start your camera first');await pc.setRemoteDescription(e.payload);await flush();return}
 if(e.kind==='ice'){if(pc?.remoteDescription)await pc.addIceCandidate(e.payload);else pending.push(e.payload)}
}
async function poll(){
 if(ended||polling)return;polling=true;
 try{const r=await fetch('/consultation/events/?after='+cursor,{credentials:'same-origin',cache:'no-store'});if(!r.ok){if(r.status===403)close('Room expired. Request a new code.');else state('Connection interrupted; retrying.');return}
 const b=await r.json();if(b.ended){close(operations?'Call ended by a participant.':clinical?'Consultation ended by a participant.':'Rehearsal ended by a participant.');return}
 for(const e of b.events){await processEvent(e);cursor=e.id}
 if(!started)state(b.peer_joined?'Other participant has joined. Start camera and microphone.':'Waiting for other participant to join.');
 }catch(e){if(!ended)state('Signalling interrupted. Try reconnecting or request a new room if it persists.')}
 finally{polling=false;if(!ended)setTimeout(poll,1800)}
}
by('start').onclick=async()=>{
 if(started||ended)return;by('start').disabled=true;
 try{
  local=await navigator.mediaDevices.getUserMedia({video:true,audio:true});by('local').srcObject=local;
  pc=new RTCPeerConnection(JSON.parse(by('rtc-config').textContent));
  local.getTracks().forEach(t=>pc.addTrack(t,local));
  pc.ontrack=e=>{by('remote').srcObject=e.streams[0]||new MediaStream([e.track]);by('audio').disabled=false;by('remote').play().catch(()=>{state('Remote media received. Press Play remote audio if needed.');});};
  pc.onicecandidate=e=>{if(e.candidate&&!ended)send('ice',e.candidate.toJSON()).catch(()=>state('Network signalling interrupted.'));};
  pc.onconnectionstatechange=()=>{switch(pc.connectionState){case 'connected':state('Media connection established. Confirm both participants can see and hear each other.');break;case 'failed':state('Direct media connection failed. Try a different network or request a new room.');break;case 'disconnected':state('Media interrupted. Waiting for network recovery.');break;default:state('Connecting to the other participant…')}}
  started=true;by('mute').disabled=false;by('camera').disabled=false;state('Camera ready. Waiting for the other participant.');
  await send('ready');
  if(deferredOffer){const p=deferredOffer;deferredOffer=null;await acceptOffer(p)}
  await maybeOffer();
 }catch(e){if(local)local.getTracks().forEach(t=>t.stop());pc?.close();state('Unable to start camera or signalling. Check device permissions; if signalling failed, request a fresh room.');if(!started)by('start').disabled=false;}
};
by('mute').onclick=()=>{const tracks=local?.getAudioTracks()||[];tracks.forEach(t=>t.enabled=!t.enabled);by('mute').textContent=tracks[0]?.enabled?'Mute microphone':'Unmute microphone'};
by('camera').onclick=()=>{const tracks=local?.getVideoTracks()||[];tracks.forEach(t=>t.enabled=!t.enabled);by('camera').textContent=tracks[0]?.enabled?'Turn camera off':'Turn camera on'};
by('audio').onclick=()=>by('remote').play().catch(()=>state('Remote audio could not start yet.'));
by('end').onclick=async()=>{try{await send('hangup')}catch{}close(operations?'Call ended.':clinical?'Consultation ended.':'Rehearsal ended.')};
window.addEventListener('pagehide',()=>{if(local)local.getTracks().forEach(t=>t.stop());pc?.close()});
poll();
