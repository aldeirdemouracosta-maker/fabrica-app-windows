from playwright.sync_api import sync_playwright
from pathlib import Path
import os,tempfile,subprocess,json,zipfile,io,xml.etree.ElementTree as ET
from PIL import Image
root=Path(__file__).resolve().parents[1]
os.chdir(root)
folder=Path(tempfile.mkdtemp())
proc=subprocess.Popen(['dist/Design-Forge-windows.exe' if os.name=='nt' else 'dist/Design-Forge-linux'],env=dict(os.environ,FORGE_HOME=__import__('tempfile').mkdtemp(),FORGE_HEADLESS='1'),stdout=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
proc.stdout.readline()
url=proc.stdout.readline().strip()
errors=[]
import time
def wait(expr):
 for i in range(120):
  if t.evaluate(expr):return
  time.sleep(.04)
 raise Exception(expr,t.locator("#message").all_text_contents())
def click(name,where='body'):
 t.locator(where).get_by_role('button',name=name,exact=True).first.click()
def download(k):
 click('Exportar','#top')
 with t.expect_download(timeout=30000) as result:
  click(k,'dialog')
 d=result.value
 name=folder/d.suggested_filename;d.save_as(name)
 assert name.stat().st_size>50
 print('PASS',name.name,name.stat().st_size,flush=True)
 return name
def image(path):
 im=Image.open(path);im.load();assert im.getbbox() and im.getextrema()[0][0]!=im.getextrema()[0][1];return im
try:
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=os.getenv('CHROME') or None,args=['--no-sandbox'])
  t=b.new_page(viewport={'width':1360,'height':810})
  t.set_default_timeout(8500)
  t.on('pageerror',lambda exc:errors.append(str(exc)))
  t.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
  t.goto(url);t.wait_for_selector('#board svg')
  print('PASS desktop',os.name)
  if os.getenv('GITHUB_ACTIONS')=='true':
   (root/'results').mkdir(exist_ok=True)
   t.screenshot(path=root/'results'/'editor.png')
  if os.getenv('REAL_AI'):
   click('Assistente IA');t.select_option('#provider','3');t.fill('#base',os.environ['REAL_AI']);click('Listar')
   wait('document.querySelector("#model").value.length>0')
   t.fill('#prompt','Crie uma tela de login para o aplicativo Floresta com cor verde #158544 e fundo #ffffff. Use o botão Entrar.')
   click('Gerar proposta');t.wait_for_selector('#review button',timeout=45000)
   t.locator('#review button').click()
   print('PASS inferência local',t.evaluate('[P.name,P.accent,P.layers.length]'),flush=True)
   click('Desfazer','#tools')
  click('Acervo');click('Guardar','dialog');t.wait_for_selector('dialog',state='hidden')
  click('Novo');click('Tela em branco');click('Acervo');click('Abrir','dialog');wait("P.name==='Aurora'")
  click('Acervo');t.once("dialog",lambda d:d.accept());click('Excluir','dialog');t.wait_for_selector('dialog',state='hidden')
  click('Acervo');t.wait_for_selector('.slot');assert t.locator('.slot').get_by_text('Guardar').count()==6;click('Fechar','dialog')
  print('PASS acervo gravar, restaurar e excluir')
  assert image(download('PNG')).size==(1040,670)
  ET.parse(download('SVG'))
  code=zipfile.ZipFile(download('HTML, CSS e React (ZIP)'));assert code.testzip()==None
  code.extractall(folder);page=b.new_page();page.goto((folder/'index.html').as_uri());assert page.locator('button').count()==1;page.close()
  if os.getenv('ESBUILD'):
   sp=subprocess.run([os.getenv('ESBUILD'),str(folder/'Tela.jsx'),'--bundle','--external:react','--outdir='+str(folder/'compiled')],check=True)
   assert (folder/'compiled/Tela.js').is_file();print('PASS JSX compilado')
  click('Texto','#left');t.get_by_label('Conteúdo',exact=True).fill('Teste & < > "');t.keyboard.press('Tab')
  assert t.evaluate('P.layers.at(-1).text')=='Teste & < > "'
  click('Duplicar','#tools');click('Excluir','#tools');click('Desfazer','#tools');click('Refazer','#tools')
  x=t.evaluate('P.layers.at(-1).x')
  loc=t.locator('#board g[data-i]').last.bounding_box();x0=loc['x']+20;y0=loc['y']+12
  t.mouse.move(x0,y0);t.mouse.down();t.mouse.move(x0+45,y0+5,steps=5);t.mouse.up()
  assert t.evaluate('P.layers.at(-1).x')>x
  with t.expect_download() as ev:click('Salvar')
  f=folder/'p.forge';ev.value.save_as(f)
  click('Novo');click('Trilhas · Educação')
  assert t.evaluate('P.w')==390
  t.set_input_files('#load',f);wait('P.w===1040')
  assert json.loads(f.read_text())==t.evaluate('P')
  print('PASS edição, histórico, movimento, gravação e reabertura')
  t.set_input_files('#load',{'name':'erro.forge','mimeType':'application/json','buffer':b'{"version":1,"layers":[{"type":"Imagem","text":"javascript:x"}]}'})
  t.wait_for_selector('#notice:has-text("válido")');assert t.evaluate('P.w')==1040
  print('PASS arquivo inválido preserva projeto')
  click('Mockup','nav');click('Janela','#left');image(download('PNG'))
  click('Abertura','nav');click('Reproduzir');ET.parse(download('SVG animado'))
  vid=download('Vídeo WebM');assert vid.read_bytes()[:4]==bytes.fromhex('1a45dfa3')
  if os.getenv('PROBE'):subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_name,width,height',str(vid)],check=True)
  videojson=download('Lottie JSON')
  data=json.loads(videojson.read_text());assert len(data['assets'])==2
  if os.getenv('LOTTIE_JS'):
   player=b.new_page()
   player.set_content('<div id="screen" style="width:520px;height:335px"></div>');player.add_script_tag(path=os.getenv('LOTTIE_JS'))
   player.evaluate("""data=>{window.l=lottie.loadAnimation({container:document.getElementById('screen'),renderer:'svg',loop:false,autoplay:false,animationData:data});l.goToAndStop(55,true)}""",data)
   player.wait_for_selector('svg image',state='attached')
   player.wait_for_timeout(300)
   player.screenshot(path=folder/'anim.png')
   assert player.locator('svg g image').count()==2
   player.close()
   print('PASS player lottie-web')
  click('Ícones','nav');click('Raio','#left');icons=zipfile.ZipFile(download('ICO, ICNS e 11 PNGs (ZIP)'))
  assert len(icons.namelist())==14 and icons.testzip()==None
  for name in icons.namelist():
   if not name.endswith('svg'):image(io.BytesIO(icons.read(name)))
  click('Desenhar ícone');click('Pixel 22');click('Aplicar desenho');assert t.evaluate('P.symbol')=='Pixel'
  click('Sprites','nav');click('Pixel','#left')
  sheet=zipfile.ZipFile(download('PNG, SVG, JSON e ícones (ZIP)'))
  meta=json.loads(sheet.read('sprites.json'));assert len(meta['frames'])==39
  im=image(io.BytesIO(sheet.read('sprites.png')))
  assert im.size==(meta['width'],meta['height'])
  for f in meta['frames'].values():assert im.crop((f['x'],f['y'],f['x']+f['w'],f['y']+f['h'])).getbbox()
  print('PASS atlas 39 quadros')
  click('Interface','nav')
  t.set_input_files('#picture',{'name':'arte.png','mimeType':'image/png','buffer':icons.read('icone-128.png')});wait("P.layers.at(-1).type==='Imagem'");image(download('PNG'))
  t.set_viewport_size({'width':390,'height':844})
  for tab in ['Interface','Mockup','Abertura','Ícones','Sprites']:
   click(tab,'nav');t.wait_for_timeout(80)
   assert t.evaluate('document.documentElement.scrollWidth<=innerWidth'),tab
  print('PASS cinco áreas em largura móvel')
  p=b.new_page();p.goto((root/'dist/Design-Forge.html').as_uri());p.wait_for_selector('#board svg')
  p.locator('#left').get_by_role('button',name='Forma',exact=True).first.click();p.reload();p.wait_for_function('P.layers.length===43')
  print('PASS HTML offline e rascunho')
  assert not errors,errors
  print('PASS console limpo')
  b.close()
finally:
 proc.terminate();proc.wait()
 print('Erros',errors)

