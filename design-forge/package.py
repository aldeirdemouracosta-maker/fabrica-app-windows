from pathlib import Path as P
import zipfile as z,hashlib,shutil,sys,os
os.chdir(P(__file__).resolve().parent)
dest=P(sys.argv[1] if len(sys.argv)>1 else 'out').resolve()
dest.mkdir(exist_ok=True,parents=True)
prefix='LVCP-Design-Forge-Ultimate-1.0.0'
def add_entry(archive,name,data):
 info=z.ZipInfo(name,(2027,1,1,0,0,0))
 info.create_system=3
 info.external_attr=(0o100755 if name=='Design-Forge-linux' else 0o100644)<<16
 archive.writestr(info,data,compress_type=z.ZIP_DEFLATED,compresslevel=9)
def package(target,pairs):
 out=dest/(prefix+'-'+target+'.zip')
 hashes=[]
 with z.ZipFile(out,'w',z.ZIP_DEFLATED,compresslevel=9) as f:
  for path,name in pairs:
   hashes.append(hashlib.sha256(P(path).read_bytes()).hexdigest()+'  '+name)
   add_entry(f,name,P(path).read_bytes())
  add_entry(f,'SHA256.txt','\n'.join(hashes)+'\n')
 with z.ZipFile(out) as f:
  assert not f.testzip()
  for line in f.read('SHA256.txt').decode().splitlines():
   sha,name=line.split('  '); assert sha==hashlib.sha256(f.read(name)).hexdigest()
 print(out.name,out.stat().st_size,'OK')
for target,binary in [('Windows-x64','Design-Forge-windows.exe'),('Linux-x64','Design-Forge-linux')]:
 extras=[('dist/Testes-Forge.exe','Testes-Forge.exe'),('qa/Verificar-Windows.cmd','Verificar-Windows.cmd')] if target=='Windows-x64' else []
 package(target,[(f'dist/{binary}',binary),('dist/Design-Forge.html','Design-Forge.html'),('README.md','LEIA-ME.txt'),('docs/QA.md','TESTES.txt'),('docs/LICENCA-GO.txt','LICENCA-GO.txt')]+extras)
sources=[P('.gitattributes'),P('.gitignore'),P('README.md'),P('build.py'),P('package.py')]+[p for d in ['src','docs','qa','desktop','.github','evidence'] for p in P(d).rglob('*') if p.is_file() and p.name!='studio.html' and '__pycache__' not in str(p)]
workflow=P('../.github/workflows/design-forge.yml')
package('Fontes-QA',[(p,'design-forge/'+p.as_posix()) for p in sorted(sources)]+[(workflow,'.github/workflows/design-forge.yml')])
shutil.copyfile('dist/Design-Forge.html',dest/(prefix+'.html'))
