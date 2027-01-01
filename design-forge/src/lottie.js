async function lottie(){
 const {w,h}=P,n=Math.min(w,h),z=Math.round(n*.21),f=Math.min(n*.077,w/Math.max(1,P.name.length)*1.5),end=Math.round(30*P.seconds)
 const constant=k=>({a:0,k}),asset=async(id,w,h,body)=>({id,w,h,u:'',e:1,p:(await bitmap(svg(w,h,body),w,h)).toDataURL()})
 const assets=[await asset('mark',z,z,rect(0,0,z,z,P.accent,z*.28)+glyph(P.logo,'white',z*.6,z*.2,z*.2,P.stroke,'none',P.pixels)),await asset('title',w,Math.ceil(n*.2),txt(P.name,w/2,n*.13,f,'#ffffff',700,'middle'))]
 function anim(fn){return {a:1,k:Array.from({length:end},(_,t)=>({t,s:fn(motion(t/(end-1))),h:1}))}}
 let base={ddd:0,ao:0,ip:0,op:end,st:0,sr:1,bm:0}
 let layers=assets.map(({id,w:width,h:height},i)=>({...base,ind:i+1,ty:2,nm:id,refId:id,ks:{
 o:anim(([a])=>[a*100]),r:i?constant(0):anim(m=>[m[1]]),p:anim(m=>[w*.5,h*.5+(i?.13:-.055)*n+m[3],0]),a:constant([width/2,height/2,0]),s:i?constant([100,100,100]):anim(m=>[100*m[2],100*m[2],100])}}))
 layers.push({...base,ind:3,ty:1,nm:'Fundo',sw:w,sh:h,sc:P.splash,ks:{o:constant(100),r:constant(0),p:constant([0,0,0]),a:constant([0,0,0]),s:constant([100,100,100])}})
 return JSON.stringify({v:'5.10.0',fr:30,ip:0,op:end,w,h,nm:P.name,ddd:0,assets,layers})
}
