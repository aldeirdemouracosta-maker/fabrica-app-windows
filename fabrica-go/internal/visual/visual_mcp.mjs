#!/usr/bin/env node
// Servidor MCP "Visual": o robô de tela que OLHA o programa, em vez de ler o
// código da página. Usa o Midscene.js (open source, MIT) com um modelo de visão
// que você hospeda (Qwen-VL, UI-TARS 1.0…): ele recebe o print da tela, acha o
// botão pela aparência e clica. Complementa o Navegador (Playwright), que
// depende da estrutura da página.
//
// Fala MCP por stdio (JSON-RPC por linha), igual aos robôs de desktop. O modelo
// de visão vem das variáveis MIDSCENE_MODEL_* (o Fábrica as preenche a partir
// dos Ajustes). Precisa do Node 20.19+; o CLI do Midscene é achado no PATH
// ("midscene") ou baixado pelo npx na versão fixa abaixo (a 1ª vez é pesada).
import { spawn } from "node:child_process";
import { mkdtemp, writeFile, readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve, dirname } from "node:path";
import { createInterface } from "node:readline";

const PROTOCOL = "2025-06-18";
const CLI_VERSION = "1.19.0";
const IS_WIN = process.platform === "win32";

// ----- util -----

const stripAnsi = (s) => s.replace(/\u001b\[[0-9;?]*[ -/]*[@-~]/g, "");
const tail = (s, n) => s.split(/\r?\n/).filter((l) => l.trim() !== "").slice(-n).join("\n");
// JSON é um subconjunto de YAML: uma string JSON é sempre um escalar YAML seguro.
const q = (s) => JSON.stringify(String(s));

function findOnPath(name) {
  const exts = IS_WIN ? (process.env.PATHEXT || ".EXE;.CMD;.BAT").split(";") : [""];
  for (const dir of (process.env.PATH || "").split(IS_WIN ? ";" : ":")) {
    if (!dir) continue;
    for (const ext of exts) {
      const p = join(dir, name + ext.toLowerCase());
      if (existsSync(p)) return p;
      const p2 = join(dir, name + ext);
      if (existsSync(p2)) return p2;
    }
  }
  return null;
}

// midscene instalado, ou npx com a versão fixa.
function cliCommand() {
  if (process.env.MIDSCENE_BIN && existsSync(process.env.MIDSCENE_BIN)) {
    return { cmd: process.env.MIDSCENE_BIN, pre: [] };
  }
  const local = findOnPath("midscene");
  if (local) return { cmd: local, pre: [] };
  const npx = findOnPath("npx");
  if (npx) return { cmd: npx, pre: ["--yes", `@midscene/cli@${CLI_VERSION}`] };
  return null;
}

function needModel() {
  const miss = ["MIDSCENE_MODEL_BASE_URL", "MIDSCENE_MODEL_NAME", "MIDSCENE_MODEL_FAMILY"].filter((k) => !process.env[k]);
  if (miss.length) {
    throw new Error(
      "o modelo de visão não está configurado (faltam " + miss.join(", ") + "). " +
        "Abra Ajustes → Ferramentas → Robô visual e preencha o endereço, o modelo e a família."
    );
  }
}

// Roda o CLI e devolve { code, out }. No Windows, .cmd precisa de shell.
function run(args, cwd, timeoutMs) {
  const c = cliCommand();
  if (!c) throw new Error("não achei o Midscene: instale o Node.js 20.19+ (nodejs.org) e rode 'npm install -g @midscene/cli'.");
  return new Promise((done) => {
    const quote = (a) => (IS_WIN && /[\s&|<>^"]/.test(a) ? `"${a.replace(/"/g, '""')}"` : a);
    const full = [...c.pre, ...args];
    const child = spawn(IS_WIN ? quote(c.cmd) : c.cmd, IS_WIN ? full.map(quote) : full, {
      cwd,
      env: process.env,
      shell: IS_WIN,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let out = "";
    const add = (b) => { out += b.toString(); if (out.length > 400000) out = out.slice(-200000); };
    child.stdout.on("data", add);
    child.stderr.on("data", add);
    const timer = setTimeout(() => { out += "\n[tempo esgotado: o teste foi parado]"; child.kill(); }, timeoutMs);
    child.on("error", (e) => { clearTimeout(timer); done({ code: -1, out: out + "\n" + e.message }); });
    child.on("close", (code) => { clearTimeout(timer); done({ code, out: stripAnsi(out) }); });
  });
}

// ----- ferramentas -----

async function toolTestarVisual(args) {
  const url = String(args.url || "").trim();
  if (!url) throw new Error("passe a 'url' do programa a testar (ex.: http://localhost:3000).");
  const passos = (Array.isArray(args.passos) ? args.passos : []).map(String).filter((s) => s.trim());
  const verificar = (Array.isArray(args.verificar) ? args.verificar : []).map(String).filter((s) => s.trim());
  if (!passos.length && !verificar.length) throw new Error("passe ao menos um passo em 'passos' ou uma checagem em 'verificar'.");
  needModel();

  const dir = await mkdtemp(join(tmpdir(), "fabrica-visual-"));
  const w = Number.parseInt(args.largura, 10);
  const h = Number.parseInt(args.altura, 10);
  let y = "page:\n  url: " + q(url) + "\n";
  if (w > 0) y += "  viewportWidth: " + w + "\n";
  if (h > 0) y += "  viewportHeight: " + h + "\n";
  y += "tasks:\n";
  // um passo por tarefa: a saída mostra qual passo passou e qual falhou
  passos.forEach((p, i) => { y += `  - name: ${q("passo " + (i + 1) + ": " + p)}\n    flow:\n      - ai: ${q(p)}\n`; });
  verificar.forEach((v, i) => { y += `  - name: ${q("checagem " + (i + 1) + ": " + v)}\n    flow:\n      - aiAssert: ${q(v)}\n`; });
  const file = join(dir, "teste.yaml");
  await writeFile(file, y, "utf8");

  const timeoutMs = Math.min(Math.max(Number.parseInt(args.tempo_s, 10) || 300, 20), 1800) * 1000;
  const { code, out } = await run([file, "--summary", join(dir, "summary.json")], dir, timeoutMs);

  let ok = code === 0;
  let report = "";
  try {
    const s = JSON.parse(await readFile(join(dir, "summary.json"), "utf8"));
    const r = (s.results || [])[0];
    if (r) {
      ok = !!r.success;
      if (r.report) report = resolve(dirname(join(dir, "summary.json")), r.report);
    }
  } catch { /* sem resumo: vale o código de saída */ }
  if (!report) {
    const m = out.match(/Report:\s*(\S+\.html)/) || out.match(/report:\s*(\S+\.html)/);
    if (m) report = m[1];
  }
  // linhas de cada passo (✔︎ passou / ✘ falhou)
  const steps = out.split(/\r?\n/).filter((l) => /^\s*[✔✓✘✗×]/u.test(l) && /(passo|checagem) \d+:/.test(l)).map((l) => l.trim());
  const head = ok ? "PASSOU" : "FALHOU";
  let text = head + " — " + passos.length + " passo(s), " + verificar.length + " checagem(ns) em " + url + "\n";
  if (steps.length) text += steps.join("\n") + "\n";
  if (!ok) text += "\nÚltimas linhas da saída:\n" + tail(out, 25) + "\n";
  if (!ok) text += ctxHint(out);
  if (report) text += "\nRelatório com prints de cada etapa: " + report;
  return { text, isError: !ok };
}

// A captura de tela vira ~10 mil tokens por chamada: com contexto de 8192 o servidor recusa (erro 400).
function ctxHint(out) {
  return /exceeds? the available context|exceed_context_size|context (size|length)/i.test(out)
    ? "\nDICA: o contexto do servidor de visão é pequeno demais — cada print usa ~10 mil tokens. Reinicie o llama-server com -c 16384 (ou maior)." : "";
}

async function toolVerificarModelo() {
  needModel();
  const dir = await mkdtemp(join(tmpdir(), "fabrica-visual-"));
  const { code, out } = await run(["model", "verify"], dir, 120000);
  const text = (code === 0 ? "OK — o modelo de visão respondeu e é compatível com o Midscene.\n" : "FALHOU — o modelo de visão não está pronto.\n") + tail(out, 25) + (code === 0 ? "" : ctxHint(out));
  return { text, isError: code !== 0 };
}

const TOOLS = [
  {
    name: "testar_visual",
    description:
      "Testa um programa pela APARÊNCIA da tela: abre a página, olha o print como uma pessoa, e executa os passos em linguagem natural " +
      "(ex.: 'clique no botão Entrar', 'preencha o e-mail com maria@x.com') e as checagens (ex.: 'aparece a mensagem Bem-vindo'). " +
      "Use quando o elemento só se acha olhando (ícones, canvas, layout) ou a estrutura da página é ruim. Devolve PASSOU/FALHOU por etapa e o relatório com prints.",
    inputSchema: {
      type: "object",
      properties: {
        url: { type: "string", description: "endereço do programa (ex.: http://localhost:3000 ou file:///caminho/index.html)" },
        passos: { type: "array", items: { type: "string" }, description: "ações em linguagem natural, na ordem" },
        verificar: { type: "array", items: { type: "string" }, description: "o que deve estar visível ao final (afirmações em linguagem natural)" },
        largura: { type: "integer", description: "largura da janela em pixels (opcional)" },
        altura: { type: "integer", description: "altura da janela em pixels (opcional)" },
        tempo_s: { type: "integer", description: "tempo máximo em segundos (padrão 300)" },
      },
      required: ["url"],
    },
    fn: toolTestarVisual,
  },
  {
    name: "verificar_modelo",
    description: "Confere se o modelo de visão configurado nos Ajustes responde e é compatível com o Midscene (use antes de testar, ou quando testar_visual falhar sem motivo claro).",
    inputSchema: { type: "object", properties: {} },
    fn: toolVerificarModelo,
  },
];
const BY_NAME = Object.fromEntries(TOOLS.map((t) => [t.name, t]));

// ----- protocolo MCP (stdio, JSON por linha) -----

const send = (m) => process.stdout.write(JSON.stringify(m) + "\n");
const reply = (id, text, isError = false) =>
  send({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text }], isError } });

async function handle(msg) {
  const { method, id } = msg;
  if (method === "initialize") {
    const asked = (msg.params && msg.params.protocolVersion) || PROTOCOL;
    send({ jsonrpc: "2.0", id, result: { protocolVersion: asked, capabilities: { tools: {} }, serverInfo: { name: "Visual", version: "0.1.0" } } });
  } else if (method === "notifications/initialized" || method === "initialized") {
    // nada a responder
  } else if (method === "ping") {
    send({ jsonrpc: "2.0", id, result: {} });
  } else if (method === "tools/list") {
    send({ jsonrpc: "2.0", id, result: { tools: TOOLS.map(({ name, description, inputSchema }) => ({ name, description, inputSchema })) } });
  } else if (method === "tools/call") {
    const p = msg.params || {};
    const t = BY_NAME[p.name];
    if (!t) return reply(id, "ferramenta desconhecida: " + p.name, true);
    try {
      const r = await t.fn(p.arguments || {});
      reply(id, r.text, !!r.isError);
    } catch (e) {
      reply(id, "ERRO: " + (e && e.message ? e.message : e), true);
    }
  } else if (id !== undefined && id !== null) {
    send({ jsonrpc: "2.0", id, error: { code: -32601, message: "método não suportado: " + method } });
  }
}

const rl = createInterface({ input: process.stdin });
// as chamadas podem demorar (testes); processa cada linha sem bloquear as outras
rl.on("line", (line) => {
  line = line.trim();
  if (!line) return;
  let msg;
  try { msg = JSON.parse(line); } catch { return; }
  handle(msg).catch((e) => {
    if (msg.id !== undefined && msg.id !== null) send({ jsonrpc: "2.0", id: msg.id, error: { code: -32603, message: String(e) } });
  });
});
