const $=id=>document.getElementById(id), esc=s=>String(s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g,'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),copy=structuredClone, clamp=(n,a,b)=>Math.min(b,Math.max(a,n)),num=(n,a,b,d=a)=>Number.isFinite(+n)?clamp(+n,a,b):d
const paths={
 Casa:'M3 10L12 3 21 10V21H15V14H9V21H3Z',Busca:'M16 16L22 22M18 10A8 8 0 1 1 2 10A8 8 0 1 1 18 10',Favorito:'M12 21L3 12C-2 4 7 0 12 6C17 0 26 4 21 12Z',Estrela:'M12 2L15 9 22 9 17 14 19 22 12 18 5 22 7 14 2 9 9 9Z',
 Música:'M9 18V5L21 2V15M9 18A3.5 3 0 1 1 2 18A3.5 3 0 1 1 9 18M21 15A3.5 3 0 1 1 14 15A3.5 3 0 1 1 21 15',Play:'M6 3L21 12 6 21Z',Pausa:'M6 4H10V20H6ZM15 4H19V20H15Z',Volume:'M3 9H7L12 5V19L7 15H3ZM16 8Q20 12 16 16M19 5Q25 12 19 19',
 Perfil:'M17 7A5 5 0 1 1 7 7A5 5 0 1 1 17 7M3 22C3 11 21 11 21 22',Pasta:'M2 6V20H22V7H11L9 4H2Z',Salvar:'M3 3H17L21 7V21H3ZM7 3V9H16V3M7 21V14H17V21',Baixar:'M12 2V16M6 10L12 16 18 10M3 16V21H21V16',
 Imagem:'M3 3H21V21H3ZM3 17L9 11 14 16 17 13 21 17M17 8A2 2 0 1 1 13 8A2 2 0 1 1 17 8',Camadas:'M2 7L12 2 22 7 12 12ZM2 12L12 17 22 12M2 17L12 22 22 17',Grade:'M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z',Tela:'M2 3H22V17H2ZM12 17V21M7 21H17',
 Nuvem:'M7 19C-1 19 0 9 6 9C6 1 19 1 19 10C25 10 24 19 18 19Z',Raio:'M14 2L3 14H11L10 22 21 9H13Z',Sol:'M17 12A5 5 0 1 1 7 12A5 5 0 1 1 17 12M12 1V3M12 21V23M1 12H3M21 12H23M4 4L6 6M18 18L20 20M4 20L6 18M18 6L20 4',Lua:'M21 15A10 10 0 0 1 9 3A10 10 0 1 0 21 15Z',
 Seta:'M3 12H21M13 4L21 12 13 20',Mais:'M12 4V20M4 12H20',Texto:'M4 7V4H20V7M12 4V20M8 20H16',Forma:'M4 4H20V20H4Z',Círculo:'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12',Celular:'M6 2H18V22H6ZM11 19H13',IA:'M10 3Q10 12 2 13Q10 13 10 22Q11 13 19 13Q11 12 10 3ZM19 2V8M16 5H22',Desfazer:'M8 3L2 9 8 15M2 9H15Q22 9 21 16Q20 21 12 21',Refazer:'M16 3L22 9 16 15M22 9H9Q2 9 3 16Q4 21 12 21',Duplicar:'M8 8H21V21H8ZM5 16H3V3H16V5',Excluir:'M3 6H21M9 6V3H15V6M5 6L6 21H18L19 6M10 10V17M14 10V17',Olho:'M1 12Q12 -4 23 12Q12 28 1 12ZM15 12A3 3 0 1 1 9 12A3 3 0 1 1 15 12',Oculto:'M3 3L21 21M2 12Q12 -2 22 12Q12 26 2 12',Abrir:'M4 12V20H20V12M12 16V2M6 8L12 2 18 8',Feito:'M3 12L9 18 21 5',Livro:'M12 6Q8 3 2 4V19Q8 18 12 21Q16 18 22 19V4Q16 3 12 6V21',Relógio:'M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M12 6V12L16 15',Gráfico:'M3 20H21M6 16V9M12 16V3M18 16V12',Lápis:'M3 21L4 15 17 2 22 7 9 20ZM14 5L19 10'}
const names=Object.keys(paths), colors=['#7855ed','#fc7050','#179e86','#356ce5','#e73982','#191a27'], bg='#f7f6fc', ink='#212037'
function glyph(k,c='currentColor',size=18,x=0,y=0,stroke=1.8,fill='none',pixels=''){
 const d=k==='Vetor'?P.vector:k==='Pixel'?Array.from(pixels,(v,i)=>v==='1'?`M${2*(i%12)} ${2*Math.floor(i/12)}h2v2h-2Z`:'').join(''):paths[k]
 return `<svg x="${x}" y="${y}" width="${size}" height="${size}" viewBox="0 0 24 24"><path d="${d}" stroke="${c}" stroke-width="${k==='Pixel'?0:stroke}" stroke-linejoin="round" stroke-linecap="round" fill="${k==='Pixel'?c:fill}"/></svg>`
}
const rect=(x,y,w,h,c,r=0)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${c}"/>`
const txt=(s,x,y,f,c,b=500,a='start')=>`<text x="${x}" y="${y}" fill="${c}" font-size="${f}" font-weight="${b}" text-anchor="${a}">${esc(s)}</text>`
const svg=(w,h,body)=>`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" font-family="Arial, sans-serif">${body}</svg>`
function art(i,c){
 let stars='',lines=''
 for(let j=1;j<60;j++){stars+=`<circle cx="${j*137%760}" cy="${j*j*17%161}" r="${j%3*.43+.25}" fill="#fff" opacity=".7"/>`;lines+=`<path fill="none" stroke="#fff" stroke-opacity=".31" stroke-width=".85" d="M0 ${185+j*2} C280 ${93+j*4},370 ${385-j*2},550 ${160+j*2} S800 ${140+j},820 65"/>`}
 return `<defs><linearGradient id="g${i}" x1="0" y1="0" x2=".97" y2=".3"><stop stop-color="#211457"/><stop offset=".53" stop-color="${c}"/><stop offset="1" stop-color="#ff99ac"/></linearGradient><linearGradient id="s${i}" x2="0" y2="1"><stop stop-color="#fff4b8"/><stop offset="1" stop-color="#ff647b"/></linearGradient><clipPath id="cl${i}">${rect(0,0,760,260,'white',24)}</clipPath></defs><g clip-path="url(#cl${i})">${rect(0,0,760,260,`url(#g${i})`)}${stars}<circle cx="564" cy="126" r="92" fill="url(#s${i})"/><path fill="#ed6ba7" d="M260 260L493 149 542 160 636 108 667 120 760 78V260Z"/><path fill="#a648ca" d="M260 260L482 168 552 186 672 127 703 138 760 110V260Z"/><path fill="#5531ae" d="M0 160Q190 130 370 216T760 109V260H0Z"/><path fill="#251754" d="M0 182C200 104 382 326 574 212S700 200 760 145V260H0Z"/>${lines}</g>`
}
function layer(type,x,y,w,h,c,text='',size=24,r=12){return {type,x,y,w,h,c,text,size,r,fg:'#ffffff',alpha:100,bold:true,hidden:false}}
function preset(k=0){
 let p={version:1,name:'Aurora',w:1040,h:670,bg,accent:colors[0],layers:[],device:'Notebook',back:'#c9c1f8',logo:'Música',splash:'#241842',motion:'Surgir',seconds:2,icons:names.slice(0,12),vector:'M12 2L22 8V16L12 22 2 16V8ZM2 8L12 14 22 8M12 14V22',pixels:'0'.repeat(144),stroke:1.8,tile:64,cols:4,states:true,filled:false,symbol:'Casa',round:22,plate:true}
 let add=(...a)=>p.layers.push(layer(...a)),T=(x,y,w,h,s,f,c=ink)=>add('Texto',x,y,w,h,c,s,f),I=(x,y,s,k,c=p.accent)=>add('Ícone',x,y,s,s,c,k),B=(x,y,w,h,s,c=p.accent)=>add('Botão',x,y,w,h,c,s,17,h/2)
 if(k===0){
 add('Forma',0,0,216,670,'#ffffff','',24,0);I(29,35,33,'Música');T(73,32,133,40,'Aurora',30)
 ;['Início','Explorar','Favoritas','Recentes','Coleções'].forEach((s,i)=>{let y=128+i*60,c=i?'#74718b':p.accent;if(!i)add('Forma',17,117,182,48,'#eee9ff');I(35,y+2,22,['Casa','Busca','Favorito','Relógio','Pasta'][i],c);T(74,y,130,26,s,16,c)})
 I(35,601,24,'Perfil');T(73,600,130,26,'Meu perfil',16)
 T(254,32,400,50,'Para você',34);I(914,46,24,'Busca',ink);I(960,46,24,'Grade',ink)
 add('Paisagem',254,108,748,256,p.accent);T(294,149,270,21,'PLAYLIST  •  EM DESTAQUE',13,'#ffe0ea');T(291,180,396,69,'Noite solar',56,'#ffffff');B(293,272,147,44,'▷   Ouvir agora','#ffffff');p.layers.at(-1).fg='#352658'
 T(254,391,400,42,'Mais ouvidas',25)
 ;['Horizonte','Maré alta','Novo ciclo'].forEach((s,i)=>{let y=451+i*65;add('Forma',254,y,48,48,[p.accent,'#ff785a','#209e99'][i]);I(266,y+12,24,['Lua','Sol','Raio'][i],'#ffffff');T(322,y,250,48,s,18);T(598,y,170,48,['Luna','Orla','Violeta'][i],15,'#756f87');T(857,y,66,48,['3:48','4:26','2:51'][i],15,'#756f87');I(966,y+14,20,'Play')})
 }else if(k===1){
 Object.assign(p,{name:'Trilhas',w:390,h:800,device:'Celular',accent:colors[2],logo:'Livro',splash:'#064b45',back:'#9bdfcd'})
 T(26,44,295,48,'Minhas trilhas',29);I(335,55,24,'Perfil');add('Paisagem',24,114,342,165,p.accent);T(25,300,330,45,'Escolha uma aula',21)
 ;['Geometria','Astronomia','Arte e cultura','Tecnologia'].forEach((s,i)=>{let y=365+i*74;add('Forma',24,y,342,62,'#ffffff');I(42,y+17,28,['Grade','Lua','Imagem','Tela'][i]);T(88,y,220,62,s,17);I(319,y+21,20,'Seta')});B(24,697,342,58,'Continuar estudos')
 }else if(k===2){
 Object.assign(p,{name:'Acesso',w:480,h:640,device:'Celular',logo:'Raio',bg:'#ffffff'});I(210,58,60,'Raio');T(80,149,345,57,'Boas-vindas',40)
 ;['E-mail','Senha'].forEach((s,i)=>{T(54,240+i*103,330,30,s,17);add('Forma',54,276+i*103,372,55,bg)});B(54,477,372,58,'Entrar')
 }else{p.name='Sem título';p.bg='#ffffff'}
 return p
}
function draw(o,i){
 let {w,h,c,text:s,size:f,fg,r}=o
 switch(o.type){
 case 'Texto':return `<svg width="${w}" height="${h}" overflow="hidden">${txt(s,0,h/2+f*.345,f,c,o.bold?700:400)}</svg>`
 case 'Botão':return rect(0,0,w,h,c,r)+`<svg width="${w}" height="${h}" overflow="hidden">${txt(s,w/2,h/2+f*.34,f,fg,o.bold?700:400,'middle')}</svg>`
 case 'Círculo':return `<ellipse cx="${w/2}" cy="${h/2}" rx="${w/2}" ry="${h/2}" fill="${c}"/>`
 case 'Ícone':return glyph(s,c,Math.min(w,h),0,0,P.stroke,'none',P.pixels)
 case 'Imagem':return `<image href="${s}" width="${w}" height="${h}" preserveAspectRatio="xMidYMid meet"/>`
 case 'Paisagem':return `<g transform="scale(${w/760} ${h/260})">${art(i,c)}</g>`
 default:return rect(0,0,w,h,c,r)
 }
}
function scene(edit=false){
 return rect(0,0,P.w,P.h,P.bg)+P.layers.map((o,i)=>o.hidden?'':`<g ${edit?`data-i="${i}"`:''} transform="translate(${o.x} ${o.y})" opacity="${o.alpha/100}">${draw(o,i)}${edit?rect(0,0,o.w,o.h,'transparent'):''}</g>`).join('')
}
function iconDraw(k,x,y,n,state=0,plate=false){
 let c=state===1?'#ffffff':P.accent,pad=plate?.2*n:n*.14
 return `<g opacity="${state===2?.36:1}">${plate||state===1?rect(x+1,y+1,n-2,n-2,state===1?P.accent:P.bg,n*P.round/100):''}${glyph(k,c,n-2*pad,x+pad,y+pad,P.stroke,P.filled?c:'none',P.pixels)}</g>`
}
function atlas(){
 let list=P.icons.flatMap(k=>(P.states?['normal','ativo','inativo']:['normal']).map((s,state)=>({k,s,state}))),w=P.tile*P.cols,h=P.tile*Math.ceil(list.length/P.cols),frames={}
 let body=list.map(({k,s,state},i)=>{let x=i%P.cols*P.tile,y=Math.floor(i/P.cols)*P.tile;frames[k+'-'+s]={x,y,w:P.tile,h:P.tile};return iconDraw(k,x,y,P.tile,state,P.plate)}).join('')
 return {w,h,body,frames}
}
function motion(t){let a=clamp(t/.68,0,1),ease=1-(1-a)**3;return [ease,P.motion==='Girar'?360*(ease-1):0,P.motion==='Pulsar'?1+.1*Math.sin(t*Math.PI*4)*(1-t):.6+.4*ease,P.motion==='Surgir'?65*(1-ease):0]}
function render(edit=false,t=1,animated=false){
 let {w,h}=P,body=''
 if(mode===0)body=scene(edit)
 if(mode===1){
 let mobile=P.device==='Celular',laptop=P.device==='Notebook',pad=Math.round(Math.max(w,h)*.18),b=Math.max(9,Math.round(Math.min(w,h)*.027)),r=mobile?b*3:b,top=P.device==='Janela'?44:0
 w+=2*(pad+b);h+=2*(pad+b)+top
 body=rect(0,0,w,h,P.back)+rect(pad+5,pad+15,P.w+2*b,P.h+2*b+top,'#00000020',r)+rect(pad,pad,P.w+2*b,P.h+2*b+top,'#191b26',r)
 if(top)body+=['#f06a67','#ffc458','#41d694'].map((c,i)=>`<circle cx="${pad+b+13+20*i}" cy="${pad+top*.65}" r="6" fill="${c}"/>`).join('')
 body+=`<defs><clipPath id="screen">${rect(0,0,P.w,P.h,'white',mobile?2*b:4)}</clipPath></defs><g transform="translate(${pad+b} ${pad+b+top})" clip-path="url(#screen)">${scene()}</g>`
 if(laptop)body+=rect(pad*.55,h-pad-5,w-pad*1.1,2*b,'#c1c2d1',b)+rect(w*.43,h-pad-4,w*.14,b*.7,'#9293a7',5)
 if(mobile)body+=rect(w/2-38,pad+b/2,76,b*1.5,'#191b26',10)
 }
 if(mode===2){
 let n=Math.min(w,h),z=n*.21,f=Math.min(n*.077,w/Math.max(1,P.name.length)*1.5),[a,rot,scale,dy]=motion(t)
 const anim=(type,index)=>animated?`<animateTransform attributeName="transform" type="${type}" dur="${P.seconds}s" fill="freeze" values="${Array.from({length:41},(_,j)=>motion(j/40)[index]).join(';')}"/>`:''
 body=rect(0,0,w,h,P.splash)+`<g transform="translate(${w/2} ${h/2})" opacity="${a}">${animated?`<animate attributeName="opacity" values="0;1;1" dur="${P.seconds}s" fill="freeze"/>`:''}<g transform="translate(0 ${dy})">${animated&&P.motion==='Surgir'?`<animateTransform attributeName="transform" type="translate" values="0 65;0 0;0 0" dur="${P.seconds}s" fill="freeze"/>`:''}<g transform="translate(0 ${-n*.055})"><g transform="rotate(${rot})">${anim('rotate',1)}<g transform="scale(${scale})">${anim('scale',2)}${rect(-z/2,-z/2,z,z,P.accent,z*.28)}${glyph(P.logo,'white',z*.6,-z*.3,-z*.3,P.stroke,'none',P.pixels)}</g></g></g>${txt(P.name,0,n*.16,f,'white',700,'middle')}</g></g>`
 }
 if(mode===3){w=h=512;body=iconDraw(P.symbol,0,0,w,0,P.plate)}
 if(mode===4)({w,h,body}=atlas())
 return {w,h,body,xml:svg(w,h,body)}
}
