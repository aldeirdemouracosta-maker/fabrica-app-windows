import hashlib,json,os,sys,shutil,subprocess as sp,tempfile,platform,urllib.request,time,re
from pathlib import Path
base=Path(sys.argv[1]).resolve()
win=os.name=='nt'
exe=base/'vidrestore.exe' if win else base/'fonte/target/release/vidrestore'
tools=base/'tools'
result=Path('resultados',time.strftime('%Y%m%d-%H%M%S')).resolve()
result.mkdir(parents=True)
ff=str(tools/'FFmpeg/ffmpeg.exe') if win else 'ffmpeg'
probe=str(tools/'FFmpeg/ffprobe.exe') if win else 'ffprobe'
def run(*args):
    return sp.check_output(args,timeout=600)
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def audio(f):
    return run(ff,'-v','error','-i',f,'-map','0:a','-c','copy','-f','hash','-').decode().strip()
def stats(f):
    return json.loads(run(probe,'-v','error','-show_streams','-of','json',f))['streams']
def verify(f,h):
    with open(f,'rb') as inp:
        check(hashlib.file_digest(inp,'sha256').hexdigest()==h,str(f))
def web():
    proc=sp.Popen([exe,'serve'],stdout=sp.PIPE)
    try:
        line=proc.stdout.readline().decode().strip()
        check(re.fullmatch(r'http://127\.0\.0\.1:\d+/#token=[a-f0-9]{64}',line),'Inicializacao da interface')
        url,token=line.split('#token=')
        html=urllib.request.urlopen(url,timeout=10).read()
        check(b'0.4.1' in html,'Versao HTML')
        req=urllib.request.Request(url+'api/doctor',headers={'X-Token':token})
        data=json.load(urllib.request.urlopen(req,timeout=10))
        found={e['name'] for e in data['checks'] if e['ok']}
        check({'ffmpeg','ffprobe','repixel-cli','rife-ncnn-vulkan'}<=found,'Ferramentas ausentes')
        # Browser capture is independent of the functional HTTP check.
        if '--capture-only' in sys.argv:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser=p.chromium.launch(channel='chrome',headless=True,timeout=20000)
                try:
                    page=browser.new_page(viewport={'width':1440,'height':1000})
                    page.goto(line,wait_until='domcontentloaded',timeout=15000)
                    page.screenshot(path=str(result/'interface.png'),timeout=10000)
                finally:
                    browser.close()
            check((result/'interface.png').stat().st_size>12000,'Captura vazia')
    finally:
        proc.terminate()
        proc.wait(timeout=10)
def test(w,h,rate,engine):
    name=f'{engine}-{w}x{h}'
    src=work/(name+'.mp4')
    out=result/(name+'.mp4')
    run(ff,'-loglevel','error','-f','lavfi','-i',f'testsrc2=s={w}x{h}:r={rate}','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','0.4','-c:v','libx264','-crf','13','-c:a','aac',src)
    rife=engine=='rife'
    opts=['-interp','2','-interp-motor','rife-cpu'] if rife else []
    factor=1 if rife else 2
    run(exe,'run','-i',src,'-o',out,'-motor','lanczos' if rife else engine,'-escala',str(factor),'-desentrelacar','off','-audio','copy','-crf','13','-ruido','1','-nitidez','0','-y','-recomecar',*opts)
    v,a=stats(out); i,b=stats(src)
    from fractions import Fraction
    check(abs(float(Fraction(v['avg_frame_rate']))-float(Fraction(i['avg_frame_rate']))*(2 if rife else 1))<.001,name+' fps')
    check([v['width'],v['height']]==[factor*w,factor*h],name+' tamanho')
    check(int(v['nb_frames'])==int(i['nb_frames'])*(2 if rife else 1),name+' quadros')
    check(abs(float(v['duration'])-float(i['duration']))<0.001 and a['nb_frames']==b['nb_frames'],name+' duracao')
    check(audio(src)==audio(out),name+' audio')
    reg=json.loads(out.with_suffix('.registro.json').read_text(encoding='utf8'))
    check(reg['versao']=='0.4.1',name+' versao')
    raw=run(ff,'-v','error','-xerror','-i',out,'-vf','scale=96:54,format=gray','-f','rawvideo','-')
    frames=[raw[j:j+5184] for j in range(0,len(raw),5184)]
    def diff(x,y):return sum(abs(a-b) for a,b in zip(x,y))/5184
    mids=0
    if rife:
        check(reg['analise_de_anomalias']['alertas']==0,name+' alertas')
        for j in range(1,len(frames)-1,2):
            l,m,r=frames[j-1:j+2]
            d=min(diff(l,m),diff(m,r))
            check(d<max(9,1.25*diff(l,r)),name+' distorcao')
            mids+=d>.2
        check(mids>=len(frames)//4,name+' falta de movimento')
    item=dict(caso=name,quadros=len(frames),fps=v['avg_frame_rate'],audio=audio(out),intermediarios_com_movimento=mids)
    print(item,flush=True)
    return item
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='VidRestore com espacos ') as tmp:
        work=Path(tmp)
        report={'sistema':platform.platform(),'binario':hashlib.sha256(exe.read_bytes()).hexdigest(),'casos':[]}
        if win:
            os.environ['VIDRESTORE_TOOLS']=str(tools)
            os.environ['CRAFT_AI_DIR']=str(work/'dados')
            if (base/'SHA256.txt').exists():
                check((base/'SHA256.txt').read_text().splitlines()==Path(__file__).with_name('SHA256.txt').read_text().splitlines(),'Manifesto diferente do pacote 0.4.1')
                for line in (base/'SHA256.txt').read_text().splitlines():
                    h,f=line.split('  ',1)
                    verify(base/f,h)
            web()
            if '--capture-only' in sys.argv:
                sys.exit(0)
            for file in sorted((base/'modelos').glob('realesr-general*.pth')):
                run(tools/'RePixel/repixel-cli.exe','models','install',file)
        for spec in [(720,406,'30','rife'),(360,640,'30000/1001','rife'),(1280,720,'30','rife'),(320,192,'30','rife'),(128,96,'30','lanczos')]+([(128,96,'30','repixel')] if win else []):
            try:
                report['casos'].append(dict(test(*spec),status='APROVADO'))
            except Exception as e:
                report['casos'].append(dict(caso=f'{spec[3]}-{spec[0]}x{spec[1]}',status='FALHA',erro=str(e)))
            (result/'validacao.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    if any(c['status']=='FALHA' for c in report['casos']):
        sys.exit(1)
