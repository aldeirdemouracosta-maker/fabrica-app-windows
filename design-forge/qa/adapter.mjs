import { getLlama, LlamaChatSession } from "node-llama-cpp";
import http from "node:http";
const llama=await getLlama({gpu:false,build:"never"}),model=await llama.loadModel({modelPath:process.env.GGUF})
const grammar=await llama.createGrammarForJsonSchema({type:"object",properties:{name:{type:"string"},template:{enum:["login","estudo","musica"]},accent:{type:"string"},bg:{type:"string"},button:{type:"string"}}})
http.createServer(async(req,res)=>{
try{
let body="";for await(const b of req)body+=b
res.setHeader("Content-Type","application/json")
if(req.url==='/v1/models')return res.end(JSON.stringify({data:[{id:"Qwen-0.5B"}]}))
let x=JSON.parse(body)
const ctx=await model.createContext({contextSize:2048,threads:4})
try{
const session=new LlamaChatSession({contextSequence:ctx.getSequence(),systemPrompt:x.messages[0].content})
const content=await session.prompt(x.messages[1].content,{grammar,temperature:0,maxTokens:220})
console.log(content)
res.end(JSON.stringify({choices:[{message:{content}}]}))
}finally{await ctx.dispose()}
}catch(e){console.error(e);res.writeHead(500);res.end()}
}).listen(18080,"127.0.0.1",()=>console.log("READY"))
