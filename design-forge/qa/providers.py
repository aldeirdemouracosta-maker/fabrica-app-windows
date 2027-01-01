"""HTTP fixtures only. No cloud calls."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import io,base64,os,json,subprocess,threading
from PIL import Image
from playwright.sync_api import sync_playwright
os.chdir(Path(__file__).resolve().parents[1])
img=io.BytesIO()
Image.new('RGB',(20,20),'orange').save(img,format='PNG')
class Handler(BaseHTTPRequestHandler):
 def reply(self,data):
  self.send_response(200);self.end_headers();self.wfile.write(data if isinstance(data,bytes) else json.dumps(data).encode())
 def do_POST(self):
  data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
  if self.path=='/prompt':
   assert data['prompt']['1']['inputs']['text']=='arte';self.reply({'prompt_id':'xyz'})
  elif self.path=='/v1/images/generations':self.reply({'data':[{'b64_json':base64.b64encode(img.getvalue()).decode()}]})
  elif self.path=='/v1/chat/completions':
   vector='SVG icon' in data['messages'][0]['content']
   x={'path':'M3 3L12 21 21 3Z'} if vector else {'name':'Local','layers':[{'type':'Texto','text':'Teste'}]}
   self.reply({'choices':[{'message':{'content':json.dumps(x)}}]})
 def do_GET(self):
  if self.path.startswith('/view?'):self.reply(img.getvalue())
  else:self.reply({'xyz':{'outputs':{'2':{'images':[{'filename':'xyz.png','type':'output'}]}}}})
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
base='http://127.0.0.1:'+str(server.server_port)
proc=subprocess.Popen(['dist/Design-Forge-windows.exe' if os.name=='nt' else 'dist/Design-Forge-linux'],env=dict(os.environ,FORGE_HOME=__import__('tempfile').mkdtemp(),FORGE_HEADLESS='1'),stdout=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
proc.stdout.readline()
try:
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=os.getenv('CHROME') or None,args=['--no-sandbox'])
  p=b.new_page();p.goto(proc.stdout.readline().strip());p.set_default_timeout(4500)
  for task in ['layout','vector','image','comfy']:
   p.locator('#top button[title="Assistente IA"]').click()
   if task=='comfy':
    p.select_option('#provider','5');p.fill('#base',base)
    p.fill('#workflow','{"1":{"inputs":{"text":"{{prompt}}"}}}')
   else:
    p.select_option('#provider','3');p.fill('#base',base+'/v1');p.fill('#model','test');p.select_option('#task',task)
   p.fill('#prompt','arte');p.click('#generate');p.click('#review button')
   p.wait_for_selector('dialog', state='hidden')
   if task=='layout':assert p.evaluate('P.name')=='Local'
   elif task=='vector':assert p.evaluate('P.vector')=='M3 3L12 21 21 3Z'
   else:assert p.evaluate('P.layers.at(-1).type')=='Imagem'
   print('PASS HTTP simulado',task)
  b.close()
finally:proc.terminate();proc.wait();server.shutdown()
