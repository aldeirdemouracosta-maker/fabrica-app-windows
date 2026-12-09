#!/usr/bin/env node
// Servidor MCP "Strix": auditoria de segurança dos programas feitos no Fábrica,
// usando o Strix (open source, Apache-2.0, github.com/usestrix/strix): agentes de IA
// que rodam o programa, tentam achar falhas (XSS, IDOR, injeção…) e provam cada
// uma com um teste real. O Strix roda num sandbox Docker e usa um modelo de IA
// que o usuário configura (STRIX_LLM / LLM_API_KEY / LLM_API_BASE).
//
// TRAVA DE ALVO (de propósito, não é opcional): só se audita o que é SEU.
//   - pasta: tem de estar dentro das pastas liberadas (FABRICA_STRIX_ROOTS);
//   - endereço: só localhost, 127.0.0.0/8, ::1 ou rede privada (10/8, 172.16/12, 192.168/16).
// Qualquer outro alvo (domínio, IP público, repositório remoto) é recusado.
//
// Fala MCP por stdio (JSON-RPC por linha), igual aos outros robôs.
import { spawn } from "node:child_process";
import { mkdtemp, readFile, readdir, stat } from "node:fs/promises";
import { existsSync, realpathSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve, sep, delimiter } from "node:path";
import { createInterface } from "node:readline";

const PROTOCOL = "2025-06-18";
const IS_WIN = process.platform === "win32";
const MODES = ["quick", "standard", "deep"];
const MAX_BUDGET_DEFAULT = 5; // US$; teto padrão por varredura

const stripAnsi = (s) => s.replace(/\u001b\[[0-9;?]*[ -/]*[@-~]/g, "");
const tail = (s, n) => s.split(/\r?\n/).filter((l) => l.trim() !== "").slice(-n).join("\n");

function findOnPath(name) {
  const exts = IS_WIN ? (process.env.PATHEXT || ".EXE;.CMD;.BAT").split(";") : [""];
  for (const dir of (process.env.PATH || "").split(delimiter)) {
    if (!dir) continue;
    for (const ext of exts) {
      for (const e of [ext.toLowerCase(), ext]) {
        const p = join(dir, name + e);
        if (existsSync(p)) return p;
      }
    }
  }
  return null;
}

function strixBin() {
  if (process.env.STRIX_BIN && existsSync(process.env.STRIX_BIN)) return process.env.STRIX_BIN;
  return findOnPath("strix");
}

// ----- trava de alvo -----

// IPv4 privado/local?
function privateV4(h) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(h);
  if (!m) return false;
  const [a, b, c, d] = m.slice(1).map(Number);
  if ([a, b, c, d].some((n) => n > 255)) return false;
  return a === 127 || a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31);
}

// Host local ou de rede privada? (sem resolver DNS: só nomes que sabemos que são locais)
export function hostIsLocal(host) {
  let h = String(host || "").toLowerCase().replace(/^\[|\]$/g, "");
  if (h === "localhost" || h.endsWith(".localhost") || h === "::1") return true;
  if (h.startsWith("::ffff:")) h = h.slice(7); // IPv4 mapeado em IPv6
  return privateV4(h);
}

function roots() {
  return (process.env.FABRICA_STRIX_ROOTS || "").split(delimiter).filter(Boolean).map((r) => {
    try { return realpathSync(resolve(r)); } catch { return resolve(r); }
  });
}

const inside = (child, root) => {
  const a = IS_WIN ? child.toLowerCase() : child;
  const b = IS_WIN ? root.toLowerCase() : root;
  return a === b || a.startsWith(b.endsWith(sep) ? b : b + sep);
};

// Valida e normaliza um alvo. Devolve a string que vai ao Strix, ou lança erro claro.
export function checkTarget(raw) {
  const t = String(raw || "").trim();
  if (!t) throw new Error("passe o 'alvo': a pasta do projeto ou um endereço local (ex.: http://localhost:3000).");
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(t)) {
    let u;
    try { u = new URL(t); } catch { throw new Error("endereço inválido: " + t); }
    if (u.protocol !== "http:" && u.protocol !== "https:") throw new Error("só endereços http(s) locais são aceitos.");
    if (u.username || u.password) throw new Error("endereço com usuário/senha embutidos não é aceito.");
    if (!hostIsLocal(u.hostname)) {
      throw new Error(
        "alvo recusado: '" + u.hostname + "' não é local. O Strix só audita programas SEUS rodando na própria máquina " +
          "(localhost, 127.x ou rede privada 10.x/172.16-31.x/192.168.x). Não testo sistemas de terceiros."
      );
    }
    return u.href;
  }
  if (/^(postman|git@|ssh:)/i.test(t) || (/^[\w.-]+\.[a-z]{2,}(\/|$)/i.test(t) && !existsSync(t))) {
    throw new Error("alvo recusado: só pasta do projeto ou endereço local. Repositórios e domínios remotos não são aceitos.");
  }
  // pasta local
  const abs = resolve(t);
  if (!existsSync(abs)) throw new Error("a pasta não existe: " + abs);
  let real;
  try { real = realpathSync(abs); } catch { real = abs; }
  const list = roots();
  if (!list.length) throw new Error("nenhuma pasta de projeto liberada (abra um projeto no Fábrica).");
  if (!list.some((r) => inside(real, r))) {
    throw new Error("alvo recusado: " + real + " está fora das pastas do Fábrica (" + list.join(", ") + ").");
  }
  return real;
}

// O texto de 'foco' não pode apontar o agente para outro host.
function checkFocus(raw) {
  const s = String(raw || "").trim();
  if (s.length > 600) throw new Error("'foco' muito longo (máx. 600 caracteres).");
  for (const m of s.matchAll(/\bhttps?:\/\/[^\s"')]+/gi)) {
    let u;
    try { u = new URL(m[0]); } catch { throw new Error("endereço inválido no foco: " + m[0]); }
    if (!hostIsLocal(u.hostname)) throw new Error("o foco cita um endereço não local (" + u.hostname + "): recusado.");
  }
  return s;
}

const SCOPE_RULE =
  "REGRAS DESTE TESTE: audite SOMENTE os alvos informados em --target, que são do próprio dono do projeto. " +
  "Não ataque, escaneie nem acesse nenhum outro host ou sistema, nem a internet. Não use credenciais que não foram dadas.";

// ----- execução -----

function run(cmd, args, cwd, timeoutMs, extraEnv) {
  return new Promise((done) => {
    const quote = (a) => (IS_WIN && /[\s&|<>^"]/.test(a) ? `"${a.replace(/"/g, '""')}"` : a);
    const child = spawn(IS_WIN ? quote(cmd) : cmd, IS_WIN ? args.map(quote) : args, {
      cwd,
      env: { ...process.env, ...(extraEnv || {}) },
      shell: IS_WIN,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let out = "";
    const add = (b) => { out += b.toString(); if (out.length > 400000) out = out.slice(-200000); };
    child.stdout.on("data", add);
    child.stderr.on("data", add);
    const timer = setTimeout(() => { out += "\n[tempo esgotado: a auditoria foi parada]"; child.kill(); }, timeoutMs);
    child.on("error", (e) => { clearTimeout(timer); done({ code: -1, out: out + "\n" + e.message }); });
    child.on("close", (code) => { clearTimeout(timer); done({ code, out: stripAnsi(out) }); });
  });
}

function needAI() {
  const miss = [];
  if (!process.env.STRIX_LLM) miss.push("STRIX_LLM");
  if (!process.env.LLM_API_KEY && !process.env.LLM_API_BASE) miss.push("LLM_API_KEY");
  if (miss.length) {
    throw new Error(
      "o modelo de IA do Strix não está configurado (faltam " + miss.join(", ") + "). " +
        "Abra Ajustes → Ferramentas → Auditoria de segurança (Strix) e preencha o modelo e a chave. " +
        "Atenção: modelos locais pequenos (<70B) rendem pouco nessa tarefa; um modelo na nuvem dá resultado bem melhor."
    );
  }
}

const SEV_ORDER = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3, INFO: 4 };

async function newestRun(dir) {
  const base = join(dir, "strix_runs");
  let names = [];
  try { names = await readdir(base); } catch { return null; }
  let best = null, bestT = -1;
  for (const n of names) {
    try { const s = await stat(join(base, n)); if (s.isDirectory() && s.mtimeMs > bestT) { best = join(base, n); bestT = s.mtimeMs; } } catch { /* ignora */ }
  }
  return best;
}

// Resume uma pasta de execução do Strix (strix_runs/<nome>).
async function summarize(runDir) {
  let vulns = [];
  try { vulns = JSON.parse(await readFile(join(runDir, "vulnerabilities.json"), "utf8")); } catch { /* sem achados */ }
  if (!Array.isArray(vulns)) vulns = [];
  vulns.sort((a, b) => (SEV_ORDER[String(a.severity || "").toUpperCase()] ?? 5) - (SEV_ORDER[String(b.severity || "").toUpperCase()] ?? 5));
  let status = "", cost = "";
  try {
    const r = JSON.parse(await readFile(join(runDir, "run.json"), "utf8"));
    status = r.status || "";
    const c = r.llm_usage && r.llm_usage.cost;
    if (typeof c === "number") cost = "US$ " + c.toFixed(2);
  } catch { /* sem run.json */ }
  return { vulns, status, cost };
}

function render(sum, runDir) {
  const n = sum.vulns.length;
  let t = n ? n + " falha(s) encontrada(s):\n" : "Nenhuma falha encontrada nesta varredura.\n";
  for (const v of sum.vulns) {
    t += "- [" + String(v.severity || "?").toUpperCase() + "] " + (v.title || v.id || "sem título") + (v.id ? " (" + v.id + ")" : "") + "\n";
  }
  if (sum.status) t += "\nStatus da execução: " + sum.status + (sum.cost ? " · custo " + sum.cost : "") + "\n";
  if (sum.status && sum.status !== "completed" && sum.status !== "success") {
    t += "AVISO: a execução não terminou normalmente; 'nenhuma falha' só vale para o que chegou a ser analisado.\n";
  }
  t += "\nPasta da execução: " + runDir + "\nRelatório completo: " + join(runDir, "penetration_test_report.md") + "\nDetalhe de cada falha: " + join(runDir, "vulnerabilities") + "\n";
  return t;
}

// ----- ferramentas -----

async function toolAuditar(args) {
  const alvo = checkTarget(args.alvo);
  const foco = checkFocus(args.foco);
  const modo = MODES.includes(args.modo) ? args.modo : "quick";
  const bin = strixBin();
  if (!bin) throw new Error("não achei o Strix. Instale (precisa de Docker): curl -sSL https://strix.ai/install | bash  — ou: pipx install strix-agent");
  needAI();

  const cap = Number(process.env.FABRICA_STRIX_MAX_BUDGET) > 0 ? Number(process.env.FABRICA_STRIX_MAX_BUDGET) : 50;
  let budget = Number(args.orcamento_usd);
  if (!(budget > 0)) budget = MAX_BUDGET_DEFAULT;
  budget = Math.min(budget, cap); // o modelo não pode passar do teto dos Ajustes

  const dir = await mkdtemp(join(tmpdir(), "fabrica-strix-"));
  const instr = SCOPE_RULE + (foco ? " FOCO: " + foco : "");
  const a = ["-n", "--target", alvo, "--scan-mode", modo, "--max-budget", String(budget), "--instruction", instr];
  const timeoutMs = Math.min(Math.max(Number.parseInt(args.tempo_s, 10) || 1800, 60), 7200) * 1000;
  const { code, out } = await run(bin, a, dir, timeoutMs);

  const runDir = await newestRun(dir);
  // código 0 = limpo, 2 = achou falhas; outros = erro do Strix
  if (!runDir || (code !== 0 && code !== 2)) {
    return {
      text: "A auditoria NÃO terminou (código " + code + "). Isso não significa que o programa está seguro.\n\nÚltimas linhas:\n" + tail(out, 25) +
        (/docker/i.test(out) ? "\n\nDICA: o Strix precisa do Docker rodando (no Windows, Docker Desktop com WSL2)." : ""),
      isError: true,
    };
  }
  const sum = await summarize(runDir);
  return { text: "Auditoria (" + modo + ") de " + alvo + "\n" + render(sum, runDir), isError: false };
}

// Valida uma pasta de execução do Strix (strix_runs/<nome>) vinda do modelo.
function checkRunDir(raw) {
  const base = String(raw || "").trim();
  if (!base) throw new Error("passe a 'pasta' da execução (a que a auditoria informou, strix_runs/<nome>).");
  let real;
  try { real = realpathSync(resolve(base)); } catch { throw new Error("a pasta não existe: " + base); }
  if (!/strix_runs/.test(real) || (!existsSync(join(real, "run.json")) && !existsSync(join(real, "vulnerabilities.json")))) {
    throw new Error("essa pasta não parece uma execução do Strix (strix_runs/<nome>).");
  }
  if (!inside(real, realpathSync(tmpdir())) && !roots().some((r) => inside(real, r))) {
    throw new Error("pasta fora das áreas do Fábrica.");
  }
  return real;
}

async function toolLerRelatorio(args) {
  const real = checkRunDir(args.pasta);
  const sum = await summarize(real);
  let detail = "";
  const id = String(args.id || "").replace(/[^\w.-]/g, "");
  if (id) {
    try { detail = "\n\n" + (await readFile(join(real, "vulnerabilities", id + ".md"), "utf8")).slice(0, 6000); } catch { detail = "\n\n(falha " + id + " não encontrada)"; }
  }
  return { text: render(sum, real) + detail, isError: false };
}

// Palavras que identificam uma falha (os ids mudam entre execuções; o título é parecido).
const words = (t) => new Set(String(t || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").split(/[^a-z0-9]+/).filter((w) => w.length >= 3));
function similar(a, b) {
  const A = words(a), B = words(b);
  if (!A.size || !B.size) return false;
  let inter = 0;
  for (const w of A) if (B.has(w)) inter++;
  return inter / (A.size + B.size - inter) >= 0.6;
}

// Confronta duas execuções: o que foi corrigido, o que persiste e o que é novo.
async function toolComparar(args) {
  const antes = checkRunDir(args.antes), depois = checkRunDir(args.depois);
  const A = await summarize(antes), D = await summarize(depois);
  const left = [...D.vulns];
  const fixed = [], stays = [];
  for (const v of A.vulns) {
    const i = left.findIndex((x) => similar(v.title, x.title));
    if (i >= 0) { stays.push(v); left.splice(i, 1); } else fixed.push(v);
  }
  const line = (v) => "- [" + String(v.severity || "?").toUpperCase() + "] " + (v.title || v.id || "sem título") + (v.id ? " (" + v.id + ")" : "") + "\n";
  let t = "Antes: " + A.vulns.length + " falha(s) · Depois: " + D.vulns.length + " falha(s)\n";
  t += "\nCORRIGIDAS (" + fixed.length + "):\n" + (fixed.map(line).join("") || "  nenhuma\n");
  t += "\nAINDA PRESENTES (" + stays.length + "):\n" + (stays.map(line).join("") || "  nenhuma\n");
  t += "\nNOVAS (" + left.length + "):\n" + (left.map(line).join("") || "  nenhuma\n");
  const bad = (x) => x.status && x.status !== "completed" && x.status !== "success";
  if (bad(A) || bad(D)) t += "\nAVISO: uma das execuções não terminou normalmente; 'corrigida' só vale para o que chegou a ser analisado nas duas.\n";
  t += "\nObs.: a comparação é por título parecido; confira os casos duvidosos nos relatórios.";
  return { text: t, isError: false };
}

async function toolVerificar() {
  const bin = strixBin();
  let t = "Strix: " + (bin ? "instalado (" + bin + ")" : "NÃO encontrado (curl -sSL https://strix.ai/install | bash)") + "\n";
  const docker = findOnPath("docker");
  if (docker) {
    const r = await run(docker, ["info", "--format", "{{.ServerVersion}}"], tmpdir(), 20000);
    t += "Docker: " + (r.code === 0 ? "rodando (" + tail(r.out, 1) + ")" : "instalado, mas NÃO está rodando") + "\n";
  } else {
    t += "Docker: NÃO encontrado (obrigatório para o Strix)\n";
  }
  t += "Modelo de IA: " + (process.env.STRIX_LLM ? process.env.STRIX_LLM : "NÃO configurado") + (process.env.LLM_API_KEY || process.env.LLM_API_BASE ? " (chave/endereço ok)" : " (falta chave ou endereço)") + "\n";
  t += "Pastas liberadas: " + (roots().join(", ") || "nenhuma") + "\n";
  const ok = bin && docker && process.env.STRIX_LLM;
  return { text: (ok ? "PRONTO — " : "FALTA ALGO — ") + "\n" + t, isError: !ok };
}

const TOOLS = [
  {
    name: "auditar_seguranca",
    description:
      "Audita a SEGURANÇA de um programa feito aqui, com o Strix (agentes de IA que rodam o programa e provam cada falha: XSS, IDOR, injeção, autenticação…). " +
      "O alvo é a pasta do projeto OU um endereço local (http://localhost:3000). Alvos de terceiros são recusados. Demora (minutos a horas) e gasta tokens do modelo: " +
      "use modo 'quick' por padrão. Devolve a lista de falhas por gravidade e o caminho do relatório.",
    inputSchema: {
      type: "object",
      properties: {
        alvo: { type: "string", description: "pasta do projeto (dentro das pastas do Fábrica) ou endereço local (http://localhost:3000)" },
        modo: { type: "string", enum: MODES, description: "quick (rápido, padrão), standard ou deep (demorado e caro)" },
        foco: { type: "string", description: "opcional: o que priorizar (ex.: 'login e autorização'); sem endereços externos" },
        orcamento_usd: { type: "number", description: "opcional: teto de gasto em US$ (limitado pelo teto dos Ajustes)" },
        tempo_s: { type: "integer", description: "opcional: tempo máximo em segundos (padrão 1800)" },
      },
      required: ["alvo"],
    },
    fn: toolAuditar,
  },
  {
    name: "ler_relatorio_strix",
    description: "Lê o resultado de uma auditoria já feita (a pasta strix_runs/<nome> informada por auditar_seguranca); com 'id' devolve o detalhe de uma falha.",
    inputSchema: {
      type: "object",
      properties: { pasta: { type: "string" }, id: { type: "string", description: "id da falha (opcional)" } },
      required: ["pasta"],
    },
    fn: toolLerRelatorio,
  },
  {
    name: "comparar_auditorias",
    description: "Confronta duas auditorias (antes e depois de corrigir): lista o que foi CORRIGIDO, o que AINDA está presente e o que é NOVO. Use as 'Pasta da execução' informadas por auditar_seguranca.",
    inputSchema: {
      type: "object",
      properties: { antes: { type: "string", description: "pasta da execução anterior" }, depois: { type: "string", description: "pasta da execução nova" } },
      required: ["antes", "depois"],
    },
    fn: toolComparar,
  },
  {
    name: "verificar_strix",
    description: "Confere se o Strix, o Docker e o modelo de IA estão prontos (use antes de auditar, ou quando auditar_seguranca falhar).",
    inputSchema: { type: "object", properties: {} },
    fn: toolVerificar,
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
    send({ jsonrpc: "2.0", id, result: { protocolVersion: asked, capabilities: { tools: {} }, serverInfo: { name: "Strix", version: "0.1.0" } } });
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
rl.on("line", (line) => {
  line = line.trim();
  if (!line) return;
  let msg;
  try { msg = JSON.parse(line); } catch { return; }
  handle(msg).catch((e) => {
    if (msg.id !== undefined && msg.id !== null) send({ jsonrpc: "2.0", id: msg.id, error: { code: -32603, message: String(e) } });
  });
});
