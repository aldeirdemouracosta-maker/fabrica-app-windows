function saveBlob(data,name,type='application/octet-stream'){
 let a=document.createElement('a'),url=URL.createObjectURL(data instanceof Blob?data:new Blob([data],{type}))
 a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)
}
const filename=()=>P.name.replace(/[^a-z0-9À-ÿ _-]/gi,'_').trim()||'Projeto'
async function bitmap(xml,w,h){
 if(w*h>24000000||w>24576||h>24576)throw Error('Reduza as dimensões do projeto.')
 let img=new Image(),canvas=document.createElement('canvas');canvas.width=w;canvas.height=h
 let url=URL.createObjectURL(new Blob([xml],{type:'image/svg+xml'}))
 try{img.src=url;await img.decode();canvas.getContext('2d').drawImage(img,0,0,w,h);return canvas}finally{URL.revokeObjectURL(url)}
}
const png=async(...params)=>new Promise(async(resolve,reject)=>{try{(await bitmap(...params)).toBlob(b=>b?resolve(b):reject(Error('Falha na imagem.')))}catch(e){reject(e)}})
function bytes(n,len=4,be=false){let a=new Uint8Array(len);for(let i=0;i<len;i++)a[be?len-i-1:i]=n>>>(i*8);return a}
async function zip(files){
 let chunks=[],directory=[],offset=0,enc=new TextEncoder(),u=n=>bytes(n,2)
 for(let [name,data] of Object.entries(files)){
 let path=enc.encode(name),buf=new Uint8Array(await new Blob([data]).arrayBuffer()),crc=-1
 for(let v of buf){crc^=v;for(let k=0;k<8;k++)crc=(crc>>>1)^((crc&1)?0xedb88320:0)}
 let h=[u(20),u(2048),u(0),u(0),u(33),bytes(~crc),bytes(buf.length),bytes(buf.length),u(path.length),u(0)]
 let file=new Blob([bytes(0x04034b50),...h,path,buf])
 chunks.push(file);directory.push(new Blob([bytes(0x02014b50),u(20),...h,u(0),u(0),u(0),bytes(0),bytes(offset),path]));offset+=file.size
 }
 let d=new Blob(directory),count=u(chunks.length)
 return new Blob([...chunks,d,bytes(0x06054b50),u(0),u(0),count,count,bytes(d.size),bytes(offset),u(0)],{type:'application/zip'})
}
async function iconPack(xml){
 let files={'icone.svg':xml},ico=[],data=[],icns=[],sizes=[16,24,32,48,64,96,128,192,256],offset=6+sizes.length*16
 for(let n of [...sizes,512,1024]){
 let buf=await png(xml,n,n);files['icone-'+n+'.png']=buf
 if(n<=256){ico.push(Uint8Array.of(n,n,0,0),bytes(1,2),bytes(32,2),bytes(buf.size),bytes(offset));offset+=buf.size;data.push(buf)}
 let id=({16:'icp4',32:'icp5',64:'icp6',128:'ic07',256:'ic08',512:'ic09',1024:'ic10'})[n]
 if(id)icns.push(id,bytes(buf.size+8,4,true),buf)
 }
 let payload=new Blob(icns)
 files['icone.icns']=new Blob(['icns',bytes(payload.size+8,4,true),payload])
 files['icone.ico']=new Blob([bytes(0,2),bytes(1,2),bytes(sizes.length,2),...ico,...data])
 return zip(files)
}
function codeFiles(){
 let css=`*{box-sizing:border-box}body{margin:0;background:${P.bg}}.screen{position:relative;overflow:hidden;width:100%;max-width:${P.w}px;aspect-ratio:${P.w}/${P.h};container-type:inline-size;font-family:Arial,sans-serif}.screen>*{position:absolute;margin:0;padding:0;border:0;white-space:nowrap;overflow:hidden;display:flex;align-items:center}.screen button{justify-content:center}`,html=''
 P.layers.forEach((o,i)=>{
 if(o.hidden)return
 let text=['Texto','Botão'].includes(o.type),tag=o.type==='Botão'?'button':text?'span':'img',nm='obj'+i
 css+=`\n.${nm}{left:${o.x/P.w*100}%;top:${o.y/P.h*100}%;width:${o.w/P.w*100}%;height:${o.h/P.h*100}%;opacity:${o.alpha/100};color:${tag==='button'?o.fg:o.c};background:${tag==='button'?o.c:'transparent'};font:${o.bold?700:400} ${o.size/P.w*100}cqw Arial;border-radius:${tag==='button'?o.r/P.w*100:0}cqw}`
 html+=text?`<${tag} class="${nm}">${esc(o.text).replaceAll('{','&#123;').replaceAll('}','&#125;')}</${tag}>`:`<img class="${nm}" alt="" src="data:image/svg+xml,${encodeURIComponent(svg(o.w,o.h,draw(o,i)))}"/>`
 })
 let main=`<main class="screen">${html}</main>`
 return {'index.html':`<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${esc(P.name)}</title><link rel="stylesheet" href="style.css"><body>${main}</body></html>`,'style.css':css,'Tela.jsx':`import React from "react";\nimport "./style.css";\nexport default function Tela(){return (${main.replaceAll(' class="',' className="')})}`,'tema.json':JSON.stringify({fundo:P.bg,destaque:P.accent,abertura:P.splash},null,2)}
}
async function movie(){
 if(!window.MediaRecorder||!HTMLCanvasElement.prototype.captureStream)throw Error('Gravação indisponível. Use o SVG animado.')
 let c=document.createElement('canvas'),r=Math.min(1,1440/Math.max(P.w,P.h));c.width=2*Math.round(P.w*r/2);c.height=2*Math.round(P.h*r/2)
 let stream=c.captureStream(30),rec=new MediaRecorder(stream,{mimeType:'video/webm'}),parts=[]
 let done=new Promise((res,rej)=>{rec.ondataavailable=e=>parts.push(e.data);rec.onstop=()=>res(new Blob(parts,{type:'video/webm'}));rec.onerror=rej})
 try{rec.start();let start=performance.now();for(;;){let t=clamp((performance.now()-start)/(1000*P.seconds),0,1);c.getContext('2d').drawImage(await bitmap(render(false,t).xml,c.width,c.height),0,0);if(t>=1)break;await new Promise(r=>setTimeout(r,24))}await new Promise(r=>setTimeout(r,180));rec.stop();return await done}finally{stream.getTracks().forEach(t=>t.stop())}
}
async function output(k){
 if(busy)return;busy=true
 try{
 let {w,h,xml}=render(),data,ext=k,name=filename()+'-'+tabs[mode]
 $('message').textContent='Preparando arquivo…'
 switch(k){
 case 'svg':data=xml;break
 case 'png':data=await png(xml,w,h);break
 case 'lottie':data=await lottie();ext='json';break
 case 'animated':data=render(false,1,true).xml;ext='svg';name+='-animada';break
 case 'webm':data=await movie();break
 case 'code':data=await zip(codeFiles());ext='zip';name+='-codigo';break
 case 'pack':data=await iconPack(xml);ext='zip';break
 case 'atlas':let files={'sprites.png':await png(xml,w,h),'sprites.svg':xml,'sprites.json':JSON.stringify({image:'sprites.png',width:w,height:h,frames:atlas().frames},null,2)}
 for(let k of P.icons)files['icones/'+k+'.svg']=svg(P.tile,P.tile,iconDraw(k,0,0,P.tile,0,P.plate))
 data=await zip(files);ext='zip';break
 }
 saveBlob(data,name+'.'+ext,ext==='svg'?'image/svg+xml':'application/octet-stream');closeBox(true);toast('Arquivo gerado')
 }catch(e){$('message').textContent=e.message}finally{busy=false}
}
function exportDialog(){
 let opts=[['png','PNG'],['svg','SVG'],...[ [['code','HTML, CSS e React (ZIP)']],[],[['animated','SVG animado'],['webm','Vídeo WebM'],['lottie','Lottie JSON']],[['pack','ICO, ICNS e 11 PNGs (ZIP)']],[['atlas','PNG, SVG, JSON e ícones (ZIP)']] ][mode]]
 box('Exportar • '+tabs[mode],`<p>${esc(P.name)} · ${render().w} × ${render().h} px</p>${opts.map(([k,v])=>`<button class="full" onclick="output('${k}')">${glyph('Baixar')}${v}</button>`).join('')}<p id="message" role="status"></p>`)
}
