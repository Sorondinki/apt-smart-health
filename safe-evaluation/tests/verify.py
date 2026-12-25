from playwright.sync_api import sync_playwright
from pathlib import Path
import http.server,functools,threading,os,time
root=Path(__file__).parent.parent/'public'
class Handler(http.server.SimpleHTTPRequestHandler):
 def log_message(self,*args): pass
 def end_headers(self):
  self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self' blob:; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'");self.end_headers_base()
 def end_headers_base(self): super().end_headers()
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(root)));threading.Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}'
def wait_js(page, expr, timeout=12000):
 deadline=time.monotonic()+timeout/1000
 while time.monotonic()<deadline:
  if page.evaluate(expr):return
  page.wait_for_timeout(100)
 raise AssertionError((expr,page.locator('#status').inner_text()))
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/tmp/chromium'),headless=True,args=['--no-sandbox','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required','--disable-features=WebRtcHideLocalIpsWithMdns'])
 for w in [320,390,800,1440]:
  page=b.new_page(viewport={'width':w,'height':900});errors=[]
  page.on('pageerror',lambda e: errors.append(str(e)))
  for path in ['','workspace/','telemedicine/','login/','doctor/','patient/','subscription/','register/']:
   page.goto(url+'/'+path)
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(w,path)
   if path in ['login/','doctor/','patient/','subscription/']:assert page.get_by_text('Live account, payment and clinical data entry',exact=False).is_visible() and page.locator('input').count()==0
  page.goto(url+'/register/')
  assert page.get_by_role('button',name='Private / independent doctor',exact=False).count()==1
  page.get_by_role('button',name='Private / independent doctor',exact=False).click()
  assert page.get_by_role('heading',name='Private / independent doctor',exact=True).count()==2
  assert 'Private%20%2F%20independent%20doctor' in page.get_by_role('link',name='Request secure onboarding',exact=False).get_attribute('href')
  assert page.get_by_role('link',name='Explore sample workspace').get_attribute('href')=='/workspace/?role=clinician'
  page.get_by_role('button',name='Pharmacy',exact=False).click()
  assert page.get_by_role('link',name='Explore sample workspace').get_attribute('href')=='/workspace/?role=diagnostics'
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
  page.goto(url+'/workspace/?role=clinician');assert page.get_by_role('heading',name='Clinician console').is_visible()
  page.get_by_role('button',name='Facility finance').click();assert page.get_by_text('Not connected',exact=True).is_visible()
  page.goto(url+'/');assert page.get_by_role('heading',name='Connected care. Confident operations.').is_visible()
  if w in [390,1440]:page.screenshot(path=f'/tmp/apt-health-{w}.png',full_page=True)
  assert not errors,errors;page.close();print('PASS responsive and safe entry routes',w,flush=True)
 ctxA=b.new_context(permissions=['camera','microphone']); ctxB=b.new_context(permissions=['camera','microphone']);a=ctxA.new_page();c=ctxB.new_page()
 for page in [a,c]:
  page.goto(url+'/telemedicine/');page.get_by_role('checkbox').check();page.get_by_role('button',name='Enable camera & microphone').click()
  wait_js(page,"document.getElementById('local').srcObject?.getTracks().length===2")
  assert page.get_by_text('No remote participant connected',exact=False).is_visible()
 for page in [a,c]:
  page.locator('#incoming').fill('not-a-valid-code')
  page.get_by_role('button',name='Create answer (B)').click()
  page.get_by_text('Pairing code is invalid',exact=False).wait_for()
  assert page.locator('#outgoing').input_value()==''
  page.locator('#incoming').fill('')
 if os.environ.get('REAL_PEER_TEST')=='1':
  a.get_by_role('button',name='Create offer (A)').click()
  wait_js(a,"document.getElementById('outgoing').value.length>100")
  offer=a.locator('#outgoing').input_value()
  c.locator('#incoming').fill(offer);c.get_by_role('button',name='Create answer (B)').click()
  wait_js(c,"document.getElementById('outgoing').value.length>100")
  answer=c.locator('#outgoing').input_value()
  a.locator('#incoming').fill(answer);a.get_by_role('button',name='Accept answer (A)').click()
  for page in [a,c]:
   page.get_by_text('Connected: WebRTC connection established',exact=False).wait_for(timeout=20000)
   wait_js(page,"document.getElementById('remote').srcObject?.getTracks().length===2 && document.getElementById('remote').videoWidth>0",timeout=15000)
   assert page.evaluate("document.getElementById('remote').srcObject.getVideoTracks()[0].readyState==='live'")
  print('PASS two independent browser contexts connected and actual remote audio/video tracks rendered',flush=True)
 a.get_by_role('button',name='Mute microphone').click();assert a.evaluate("!document.getElementById('local').srcObject.getAudioTracks()[0].enabled")
 a.get_by_role('button',name='Turn camera off').click();assert a.evaluate("!document.getElementById('local').srcObject.getVideoTracks()[0].enabled")
 for page in [a,c]:
  page.get_by_role('button',name='End & reset').click();assert page.evaluate("!document.getElementById('local').srcObject && !document.getElementById('remote').srcObject && !document.getElementById('outgoing').value")
 print('PASS consent, synthetic camera and audio device acquisition, invalid pairing rejection, mute/camera/end reset. Set REAL_PEER_TEST=1 for direct network media verification.',flush=True)
 ctxA.close();ctxB.close();b.close()
server.shutdown()
