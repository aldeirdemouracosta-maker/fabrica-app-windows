const token=location.hash.slice(1),desktop=location.hostname==='127.0.0.1'&&/^[a-f0-9]{64}$/.test(token)
let controller,proposal,lastProvider=0,models={},customBase='',draftPrompt=''
const providers=[['Ollama','http://127.0.0.1:11434/v1'],['LM Studio','http://127.0.0.1:1234/v1'],['llama.cpp','http://127.0.0.1:8080/v1'],['Servidor local','http://127.0.0.1:8000/v1'],['API externa compatível','https://api.openai.com/v1'],['ComfyUI local','http://127.0.0.1:8188']]
function aiBox(){
 if(!desktop)return box('Assistente IA','<p>Para conectar modelos, abra o iniciador Design Forge do pacote Windows ou Linux. Guarde o seu projeto em .forge para abri-lo nessa sessão.</p><p>Este arquivo HTML funciona offline e não faz chamadas de IA.</p>')
 box('Assistente IA',`<label>Conexão<select id="provider" onchange="configureAI()">${providers.map(([s],i)=>`<option value="${i}" ${i===lastProvider?'selected':''}>${s}</option>`).join('')}</select></label><div id="settings"></div><label>Descreva o que deseja<textarea id="prompt" rows="3" maxlength="5000" placeholder="Tela de acesso para o aplicativo Jardim, em verde e creme.">${esc(draftPrompt)}</textarea></label><div id="policy"></div><button class="primary full" id="generate" onclick="askAI()">Gerar proposta</button><p role="status" id="message"></p><div id="review"></div>`)
 configureAI()
}
function configureAI(){
 controller?.abort();let i=lastProvider=+$('provider').value,comfy=i===5
 $('settings').innerHTML=`<label>Endereço base<input id="base" value="${esc(i===4&&customBase?customBase:providers[i][1])}" onchange="$('key').value='';if($('approve'))$('approve').checked=false"></label><label>Chave da sessão (se exigida)<input autocomplete="off" type="password" id="key"></label>`+(comfy?`<label>Fluxo ComfyUI em formato API<textarea id="workflow" rows="4" placeholder="Cole seu JSON com {{prompt}} no campo de texto positivo"></textarea></label><p>Use seu próprio fluxo com SaveImage e modelos instalados. O texto substitui {{prompt}}.</p>`:`<div class="line"><label style="flex:1">Identificador do modelo<input id="model" list="modelList" value="${esc(models[i]||'')}" placeholder="Nome no servidor"></label><datalist id="modelList"></datalist><button onclick="askAI(true)">Listar</button></div><label>Tarefa<select id="task"><option value="theme">Personalizar modelo de tela</option><option value="layout">Criar tela por camadas</option><option value="vector">Desenhar ícone vetorial</option><option value="image">Imagem em base64</option></select></label>`)
 $('policy').innerHTML=i===4?'<label style="display:block"><input type="checkbox" id="approve" style="width:auto"> Autorizo enviar o pedido ao servidor HTTPS indicado. Pode haver cobrança.</label>':'<p>Somente servidor local. Verifique se o serviço escolhido também está em modo offline.</p>'
 $('review').innerHTML='';$('message').textContent='';$('generate').disabled=false
}
function themePlan(v){
 let q=preset(({login:2,estudo:1,musica:0})[v.template]??2)
 if(typeof v.name!=='string'||!v.name.trim()||!palette(v.accent))throw Error('Resposta incompleta. Tente um modelo que gere JSON.')
 let name=v.name.trim().slice(0,28)
 q.layers.forEach(o=>{if(o.c===q.accent)o.c=v.accent;if(o.type==='Texto'&&['Aurora','Boas-vindas','Minhas trilhas'].includes(o.text)){o.text=name;o.size=Math.min(o.size,Math.floor(o.w/(name.length*.63)))}if(o.type==='Botão'&&typeof v.button==='string'){o.text=v.button.slice(0,26);o.size=Math.min(o.size,Math.floor(o.w/(Math.max(o.text.length,1)*.67)))}})
 q.name=name;q.accent=v.accent;if(palette(v.bg))q.bg=v.bg;return clean(q)
}
async function askAI(list=false){
 controller?.abort();let ctrl=controller=new AbortController(),i=lastProvider,base=$('base').value.trim(),key=$('key').value,model=$('model')?.value.trim(),task=$('task')?.value,prompt=draftPrompt=$('prompt').value.trim(),msg=$('message')
 $('review').innerHTML='';proposal=null
 async function send(action,payload={},args={}){
 let r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Forge':token},signal:ctrl.signal,body:JSON.stringify({base,key,action,payload,...args})})
 if(!r.ok)throw Error(await r.text())
 return action==='view'?r.blob():r.json()
 }
 try{
 let u=new URL(base)
 if(i===4){if(!$('approve').checked||u.protocol!=='https:')throw Error('Confirme o servidor HTTPS e a autorização.');customBase=base}
 else if(!['localhost','127.0.0.1','[::1]'].includes(u.hostname))throw Error('Neste modo use somente 127.0.0.1 ou localhost.')
 if(u.username||u.password||u.search||u.hash)throw Error('Use um endereço sem credenciais ou parâmetros.')
 msg.textContent='Aguardando o servidor…';$('generate').disabled=true
 if(list){
 let result=await send('models'),ids=result.data.map(x=>x.id).filter(Boolean)
 $('modelList').innerHTML=ids.map(s=>`<option value="${esc(s)}"></option>`).join('');$('model').value=ids[0]||'';msg.textContent=ids.length+' modelo(s). Escolha no campo do identificador.';return
 }
 if(!prompt||i!==5&&!model)throw Error('Preencha o comando e o identificador do modelo, se aplicável.')
 models[i]=model
 if(i===5){
 let found=false,workflow=JSON.parse($('workflow').value,(k,v)=>{if(typeof v==='string'&&v.includes('{{prompt}}')){found=true;return v.replaceAll('{{prompt}}',()=>prompt)}return v})
 if(!found)throw Error('Inclua {{prompt}} no seu fluxo.')
 let {prompt_id:id}=await send('queue',{prompt:workflow})
 if(!id)throw Error('O servidor não aceitou o fluxo.')
 for(let j=0;j<300;j++){
 await new Promise(r=>setTimeout(r,1000));let h=(await send('history',{}, {id}))[id]
 if(h?.status?.status_str==='error')throw Error('Erro no fluxo. Confira o ComfyUI.')
 let file=Object.values(h?.outputs||{}).flatMap(v=>v.images||[]).find(f=>f.type==='output')
 if(file){proposal=await send('view',{}, {filename:file.filename,subfolder:file.subfolder});break}
 }
 if(!proposal)throw Error('Tempo esgotado. Confira a fila local.')
 }else if(task==='image'){
 let result=await send('image',{model,prompt,n:1}),b=result.data?.[0]?.b64_json
 if(!b)throw Error('A API precisa retornar data[0].b64_json.')
 proposal=new Blob([Uint8Array.from(atob(b),x=>x.charCodeAt(0))],{type:'image/png'})
 }else{
 let spec=task==='vector'?'Return only JSON like {"path":"M4 12L10 18 20 6"}. Draw one original SVG icon with a single line path inside a 24x24 viewBox, stroke width 1.8 and fill none. Use SVG path commands and numbers only.':task==='theme'?'Return only JSON like {"name":"Jardim","template":"login","accent":"#138568","bg":"#fffef4","button":"Entrar"}. Choose template login, estudo or musica. Use hex colors.':'Return only JSON for an original UI. Example {"name":"Painel","w":800,"h":560,"bg":"#fafafa","accent":"#445599","layers":[{"type":"Texto","x":22,"y":30,"w":400,"h":50,"c":"#121212","text":"Olá","size":28}]}. Use 5 to 25 objects. type must be Texto, Forma, Botão, Círculo, Paisagem or Ícone. Ícone text must be Casa, Perfil, Busca, Sol, Lua, Livro or Estrela. Use Portuguese labels. Hex colors only. Place background layers first.'
 let r=await send('chat',{model,stream:false,messages:[{role:'system',content:spec},{role:'user',content:prompt}]}),s=r.choices?.[0]?.message?.content||'',v=JSON.parse(s.slice(s.indexOf('{'),s.lastIndexOf('}')+1))
 if(task==='layout'&&(!v.layers?.length||v.layers.some(o=>o.type==='Imagem')))throw Error('Camadas inválidas.')
 if(task==='vector'){
 if(!validPath(v.path))throw Error('O modelo não produziu um caminho SVG válido.')
 proposal={vectorOnly:v.path}
 }else{
 let hex=prompt.match(/#[a-f0-9]{6}\b/gi)
 if(task==='theme'&&hex?.length===1)v.accent=hex[0]
 if(task==='theme'&&hex?.length>1){
 let acc=prompt.match(/(?:destaque|principal|verde|cor|azul|roxo|rosa|amarelo)\s*[:=]?\s*(#[a-f0-9]{6})\b/i)
 let bg=prompt.match(/fundo\s*[:=]?\s*(#[a-f0-9]{6})\b/i)
 if(acc)v.accent=acc[1];if(bg)v.bg=bg[1]
 }
 proposal=task==='theme'?themePlan(v):clean({...v,version:1})
 }
 }
 let preview
 if(proposal instanceof Blob){let img=await createImageBitmap(proposal),c=document.createElement('canvas');c.width=340;c.height=clamp(Math.round(340*img.height/img.width),1,600);c.getContext('2d').drawImage(img,0,0,c.width,c.height);img.close();preview=c.toDataURL()}
 else if(proposal.vectorOnly){preview='data:image/svg+xml,'+encodeURIComponent(svg(220,220,'<path transform="scale(9)" stroke="'+P.accent+'" stroke-width="1.8" fill="none" d="'+proposal.vectorOnly+'"/>'))}
 else{let old=P;try{P=proposal;preview='data:image/svg+xml,'+encodeURIComponent(svg(P.w,P.h,scene()))}finally{P=old}}
 if(ctrl.signal.aborted)return
 msg.textContent='Confira a proposta antes de aplicar.'
 $('review').innerHTML=`<img alt="Prévia da proposta" src="${esc(preview)}">`+btn(proposal instanceof Blob?'Inserir imagem':proposal.vectorOnly?'Usar vetor':'Substituir tela (pode desfazer)','applyAI()','','primary full');$('review').scrollIntoView()
 }catch(e){if(!ctrl.signal.aborted)msg.textContent='Falha. '+e.message.slice(0,220)}finally{if(!ctrl.signal.aborted)$('generate').disabled=false}
}
async function applyAI(){try{if(proposal?.vectorOnly)return useVector(proposal.vectorOnly);if(proposal instanceof Blob)await insertImage(proposal);else if(proposal)change(()=>{P=proposal;mode=0;z=1;sel=-1});closeBox()}catch(e){$('message').textContent=e.message}}
$('modal').addEventListener('close',()=>{controller?.abort();proposal=null;if($('key'))$('key').value='';$('content').innerHTML=''})
$('modal').addEventListener('cancel',e=>{if(busy)e.preventDefault()})
