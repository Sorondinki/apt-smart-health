'use strict';
const el=id=>document.getElementById(id), root=el('conference'), base='/operations/conferences/'+root.dataset.id+'/', csrf=document.querySelector('[name=csrfmiddlewaretoken]').value;
let stream=null, self=null, config=null, cursor=0, running=false, stopped=false, peers=new Map();
const status=s=>{el('conference-status').textContent=s};
async function post(path,data,json=false){
 const r=await fetch(base+path+'/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':json?'application/json':'application/x-www-form-urlencoded','X-CSRFToken':csrf,'X-Conference-Epoch':String(self?.epoch||0)},body:json?JSON.stringify(data):new URLSearchParams(data)});
 if(!r.ok)throw Error('Conference request unavailable: '+r.status);return r.json();
}
async function signal(q,kind,payload){if(!running||!peers.has(q.id))return;return post('signal',{to:q.id,epoch:q.epoch,kind,payload},true)}
function remove(id){let q=peers.get(id);if(q){q.pc.close();q.tile.remove();peers.delete(id)}}
function close(message){running=false;stopped=true;for(let id of peers.keys())remove(id);stream?.getTracks().forEach(t=>t.stop());el('local').srcObject=null;for(let id of ['start','mute','camera','leave'])el(id).disabled=true;status(message)}
function create(peer){
 const pc=new RTCPeerConnection(config);
 const tile=document.createElement('section');tile.className='video-tile';const v=document.createElement('video');v.autoplay=true;v.playsInline=true;
 const label=document.createElement('div');label.className='video-label';label.textContent=peer.label;tile.append(v,label);el('conference-videos').append(tile);
 const q={id:peer.id,epoch:peer.epoch,pc,tile,video:v,ice:[],offered:false};peers.set(q.id,q);
 stream.getTracks().forEach(t=>{let sender=pc.addTrack(t,stream);if(t.kind==='video'){let params=sender.getParameters();if(params.encodings?.length){params.encodings[0].maxBitrate=250000;sender.setParameters(params).catch(()=>{})}}});
 pc.onicecandidate=e=>{if(e.candidate&&running)signal(q,'ice',e.candidate.toJSON()).catch(()=>{})};
 pc.ontrack=e=>{v.srcObject=e.streams[0]||new MediaStream([e.track]);v.play().catch(()=>{v.controls=true})};
 pc.onconnectionstatechange=()=>{if(pc.connectionState==='failed')status('One connection failed. Disconnect and rejoin the conference if needed.');else if(pc.connectionState==='connected')status('A participant connected. Confirm audio and video for everyone.');};
 return q;
}
async function startOffer(q){if(self.id>=q.id||q.offered)return;q.offered=true;await q.pc.setLocalDescription(await q.pc.createOffer());let d=q.pc.localDescription;await signal(q,'offer',{type:d.type,sdp:d.sdp})}
async function flush(q){while(q.ice.length)await q.pc.addIceCandidate(q.ice.shift())}
async function event(e){
 const q=peers.get(e.from);if(!q||q.epoch!==e.epoch)return;
 if(e.kind==='ice'){if(q.pc.remoteDescription)await q.pc.addIceCandidate(e.payload);else q.ice.push(e.payload)}
 if(e.kind==='offer'){await q.pc.setRemoteDescription(e.payload);await flush(q);await q.pc.setLocalDescription(await q.pc.createAnswer());let d=q.pc.localDescription;await signal(q,'answer',{type:d.type,sdp:d.sdp})}
 if(e.kind==='answer'){await q.pc.setRemoteDescription(e.payload);await flush(q)}
}
async function poll(){
 if(!running)return;
 try{
  const r=await fetch(base+'events/?after='+cursor,{credentials:'same-origin',cache:'no-store',headers:{'X-Conference-Epoch':String(self.epoch)}});
  if(r.status===403){close('Conference ended or access is no longer available.');return}
  if(!r.ok)throw Error('Network');
  const b=await r.json(), ids=new Set(b.peers.map(p=>p.id));
  for(let id of peers.keys())if(!ids.has(id))remove(id);
  for(let x of b.peers){let q=peers.get(x.id);if(q&&q.epoch!==x.epoch){remove(x.id);q=null}if(!q)q=create(x);await startOffer(q)}
  for(let e of b.signals)try{await event(e)}catch(err){status('A participant connection needs to reconnect.')}
  cursor=b.cursor;
  if(!peers.size)status('Waiting for accepted guests to start media.');
 }catch(e){status('Signalling interrupted. Retrying…')}
 if(running)setTimeout(poll,1800);
}
el('start').onclick=async()=>{
 if(running||stopped)return;if(!el('consent').checked){status('Please confirm group call consent.');return}
 el('start').disabled=true;
 try{
  stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:320},height:{ideal:240},frameRate:{ideal:15,max:20}},audio:true});
  self=await post('start',{consent:'yes'});config=self.rtc;el('local').srcObject=stream;running=true;
  el('mute').disabled=false;el('camera').disabled=false;status('Camera ready. Connecting with accepted guests.');poll();
 }catch(e){stream?.getTracks().forEach(t=>t.stop());el('start').disabled=false;status('Unable to start media. Check camera permission and account access.')}
};
el('mute').onclick=()=>{let tracks=stream?.getAudioTracks()||[];tracks.forEach(t=>t.enabled=!t.enabled);el('mute').textContent=tracks[0]?.enabled?'Mute':'Unmute'};
el('camera').onclick=()=>{let tracks=stream?.getVideoTracks()||[];tracks.forEach(t=>t.enabled=!t.enabled);el('camera').textContent=tracks[0]?.enabled?'Camera off':'Camera on'};
el('leave').onclick=async()=>{if(running)try{await post('stop',{})}catch{}close('Media disconnected. Reopen the room to reconnect.')};
window.addEventListener('pagehide',()=>{if(running)fetch(base+'stop/',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/x-www-form-urlencoded','X-CSRFToken':csrf,'X-Conference-Epoch':String(self?.epoch||0)},body:'',keepalive:true}).catch(()=>{});stream?.getTracks().forEach(t=>t.stop());for(let q of peers.values())q.pc.close()});
