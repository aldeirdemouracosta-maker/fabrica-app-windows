from pathlib import Path
import os,sys,subprocess as sp,tempfile,time
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
failed=[]
def check(name,cond):
 print(('PASS ' if cond else 'FAIL ')+name,flush=True)
 if not cond:failed.append(name)
with tempfile.TemporaryDirectory() as home, sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.getenv('CHROME') or None,args=['--no-sandbox'])
 t=b.new_page()
 exe=root/'dist'/('Design-Forge-windows.exe' if os.name=='nt' else 'Design-Forge-linux')
 def launch():
  proc=sp.Popen([str(exe)],env=dict(os.environ,FORGE_HEADLESS='1',FORGE_HOME=home),stdout=sp.PIPE)
  proc.stdout.readline()
  url=proc.stdout.readline().decode().strip()
  t.goto(url);t.wait_for_selector('#board svg')
  return proc
 p=launch()
 try:
  t.evaluate("prop('name','Rascunho QA')")
  t.wait_for_selector('#draft:has-text("Rascunho salvo")',timeout=15000)
  p.terminate();p.wait();p=launch()
  t.wait_for_selector('#draft:has-text("Rascunho restaurado")',timeout=15000)
  check("rascunho persiste entre sessões",t.evaluate("P.name==='Rascunho QA'"))
  check("limite de 24 símbolos x 3 estados exporta PNG",t.evaluate("""async()=>{go(4);prop('icons',names.slice(0,24));prop('cols',1);prop('tile',256);let a=render();try{return !!(await png(a.xml,a.w,a.h)).size}catch{return false}}"""))
  check("pixel vazio não cria símbolo invisível",t.evaluate("""()=>{go(3);toggle('Pixel');let ok=P.symbol!=='Pixel';if($('modal').open)closeBox();return ok}"""))
  check("objeto permanece na borda ao mover por teclado",t.evaluate("""()=>{go(0);add('Forma');let o=P.layers[sel];o.x=0;for(let k=0;k<30;k++)document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'ArrowLeft',shiftKey:true}));return o.x+o.w>0}"""))
  check("botão sem negrito no SVG",t.evaluate("""()=>{let o=layer('Botão',1,1,100,50,'#123456','Teste');o.bold=false;return draw(o,0).includes('font-weight="400"')}"""))
  check("caractere XML inválido não corrompe SVG",t.evaluate("""()=>{let o=layer('Texto',1,1,100,50,'#123456','A\\u0001B');return !new DOMParser().parseFromString(svg(100,50,draw(o,0)),'image/svg+xml').querySelector('parsererror')}"""))
 finally:
  p.terminate();p.wait();b.close()
print('TOTAL FAIL',len(failed));sys.exit(bool(failed))
