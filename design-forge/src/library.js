let revDraft='',draftTimer,chain=Promise.resolve(),saving=0
async function vault(op,slot,rev='',data){
 const response=await fetch('/shelf?op='+op+'&slot='+slot,{method:'POST',headers:{'X-Forge':token,'X-Revision':rev,'Content-Type':'application/json'},body:data})
 if(!response.ok)throw Error((await response.text()).slice(0,160))
 return {rev:response.headers.get('X-Revision'),item:await response.json()}
}
function savedState(s){$('draft').textContent=s}
async function recover(){
 if(!desktop)return
 try{
 let {item,rev}=await vault('read',0);revDraft=rev
 if(!dirty&&item){P=clean(item);refresh();savedState('Rascunho restaurado')}
 if(dirty)schedule()
 }catch{savedState('Use Ctrl+S para salvar')}
}
function schedule(){
 if(!desktop)return
 clearTimeout(draftTimer);savedState('Salvando…')
 let id=++saving
 draftTimer=setTimeout(()=>{
 chain=chain.then(async()=>{
 if(id!==saving||!revDraft)return
 try{
 const data=JSON.stringify(P)
 let res=await vault('write',0,revDraft,data)
 revDraft=res.rev;if(id===saving)savedState('Rascunho salvo')
 }catch(e){savedState('Faça uma cópia');toast(e.message)}
 })
 },240)
}
async function showLibrary(){
 box('Acervo local','<p id="acervo">Lendo projetos…</p>')
 try{
 let slots=await Promise.all(Array.from({length:6},(_,i)=>vault('meta',i+1)))
 if(!$('acervo'))return
 $('content').innerHTML='<p>Seis posições neste computador. O rascunho automático é separado.</p>'+slots.map(({item:v},i)=>{
 const args=`${i+1},'${v.revision}'`
 return `<div class="slot"><div class="grow"><b>${esc(v.name||'Livre')}</b><div class="muted">${v.size?Math.ceil(v.size/1024)+' KB':'Posição '+(i+1)}</div></div>${v.size?btn('Abrir',`editSlot('read',${args})`):''}${btn(v.size?'Substituir':'Guardar',`editSlot('write',${args})`)}${v.size?tool('Excluir',`editSlot('clear',${args})`,'Excluir'):''}</div>`
 }).join('')+'<p id="message" role="status"></p>'
 }catch(e){if($('acervo'))$('acervo').textContent=e.message}
}
async function editSlot(op,n,rev){
 if(op!=='read'&&rev!=='empty'&&!confirm((op==='write'?'Substituir':'Excluir')+' o projeto da posição '+n+'?'))return
 try{
 const {item}=await vault(op,n,rev,op==='write'?JSON.stringify(P):undefined)
 if(op==='read'){let q=clean(item);change(()=>{P=q;mode=0;sel=-1;z=1})}
 closeBox();toast(op==='read'?'Projeto aberto':op==='clear'?'Posição liberada':'Projeto guardado')
 }catch(e){if($('message'))$('message').textContent=e.message}
}
