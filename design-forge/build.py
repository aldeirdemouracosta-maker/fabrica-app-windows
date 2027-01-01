from pathlib import Path as P
import os,subprocess as sp
os.chdir(P(__file__).resolve().parent)
P("dist").mkdir(exist_ok=True)
s=P('src/index.html').read_text(encoding='utf-8').replace('/*CSS*/',P('src/style.css').read_text(encoding='utf-8'))
s=s.replace('/*JS*/','\n'.join(P('src/'+i+'.js').read_text(encoding='utf-8') for i in ['art','lottie','formats','ai','library','editor']))
P("dist/Design-Forge.html").write_text(s,encoding='utf-8',newline='\n')
P("desktop/studio.html").write_text(s,encoding='utf-8',newline='\n')
if os.environ.get("DESKTOP"):
 for target,ext in [('linux',''),('windows','.exe')]:
  sp.run([os.environ.get('GOCMD','go'),'build','-buildvcs=false','-trimpath','-ldflags=-s -w','-o','../dist/Design-Forge-'+target+ext,'.'],cwd='desktop',env=dict(os.environ,GOOS=target,GOARCH='amd64',CGO_ENABLED='0'),check=True)

 sp.run([os.environ.get('GOCMD','go'),'test','-buildvcs=false','-trimpath','-ldflags=-s -w','-c','-o','../dist/Testes-Forge.exe'],cwd='desktop',env=dict(os.environ,GOOS='windows',GOARCH='amd64',CGO_ENABLED='0'),check=True)
