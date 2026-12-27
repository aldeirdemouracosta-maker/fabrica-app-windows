from pathlib import Path
import hashlib,shutil,zipfile,subprocess as sp,tempfile
import concurrent.futures
pins={}
for line in Path('SHA256.txt').read_text().splitlines():
    h,p=line.split('  ',1)
    pins[p]=h
base=Path('bancada')
def install(url,files):
    with tempfile.TemporaryDirectory() as tmp:
        archive=Path(tmp)/'download'
        sp.run(['curl','--retry','3','-fsSL',url,'-o',archive],check=True)
        for f in files:
            dest=base/f
            dest.parent.mkdir(parents=True,exist_ok=True)
            if url.endswith('.zip'):
                with zipfile.ZipFile(archive) as z:
                    name,=[i for i in z.namelist() if i.endswith('/'+dest.name) or i==dest.name] if dest.name not in ['flownet.bin','flownet.param'] else [i for i in z.namelist() if i.endswith('rife-v4.6/'+dest.name)]
                    with z.open(name) as src, dest.open('wb') as out:shutil.copyfileobj(src,out)
            else:shutil.copyfile(archive,dest)
            with dest.open('rb') as inp:
                if hashlib.file_digest(inp,'sha256').hexdigest()!=pins[f]:
                    dest.unlink()
                    raise ValueError('Falha de integridade '+f)
            print('OK',f,flush=True)
root='https://github.com/'
sources=[
(root+'GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip',['tools/FFmpeg/ffmpeg.exe','tools/FFmpeg/ffprobe.exe']),
(root+'nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-windows.zip',[x for x in pins if x.startswith('tools/RIFE/') and not x.endswith('LICENSE')]),
(root+'juansebsol/re-pixel/releases/download/v0.4.0/RePixel-0.4.0-windows-x64-portable.zip',['tools/RePixel/repixel-cli.exe'])]
for model in pins:
    if model.startswith('modelos/realesr-general'):
        sources.append((root+'xinntao/Real-ESRGAN/releases/download/v0.2.5.0/'+Path(model).name,[model]))
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    for f in [pool.submit(install,*args) for args in sources]: f.result()
