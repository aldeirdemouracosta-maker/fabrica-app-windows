const validPath=s=>typeof s==='string'&&s.length<=4096&&/^[Mm][0-9MmLlHhVvCcSsQqTtAaZz., +\-\n]+$/.test(s)&&s.match(/\d/g)?.length>1
const tabs=['Interface','Mockup','Abertura','Ícones','Sprites'],types=['Texto','Forma','Círculo','Botão','Ícone','Paisagem','Imagem']
const palette=c=>/^#[a-f\d]{6}$/i.test(c),isImage=s=>typeof s==='string'&&s.length<7000000&&/^data:image\/(png|jpeg|webp);base64,[a-z0-9+/=]+$/i.test(s)
function clean(p){
 if(p.version!==1||!Array.isArray(p.layers)||p.layers.length>180)throw Error('Projeto inválido ou incompatível.')
 let q=preset(3)
 q.name=String(p.name||'Projeto').slice(0,48)
 for(let k of ['bg','accent','splash','back'])if(palette(p[k]))q[k]=String(p[k])
 for(let [k,a,b] of [['w',64,3840],['h',64,3840],['tile',16,256],['cols',1,10],['seconds',1,8],['round',0,50],['stroke',.5,5]])q[k]=num(p[k],a,b,q[k])
 for(let k of ['w','h','cols','tile'])q[k]=Math.round(q[k])
 for(let k of ['plate','states','filled'])if(typeof p[k]==='boolean')q[k]=p[k]
 for(let [k,arr] of Object.entries({logo:[...names,'Vetor','Pixel'],symbol:[...names,'Vetor','Pixel'],device:['Notebook','Celular','Janela'],motion:['Surgir','Girar','Pulsar']}))if(arr.includes(p[k]))q[k]=p[k]
 if(validPath(p.vector))q.vector=p.vector;
 if(typeof p.pixels==='string'&&/^[01]{144}$/.test(p.pixels))q.pixels=p.pixels
 if(Array.isArray(p.icons)&&p.icons.length)q.icons=[...new Set(p.icons.filter(k=>[...names,'Vetor','Pixel'].includes(k)))].slice(0,24)
 if(!q.pixels.includes('1')){
 q.icons=q.icons.filter(k=>k!=='Pixel')
 if(q.symbol==='Pixel')q.symbol='Casa'
 if(q.logo==='Pixel')q.logo='Música'
 }
 if(!q.icons.length)q.icons=['Casa']
 q.layers=p.layers.map(o=>{
 if(!types.includes(o.type)||o.type==='Imagem'&&!isImage(o.text))throw Error('Camada inválida.')
 let s=o.type==='Imagem'?o.text:String(o.text??'').slice(0,300)
 if(o.type==='Ícone'&&![...names,'Vetor','Pixel'].includes(s))s='Casa'
 return {...layer(o.type,num(o.x,-4000,4000,0),num(o.y,-4000,4000,0),num(o.w,1,5000,120),num(o.h,1,5000,40),palette(o.c)?String(o.c):ink,s,num(o.size,1,500,20),num(o.r,0,2500,0)),bold:o.bold!==false,hidden:!!o.hidden,fg:palette(o.fg)?String(o.fg):'#ffffff',alpha:num(o.alpha,0,100,100)}
 });return q
}
let P=preset(),mode=0,sel=-1,z=1,scale=1,busy=false,undo=[],redo=[],drag=null,run=0,noticeTimer,dirty=false
const storeKey='lvcp.design.1',btn=(s,call,ic='',cls='',off=false)=>`<button class="${cls}" title="${s}" aria-label="${s}" onclick="${call}" ${off?'disabled':''}>${ic?glyph(ic):''}<span>${s}</span></button>`,tool=(s,call,ic,off=false)=>`<button class="bare" title="${s}" aria-label="${s}" onclick="${call}" ${off?'disabled':''}>${glyph(ic)}</button>`
function toast(s){$('notice').textContent=s;$('notice').style.display='block';clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$('notice').style.display='none',3000)}
function box(s,html){$('title').textContent=s;$('content').innerHTML=html;$('modal').showModal()}
function closeBox(){if(busy&&!arguments.length)return;$('modal').close()}
if(!desktop)try{let saved=localStorage.getItem(storeKey);if(saved)P=clean(JSON.parse(saved))}catch{}
function persist(){dirty=true;if(desktop){schedule();return}try{localStorage.setItem(storeKey,JSON.stringify(P))}catch{toast('Sem espaço local. Salve uma cópia em arquivo.')}}
function checkpoint(){undo.push(copy(P));if(undo.length>45)undo.shift();redo=[]}
function change(f){checkpoint();f();persist();refresh()}
function historyStep(back){let a=back?undo:redo,b=back?redo:undo;if(a.length){b.push(P);P=a.pop();sel=-1;persist();refresh()}}
function save(){let doc=JSON.stringify(P);if(new Blob([doc]).size>64000000)return toast('O projeto excede 64 MB. Remova imagens antes de salvar.');saveBlob(doc,filename()+'.forge','application/json');dirty=false;toast('Projeto exportado em .forge')}
function start(i){change(()=>{P=preset(i);mode=0;sel=-1;z=1});closeBox()}
function newProject(){box('Novo projeto','<p>Você pode desfazer a troca com Ctrl+Z. Salve uma cópia para guardar o projeto atual.</p>'+['Aurora · Música','Trilhas · Educação','Acesso · Login','Tela em branco'].map((s,i)=>btn(s,`start(${i})`,['Música','Livro','Perfil','Mais'][i],'full')).join(''))}
function go(i){mode=i;z=1;refresh()}
function pick(i){sel=i;refresh()}
function add(k){
 if(P.layers.length>=180)return toast('Limite de 180 camadas.')
 if(k==='Imagem')return $('picture').click()
 let w=Math.round(Math.min(220,P.w*.65)),h=Math.round(Math.min(72,P.h*.24))
 if(['Círculo','Ícone'].includes(k))w=h
 change(()=>{P.layers.push(layer(k,Math.round((P.w-w)/2),Math.round((P.h-h)/2),w,h,k==='Texto'?ink:P.accent,({Texto:'Novo texto',Botão:'Continuar',Ícone:P.symbol})[k]||'',Math.max(10,Math.min(24,w/6))));sel=P.layers.length-1})
}
async function insertImage(file){
 if(!file||file.size>16000000||P.layers.length>=180)throw Error('Imagem grande demais ou limite de camadas atingido.')
 let img=await createImageBitmap(file),c=document.createElement('canvas'),r=Math.min(1,1800/Math.max(img.width,img.height))
 c.width=img.width*r;c.height=img.height*r;c.getContext('2d').drawImage(img,0,0,c.width,c.height);img.close()
 let src=c.toDataURL('image/png');if(!isImage(src))src=c.toDataURL('image/webp',.89)
 if(!isImage(src))throw Error('Reduza a imagem.')
 let f=Math.min(P.w/c.width,P.h/c.height)*.8,w=Math.round(c.width*f),h=Math.round(c.height*f)
 change(()=>{P.layers.push(layer('Imagem',Math.round((P.w-w)/2),Math.round((P.h-h)/2),w,h,ink,src));sel=P.layers.length-1;mode=0;z=1})
}
$('picture').onchange=async e=>{try{if(e.target.files[0])await insertImage(e.target.files[0])}catch(e){toast(e.message)}e.target.value=''}
$('load').onchange=async e=>{try{let f=e.target.files[0];if(!f)return;if(f.size>64000000)throw Error('Arquivo acima de 64 MB.');let p=clean(JSON.parse(await f.text()));change(()=>{P=p;sel=-1;mode=0;z=1})}catch{toast('Não foi possível abrir. Use um arquivo .forge válido.')}finally{e.target.value=''}}
function op(a){
 if(sel<0)return
 if(a==='copy'&&P.layers.length>=180)return toast('Limite de camadas.')
 change(()=>{let l=P.layers,o=l[sel]
 if(a==='del'){l.splice(sel,1);sel=-1}
 else if(a==='copy'){l.push({...o,x:o.x+10,y:o.y+10});sel=l.length-1}
 else if(a==='center'){o.x=Math.round((P.w-o.w)/2);o.y=Math.round((P.h-o.h)/2)}
 else{let n=clamp(sel+a,0,l.length-1);l.splice(n,0,l.splice(sel,1)[0]);sel=n}})
}
function prop(k,v,obj=false){change(()=>{let o=obj?P.layers[sel]:P;if(k==='accent'&&!obj){P.layers.forEach(l=>{if(l.c===P.accent)l.c=v})}o[k]=v;P=clean(P)})}
function field(s,k,type='number',obj=false,step=1){
 let v=(obj?P.layers[sel]:P)[k],b=`onchange="prop('${k}',this.${type==='checkbox'?'checked':'value'},${obj})"`
 return `<label>${s}${Array.isArray(type)?`<select ${b}>${type.map(i=>`<option ${v===i?'selected':''}>${i}</option>`).join('')}</select>`:`<input type="${type}" ${b} step="${step}" value="${esc(v)}" ${type==='checkbox'&&v?'checked':''}>`}</label>`
}
const pair=(...items)=>'<div class="fields">'+items.join('')+'</div>',swatches=(k,obj=false)=>`<div class="line">${colors.map(v=>`<button class="swatch" style="background:${v}" title="${v}" aria-label="${v}" onclick="prop('${k}','${v}',${obj})"></button>`).join('')}</div>`
function contrast(a,b){let f=s=>s.slice(1).match(/../g).reduce((t,h,i)=>{let v=parseInt(h,16)/255;return t+[.2126,.7152,.0722][i]*(v<=.04045?v/12.92:((v+.055)/1.055)**2.4)},.05),v=f(a)/f(b);return `<p>Contraste das cores · ${Math.max(v,1/v).toFixed(2)} ∶ 1</p>`}
function inspector(){
 let o=P.layers[sel],F=(s,k,t)=>field(s,k,t,true)
 if(!o)return '<h3>Prancheta</h3>'+pair(field('Largura','w'),field('Altura','h'))+'<hr>'+pair(field('Fundo','bg','color'),field('Destaque','accent','color'))+swatches('accent')+'<hr><p>Escolha uma camada na tela ou na lista. Arraste para mover e use a alça no canto para redimensionar.</p>'
 let t=['Texto','Botão'].includes(o.type)
 return `<div class="line"><b>${o.type}</b>${btn('Prancheta','pick(-1)','','bare')}</div><hr>`+pair(F('X','x'),F('Y','y'),F('Largura','w'),F('Altura','h'))+'<hr>'+(t?F('Conteúdo','text','text')+pair(F('Tamanho','size'),F('Negrito','bold','checkbox')):'')+(o.type==='Ícone'?F('Símbolo','text',[...names,'Vetor',...(P.pixels.includes('1')?['Pixel']:[])]):'')+pair(...(o.type==='Imagem'?[]:[F('Cor','c','color')]),F('Opacidade %','alpha'),...(['Forma','Botão'].includes(o.type)?[F('Raio','r')]:[]),...(o.type==='Botão'?[F('Letra','fg','color')]:[]))+(o.type==='Imagem'?'':'<br>'+swatches('c',true))+(t?contrast(o.type==='Texto'?P.bg:o.fg,o.c):'')+'<hr>'+pair(btn('Subir','op(1)','','',sel===P.layers.length-1),btn('Descer','op(-1)','','',sel===0))+btn('Centralizar',`op('center')`,'','full')
}
function toggle(k){
 if(k==='Pixel'&&!P.pixels.includes('1'))return pixelBox()
 if(mode===3)prop('symbol',k)
 else if(mode===2)prop('logo',k)
 else if(P.icons.includes(k)){if(P.icons.length>1)prop('icons',P.icons.filter(x=>x!==k));else toast('Mantenha ao menos um ícone.')}
 else if(P.icons.length<24)prop('icons',[...P.icons,k]);else toast('Escolha até 24 ícones.')
}
function icons(){
 return '<h3>Símbolos</h3><div class="icons">'+[...names,'Vetor','Pixel'].map(k=>`<button aria-label="${k}" title="${k}" class="${(mode===4?P.icons.includes(k):k===(mode===2?P.logo:P.symbol))?'active':''}" onclick="toggle('${k}')">${k==='Pixel'&&!P.pixels.includes('1')?'12²':glyph(k,'currentColor',22,0,0,P.stroke,'none',P.pixels)}</button>`).join('')+'</div>'+btn('Editar vetor','pathBox()','Lápis','full')+btn('Desenhar ícone','pixelBox()','Lápis','full')
}
function pathBox(){
 box('Ícone vetorial', '<p>Cole o atributo d de um caminho SVG de 24 × 24. O projeto guarda um vetor personalizado.</p><textarea id="pathInput" rows="4">'+esc(P.vector)+'</textarea><p id="message"></p>'+btn('Aplicar vetor', 'useVector()', '', 'primary full'))
}
function useVector(value){
 let s=(value||$('pathInput').value).trim()
 if(!validPath(s)){$('message').textContent='Caminho inválido. Comece com M e use apenas comandos SVG e números.';return}
 change(()=>{P.vector=s;P.symbol='Vetor';if(value)mode=3;if(mode===2)P.logo='Vetor';if(mode===4&&!P.icons.includes('Vetor'))P.icons=[...P.icons.slice(0,23),'Vetor'];z=1});closeBox()
}
function pixelBox(){
 box('Desenho em pixels',`<p>Marque os quadrados do seu ícone de 12 × 12. O projeto guarda um desenho personalizado.</p><div class="pixels">${[...P.pixels].map((v,i)=>`<button aria-label="Pixel ${i+1}" aria-pressed="${v==='1'}" style="background:${v==='1'?P.accent:'white'}" onclick="this.setAttribute('aria-pressed',this.getAttribute('aria-pressed')!=='true');this.style.background=this.getAttribute('aria-pressed')==='true'?P.accent:'white'"></button>`).join('')}</div>`+btn('Aplicar desenho','applyPixel()','','primary full'))
}
function applyPixel(){
 let s=Array.from(document.querySelectorAll('.pixels button'),b=>b.getAttribute('aria-pressed')==='true'?1:0).join('')
 if(!s.includes('1'))return
 change(()=>{P.pixels=s;P.symbol='Pixel';if(mode===2)P.logo='Pixel';if(mode===4&&!P.icons.includes('Pixel'))P.icons=[...P.icons.slice(0,23),'Pixel']});closeBox()
}
function panels(){
 let left,right,theme=pair(field('Fundo','bg','color'),field('Destaque','accent','color'))+swatches('accent')
 if(mode===0){
 left='<h3>Inserir</h3>'+pair(...['Texto','Forma','Botão','Ícone','Imagem','Círculo'].map((k,i)=>btn(k,`add('${k}')`,['Texto','Forma','Play','Estrela','Imagem','Círculo'][i])))+'<hr><h3>Camadas · '+P.layers.length+'</h3>'+P.layers.map((o,i)=>`<div class="line">${btn(['Texto','Botão'].includes(o.type)?esc(o.text||o.type):o.type==='Ícone'?o.text:o.type,`pick(${i})`,({Botão:'Play',Paisagem:'Imagem',Ícone:'Estrela'})[o.type]||o.type,'layer '+(i===sel?'active':''))}${tool(o.hidden?'Mostrar':'Ocultar',`change(()=>P.layers[${i}].hidden=!P.layers[${i}].hidden)`,o.hidden?'Oculto':'Olho')}</div>`).reverse().join('')
 right=inspector()
 }else if(mode===1){
 left='<h3>Dispositivo</h3>'+['Notebook','Celular','Janela'].map((v,i)=>btn(v,`prop('device','${v}')`,['Tela','Celular','Grade'][i],'full '+(P.device===v?'active':''))).join('')+'<hr><p>A moldura se adapta à proporção da sua prancheta.</p>'
 right='<h3>Apresentação</h3>'+field('Cor externa','back','color')+swatches('back')+'<hr>'+btn('Editar interface','go(0)','Tela','full')
 }else if(mode===2){
 left=icons();right='<h3>Abertura</h3>'+field('Nome','name','text')+pair(field('Fundo','splash','color'),field('Marca','accent','color'))+field('Movimento','motion',['Surgir','Girar','Pulsar'])+field('Segundos','seconds','number',false,.5)+btn('Reproduzir','play()','Play','primary full')+'<hr>'+pair(field('Largura','w'),field('Altura','h'))+contrast('#ffffff',P.splash)
 }else{
 left=icons();right='<h3>'+(mode===3?'Ícone do aplicativo':'Folha de sprites')+'</h3>'+theme+'<hr>'+field('Espessura','stroke','number',false,.2)+pair(field('Fundo visível','plate','checkbox'),field('Preencher','filled','checkbox'))+field('Raio em %','round')+(mode===4?pair(field('Célula (px)','tile'),field('Colunas','cols'))+field('Três estados','states','checkbox')+'<p>Normal, ativo e inativo. Clique nos símbolos à esquerda para montar a seleção.</p>':btn('Usar na abertura',`prop('logo',P.symbol);go(2)`,'Play','full'))
 }
 $('left').innerHTML=left;$('right').innerHTML=right
}
function refresh(){
 run++;$('project').value=P.name
 $('modes').innerHTML=tabs.map((s,i)=>btn(s,`go(${i})`,['Tela','Celular','Play','Estrela','Grade'][i],i===mode?'active':'')).join('')
 $('tools').innerHTML=tool('Desfazer','historyStep(true)','Desfazer',!undo.length)+tool('Refazer','historyStep(false)','Refazer',!redo.length)+'<i class="sep"></i>'+(mode===0?tool('Duplicar',`op('copy')`,'Duplicar',sel<0)+tool('Excluir',`op('del')`,'Excluir',sel<0)+'<i class="sep"></i>'+btn('Prancheta','pick(-1)','Grade'):btn('Interface','go(0)','Tela'))+btn('Exportar','exportDialog()','Baixar')
 panels();paint()
}
function paint(t=1){
 let v=$('viewport'),b=$('board'),{w,h,xml}=render(true,t),pad=innerWidth<=850?30:54
 scale=Math.max(.001,Math.min((v.clientWidth-pad)/w,(v.clientHeight-pad)/h))*z
 b.style.width=w*scale+'px';b.style.height=h*scale+'px';b.innerHTML=xml
 let o=P.layers[sel];if(o&&!o.hidden&&mode===0)b.insertAdjacentHTML('beforeend',`<div class="pick" style="left:${o.x*scale}px;top:${o.y*scale}px;width:${o.w*scale}px;height:${o.h*scale}px"><div class="handle"></div></div>`)
 $('info').textContent=`${w} × ${h} px   ·   ${tabs[mode]}`
 $('zoom').innerHTML=btn('−','zoom(.8)')+btn(Math.round(scale*100)+'%','zoom(0)')+btn('+','zoom(1.25)')+btn('Ajustar','zoom(0)')
}
function zoom(k){z=k?clamp(z*k,.2,5):1;paint()}
function play(){const stamp=++run,start=performance.now();function step(){if(run!==stamp)return;let t=Math.min((performance.now()-start)/(1000*P.seconds),1);paint(t);if(t<1)requestAnimationFrame(step)}step()}
$('board').onpointerdown=e=>{
 if(mode||e.button!==0)return
 let handle=e.target.classList.contains('handle'),g=e.target.closest('[data-i]')
 if(!handle&&!g)return pick(-1)
 if(!handle)sel=+g.dataset.i
 drag={x:e.clientX,y:e.clientY,o:{...P.layers[sel]},handle};$('board').setPointerCapture(e.pointerId);refresh()
}
$('board').onpointermove=e=>{
 if(!drag)return
 let dx=Math.round((e.clientX-drag.x)/scale),dy=Math.round((e.clientY-drag.y)/scale)
 if(!drag.moved){if(!dx&&!dy)return;checkpoint();drag.moved=true}
 let o=P.layers[sel],a=drag.o
 if(drag.handle){o.w=clamp(a.w+dx,4,5000);o.h=clamp(a.h+dy,4,5000)}
 else{o.x=clamp(a.x+dx,4-o.w,P.w-4);o.y=clamp(a.y+dy,4-o.h,P.h-4)}
 paint()
}
$('board').onlostpointercapture=$('board').onpointerup=$('board').onpointercancel=()=>{if(drag?.moved){persist();refresh()}drag=null}
$('project').onchange=e=>prop('name',e.target.value.trim()||'Projeto')
$('filebar').innerHTML=tool('Novo','newProject()','Mais')+tool('Abrir',"$('load').click()",'Pasta')+tool('Salvar','save()','Salvar')+(desktop?btn('Acervo','showLibrary()','Camadas','bare'):'')
$('top').innerHTML=tool('Ajuda','help()','Livro')+btn('Assistente IA','aiBox()','IA')+btn('Exportar','exportDialog()','Baixar','primary')
function help(){box('Guia rápido',`<p>Use + para escolher um modelo. A pasta abre projetos .forge e o disquete baixa uma cópia. Ctrl+S salva, Ctrl+Z desfaz e Ctrl+Y refaz.</p><p>Selecione e arraste objetos. Use as setas para mover, Shift para passos de dez, Delete para remover. O botão Prancheta mostra as cores gerais. Alterar o destaque substitui camadas da mesma cor.</p><p>Monte os sprites clicando nos símbolos. O menu Exportar muda conforme a aba.</p><p>Na versão desktop, o rascunho é salvo no acervo do computador. No HTML, depende do espaço no navegador. Salve o arquivo antes de encerrar a sessão local ou limpar o navegador.</p><p>O assistente requer o iniciador desktop e um servidor de IA. O editor funciona sem conexão.</p>`)}
document.addEventListener('keydown',e=>{
 if($('modal').open||drag||/INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return
 let k=e.key.toLowerCase()
 if(e.ctrlKey||e.metaKey){if(['s','z','y','d'].includes(k)){e.preventDefault();if(k==='s')save();else if(k==='d'){if(!mode)op('copy')}else historyStep(k==='z'&&!e.shiftKey)}return}
 if(mode||sel<0)return
 if(k==='delete')op('del');if(k==='escape')pick(-1)
 if(k.startsWith('arrow')){e.preventDefault();let d=e.shiftKey?10:1;change(()=>{let o=P.layers[sel];o.x=clamp(o.x+(k==='arrowleft'?-d:k==='arrowright'?d:0),1-o.w,P.w-1);o.y=clamp(o.y+(k==='arrowup'?-d:k==='arrowdown'?d:0),1-o.h,P.h-1)})}
})
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true}})
new ResizeObserver(()=>paint()).observe($('viewport'));refresh();recover()
