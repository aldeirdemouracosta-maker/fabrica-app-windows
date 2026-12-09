"use strict";
// Tela do Fábrica: uma conversa só. Pedidos viram cartões de tarefa que se
// atualizam sozinhos; os botões aparecem só quando fazem sentido.

const api = () => window.go.main.App;
const $ = (s, el = document) => el.querySelector(s);
const feed = $("#feed"), input = $("#input"), chatbox = $("#chatbox");

const cards = new Map();      // id -> cartão no feed (tarefas desta sessão)
let tasks = [];               // última lista (para a gaveta)
let config = null;
let chatEl = null;            // resposta de chat sendo escrita

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function scrollEnd() { feed.scrollTop = feed.scrollHeight; }
function scrollChat() { chatbox.scrollTop = chatbox.scrollHeight; }

// a conversa (balões) vai na coluna da Ada; as tarefas vão na área central.
function say(cls, text) {
  const m = el("div", "msg " + cls, text);
  chatbox.append(m);
  scrollChat();
  return m;
}

// ---------- estado ----------

async function refresh() {
  const st = await api().State();
  config = st.config;
  tasks = st.tasks || [];
  renderStatus(st.status);
  renderDrawer();
  // tarefas que já existiam (de antes de abrir a tela, ou de trocar de
  // conversa/projeto) e ainda não têm cartão: cria agora, na ordem em que
  // aconteceram, para a conversa não parecer vazia quando não está.
  const missing = tasks.filter((t) => !cards.has(t.id)).sort((a, b) => new Date(a.created) - new Date(b.created));
  for (const t of missing) {
    $("#welcome").hidden = true;
    const c = makeCard(t);
    cards.set(t.id, c);
    feed.append(c);
  }
  if (missing.length) scrollEnd();
  for (const t of tasks) if (cards.has(t.id)) fillCard(cards.get(t.id), t);
  if (!tasks.length && !feed.querySelector(".msg")) $("#welcome").hidden = false;
}

// ---------- "trabalhando…": chuva de matrix + frase engraçada trocando ----------

const workPhrases = [
  "trabalhando…", "convencendo os elétrons a cooperar…", "discutindo com o compilador…",
  "fingindo que é fácil…", "procurando o ponto e vírgula perdido…", "pensando bem forte…",
  "consultando os ancestrais do código…", "negociando com o bit mais teimoso…",
  "evitando mais um erro de digitação…", "cutucando a IA com uma vara…",
];
let working = false, workTimer = null, phraseTimer = null;

function matrixTick(ctx, w, h) {
  ctx.fillStyle = "rgba(0,0,0,.25)";
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--accent") || "#0f0";
  ctx.font = "12px monospace";
  for (let i = 0; i < 3; i++) {
    const x = Math.floor(Math.random() * (w / 8)) * 8;
    const y = Math.floor(Math.random() * (h / 10)) * 10 + 10;
    ctx.fillText(String.fromCharCode(0x30a0 + Math.floor(Math.random() * 96)), x, y);
  }
}

function setWorking(on) {
  if (on === working) return;
  working = on;
  const cv = $("#workcanvas"), msg = $("#workmsg");
  if (on) {
    const ctx = cv.getContext("2d");
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, cv.width, cv.height);
    workTimer = setInterval(() => matrixTick(ctx, cv.width, cv.height), 120);
    msg.textContent = workPhrases[0];
    let i = 0;
    phraseTimer = setInterval(() => { i = (i + 1) % workPhrases.length; msg.textContent = workPhrases[i]; }, 2600);
  } else {
    clearInterval(workTimer); clearInterval(phraseTimer);
    workTimer = phraseTimer = null;
  }
}

function renderStatus(s) {
  const name = s.project ? s.project.split(/[\\/]/).filter(Boolean).pop() : "Abrir projeto…";
  $("#projname").textContent = name;
  $("#project").title = s.project || "Abrir projeto";
  $("#working").hidden = !s.working;
  setWorking(!!s.working);
  $("#filesbtn").hidden = !s.project;
  if (!s.project) $("#filepanel").hidden = true;
  $("#convbtn").hidden = !s.project;
  if (s.project) updateConvButton(s.conv);
  const w = $("#warning");
  w.hidden = !s.warning;
  w.textContent = s.warning ? "⚠ " + s.warning : "";
  // barra de projeto, painéis e rodapé
  const mode = (config && config.level === "sugerir") ? "Modo: Sugerir" : "Modo: Automático";
  $("#st-proj").textContent = s.project ? name : "nenhum projeto";
  $("#st-mode").textContent = mode;
  $("#footer-mode").textContent = mode;
  $("#footer-project").textContent = s.project ? name : "—";
  $("#mp-proj").textContent = s.project ? ("Aberto: " + name) : "Nenhum projeto aberto.";
}

function startClock() {
  const t = $("#st-time");
  const tick = () => { t.textContent = new Date().toLocaleTimeString(); };
  tick();
  setInterval(tick, 1000);
}

async function checkAI() {
  const r = await api().CheckAI();
  const model = config && config.model && config.model !== "auto" ? config.model : "auto";
  const c = $("#connection");
  c.classList.toggle("online", !!r.ok);
  c.classList.toggle("off", !r.ok);
  c.innerHTML = "<i></i> " + (r.ok ? "IA LOCAL ATIVA · " + model : "IA LOCAL DESCONECTADA");
  c.title = r.message || "";
  $("#ada-presence").textContent = r.ok ? "● Online" : "○ Offline";
  $("#ada-presence").style.color = r.ok ? "var(--ok)" : "var(--muted)";
  $("#mp-ai").textContent = r.ok ? "✓ " + model : "○ Aguardando servidor";
  $("#mp-ai").classList.toggle("green", !!r.ok);
  $("#footer-ai").textContent = r.ok ? "ativa" : "offline";
  return r;
}

// ---------- checar ambiente da máquina ----------

async function runEnvCheck() {
  const box = $("#envreport");
  const btn = $("#envcheckbtn");
  box.innerHTML = "<p class='muted'>Verificando…</p>";
  btn.disabled = true;
  try {
    const r = await api().CheckEnvironment();
    btn.disabled = false;
    const groups = {};
    for (const it of r.items || []) (groups[it.group] = groups[it.group] || []).push(it);
    let html = "<p class='muted'>Sistema: <b>" + (r.os || "?") + "/" + (r.arch || "?") + "</b></p>";
    for (const g of Object.keys(groups)) {
      html += "<div class='envgroup'><h4>" + esc(g) + "</h4>";
      for (const it of groups[g]) {
        const icon = it.found ? "✅" : (it.optional ? "⚪" : "❌");
        const det = it.found ? esc(it.detail || "ok")
          : esc(it.detail || "não encontrado") + (it.hint ? " — <code>" + esc(it.hint) + "</code>" : "");
        html += "<div class='envitem'><span class='envicon'>" + icon + "</span>"
          + "<span class='envname'>" + esc(it.name) + "</span>"
          + "<span class='envdet'>" + det + "</span></div>";
      }
      html += "</div>";
    }
    box.innerHTML = html;
  } catch (e) {
    btn.disabled = false;
    box.innerHTML = "<p class='muted'>Falha ao checar: " + esc(String(e && e.message || e)) + "</p>";
  }
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

// ---------- cartões de tarefa ----------

const slug = (s) => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, "-");

function makeCard(t) {
  const c = $("#taskcard").content.firstElementChild.cloneNode(true);
  c.dataset.id = t.id;
  $(".del", c).onclick = () => removeTask(t.id);
  fillCard(c, t);
  return c;
}

function button(label, cls, fn) {
  const b = el("button", cls, label);
  b.type = "button"; // dentro do formulário de Ajustes, sem isto o botão "salva" o formulário
  b.onclick = fn;
  return b;
}

function colorDiff(pre, diff) {
  pre.textContent = "";
  for (const line of (diff || "").split("\n")) {
    const span = el("span", line.startsWith("+") && !line.startsWith("+++") ? "add"
      : line.startsWith("-") && !line.startsWith("---") ? "rem" : line.startsWith("@@") ? "hunk" : "", line + "\n");
    pre.append(span);
  }
}

function fillCard(c, t) {
  c._task = t;
  $(".goal", c).textContent = t.goal;
  const via = [t.assistant && t.assistant !== "programador" ? t.assistant : "", agentName(t.engine)].filter(Boolean).join(" · ");
  $(".via", c).textContent = via;
  const chip = $(".chip-status", c);
  chip.textContent = t.status;
  chip.className = "chip-status " + slug(t.status);
  $(".del", c).hidden = t.status === "trabalhando";
  let summary = t.summary || "";
  if (t.status === "aplicada") summary = `${summary}\n✓ aplicada • testes ${t.gates}` + (t.commit ? ` • commit ${t.commit}` : "");
  summary = summary.trim();
  $(".summary", c).textContent = summary;
  const files = $(".files", c);
  if (files._key !== (t.files || []).join("|")) {
    files._key = (t.files || []).join("|");
    files.textContent = "";
    for (const f of t.files || []) files.append(button(f, "file", () => viewFile(f)));
  }
  if (t.status !== "trabalhando") $(".live", c).textContent = "";
  renderSteps(c, t);
  const diff = $(".diff", c);
  diff.hidden = !t.diff;
  if (t.diff && diff._diff !== t.diff) { colorDiff($("pre", diff), t.diff); diff._diff = t.diff; }
  // aberto só enquanto espera revisão; quando o status muda, volta ao normal
  if (c._status !== t.status) diff.open = t.status === "para revisar";
  c._status = t.status;

  const a = $(".actions", c);
  a.textContent = "";
  const act = async (fn) => { const err = await fn(); if (err) say("notice error", err); refresh(); };
  switch (t.status) {
    case "trabalhando":
      a.append(button("Parar", "ghost small", () => api().Cancel()));
      break;
    case "na fila":
      break;
    case "para revisar":
      a.append(button("Aplicar", "primary", () => act(() => api().ApplyTask(t.id))),
               button("Descartar", "ghost", () => act(() => api().DiscardTask(t.id))));
      break;
    case "aplicada":
      a.append(button("Desfazer", "ghost small", () => act(() => api().UndoTask(t.id))));
      break;
    case "falhou":
    case "cancelada":
      a.append(button("Tentar de novo", "ghost small", () => submit(t.goal)));
      break;
  }
}

// ---------- etapas (como "View Steps" do AionUi: cada etapa abre e mostra o resultado) ----------

const ACTION_NAMES = {
  read_file: "Leu o arquivo", list_files: "Listou arquivos", search: "Buscou", edit_file: "Editou",
  write_file: "Gravou", run_gates: "Rodou os testes", run_command: "Executou comando",
  mcp_call: "Usou ferramenta", finish: "Terminou", "?": "Resposta inválida",
};

function stepBlock(s) {
  const d = el("details", "step");
  const sum = el("summary");
  sum.append(el("span", "mark " + (s.ok ? "ok" : "bad"), s.ok ? "✓" : "✖"),
    el("span", "", `${s.n}. ${ACTION_NAMES[s.action] || s.action}`),
    el("span", "target", s.target || ""));
  d.append(sum);
  const body = el("div", "stepbody");
  if (s.thought) body.append(el("div", "thought", "💭 " + s.thought));
  if (s.action === "run_command" || s.action === "mcp_call") {
    const box = el("div", "cmdbox");
    box.append(el("b", "", s.action === "run_command" ? "Comando: " : "Ferramenta: "), s.target || "");
    body.append(box);
  }
  const out = s.output ?? s.observation ?? "";
  if (out) body.append(el("pre", s.ok ? "" : "result-bad", out));
  d.append(body);
  return d;
}

function renderSteps(c, t) {
  const box = $(".steps", c), list = $(".steplist", c);
  let steps = t.steps || [];
  if (!steps.length) { // tarefas antigas: só o resumo de uma linha
    steps = (t.log || []).filter((l) => !l.startsWith("OBJETIVO: ")).map((l, i) => {
      const m = l.replace(/^\d+\.\s*/, "").split(" ");
      return { n: i + 1, action: m[0], target: m.slice(1).join(" ").replace(" ✖", ""), ok: !l.endsWith("✖") };
    });
  }
  if (list.childElementCount !== steps.length) {
    list.textContent = "";
    for (const s of steps) list.append(stepBlock(s));
  }
  $(".nsteps", c).textContent = steps.length;
  box.hidden = steps.length === 0;
  if (c._stepsStatus !== t.status) { box.open = t.status === "trabalhando"; c._stepsStatus = t.status; }
}

function upsertTask(t) {
  const i = tasks.findIndex((x) => x.id === t.id);
  if (i >= 0) tasks[i] = t; else tasks.unshift(t);
  let c = cards.get(t.id);
  if (!c) {
    $("#welcome").hidden = true;
    c = makeCard(t);
    cards.set(t.id, c);
    feed.append(c);
    scrollEnd();
  } else {
    const before = c._status;
    fillCard(c, t);
    // precisa de você: rola até os botões Aplicar/Descartar
    if (before !== t.status && t.status === "para revisar") c.scrollIntoView({ block: "end", behavior: "smooth" });
  }
  renderDrawer();
}

async function removeTask(id) {
  const err = await api().DeleteTask(id);
  if (err) return say("notice error", err);
  cards.get(id)?.remove();
  cards.delete(id);
  refresh();
}

function renderDrawer() {
  const active = tasks.filter((t) => ["na fila", "trabalhando", "para revisar", "falhou"].includes(t.status));
  const cnt = $("#taskcount");
  cnt.hidden = active.length === 0;
  cnt.textContent = active.length;
  if ($("#drawer").hidden) return;
  const list = $("#tasklist");
  list.textContent = "";
  if (!tasks.length) list.append(el("div", "empty", "Nenhuma tarefa. Tudo limpo."));
  for (const t of tasks) list.append(makeCard(t));
}

async function viewFile(rel) {
  const r = await api().ReadFile(rel);
  $("#viewername").textContent = rel;
  $("#viewertext").textContent = r.error ? "✖ " + r.error : r.text;
  $("#viewer").hidden = false;
}

// diff pendente de um arquivo: o pedaço dele dentro do diff de uma tarefa
// "para revisar" ou "aplicada" mais recente que o tenha mudado.
function fileDiffChunk(rel) {
  const t = tasks.find((x) => (x.files || []).includes(rel) && (x.status === "para revisar" || x.status === "aplicada") && x.diff);
  if (!t) return null;
  const parts = t.diff.split(/(?=^--- a\/)/m);
  const chunk = parts.find((p) => p.startsWith(`--- a/${rel}\n`));
  return chunk ? { task: t, chunk } : null;
}

// ---------- painel de arquivos ----------

async function loadFileTree() {
  const r = await api().ProjectFiles();
  const box = $("#filetree");
  box.textContent = "";
  $("#fileview").hidden = true;
  const files = r.files || [];
  if (!files.length) { box.append(el("div", "muted", "Nenhum arquivo.")); return; }
  let lastDir = null;
  for (const f of files) {
    const dir = f.includes("/") ? f.slice(0, f.lastIndexOf("/")) : "";
    if (dir !== lastDir) { box.append(el("div", "ftdir", dir || "/")); lastDir = dir; }
    const name = f.includes("/") ? f.slice(f.lastIndexOf("/") + 1) : f;
    box.append(button(name, "ftrow", () => openFileInPanel(f)));
  }
  if (r.truncated) box.append(el("div", "muted", "… lista cortada em 2000 arquivos"));
}

async function openFileInPanel(rel) {
  $("#fileviewname").textContent = rel;
  const pane = $("#fileview"), pre = $("#fileviewtext");
  pane.hidden = false;
  const pending = fileDiffChunk(rel);
  if (pending) {
    colorDiff(pre, pending.chunk);
  } else {
    const r = await api().ReadFile(rel);
    pre.textContent = r.error ? "✖ " + r.error : r.text;
  }
}

async function toggleFilePanel() {
  const p = $("#filepanel");
  p.hidden = !p.hidden;
  if (!p.hidden) loadFileTree();
}

// ---------- enviar ----------

// ---------- anexar arquivo ----------

let attachment = null; // {path, name, size, text?, binary?, tooBig?}

function fmtSize(n) {
  if (n < 1024) return n + " B";
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
  return (n / 1024 / 1024).toFixed(1) + " MB";
}

function renderAttachChip() {
  const box = $("#attachchip");
  box.textContent = "";
  box.hidden = !attachment;
  if (!attachment) return;
  box.append(el("span", "name", "📎 " + attachment.name));
  if (attachment.size != null) box.append(el("span", "size", fmtSize(attachment.size)));
  if (attachment.tooBig) box.append(el("span", "size", "— grande demais pra anexar o conteúdo; só o caminho vai no pedido"));
  else if (attachment.binary) box.append(el("span", "size", "— arquivo binário; só o caminho vai no pedido"));
  box.append(button("✕", "", () => { attachment = null; renderAttachChip(); }));
}

async function pickAttachment() {
  const p = await api().PickAttachmentPath();
  if (!p) return;
  // .zip não dá para "ler" como anexo (é binário); o normal é querer abri-lo
  // como projeto. Pergunta antes, pra não cair no erro de "projeto grande demais".
  if (/\.zip$/i.test(p) && confirm("Isso é um arquivo .zip.\n\nQuer importar como projeto? (descompacta numa pasta e abre pra IA analisar)\n\nOK = importar como projeto · Cancelar = anexar assim mesmo")) {
    const err = await api().OpenProject(p);
    if (err) return say("notice error", err);
    resetFeed();
    await refresh();
    const st = await api().State();
    if (st.status.project) say("notice", "Projeto importado: " + st.status.project + ". Agora peça, por exemplo, \"analise o projeto\".");
    return;
  }
  const r = await api().ReadAttachment(p);
  if (r.error) { say("notice error", r.error); return; }
  attachment = { path: p, ...r };
  renderAttachChip();
  input.focus();
}

// attachmentBlock: o que entra no pedido mandado pra IA (depois do que você
// escreveu, pra não atrapalhar o reconhecimento de "isso é uma tarefa").
function attachmentBlock(att) {
  if (att.text != null) return `

ANEXO (${att.name}, ${fmtSize(att.size)}):
\`\`\`
${att.text}
\`\`\``;
  if (att.tooBig) return `

ANEXO: ${att.path} (${fmtSize(att.size)}, grande demais para incluir aqui — leia com read_file em partes se estiver dentro do projeto).`;
  return `

ANEXO: ${att.path} (${fmtSize(att.size)}, arquivo binário — o conteúdo não pode ser lido nem analisado, nenhuma ferramenta mostra o que tem dentro; use só o nome, o tamanho e o caminho).`;
}

async function submit(text) {
  text = (text ?? input.value).trim();
  const att = attachment;
  if (!text && !att) return;
  input.value = "";
  autosize();
  attachment = null;
  renderAttachChip();
  say("user", text + (att ? `\n📎 ${att.name}` : ""));
  const sent = (text || "veja o anexo") + (att ? attachmentBlock(att) : "");
  const r = await api().Send(sent);
  if (r.error) {
    if (r.error.includes("abra um projeto")) {
      say("notice", "Primeiro escolha a pasta do projeto.");
      return pickProject();
    }
    return say("notice error", r.error);
  }
  if (r.kind === "undo") say("notice", "Desfeito.");
  else if (r.kind === "apply") say("notice", "Aplicado.");
  else if (r.kind === "reject") say("notice", "Descartado.");
}

function resetFeed() {
  loadChoices();
  $("#filepanel").hidden = true;
  attachment = null;
  renderAttachChip();
  for (const c of cards.values()) c.remove();
  cards.clear();
  for (const m of chatbox.querySelectorAll(".msg")) m.remove(); // mantém a saudação da Ada
  $("#welcome").hidden = false;
}

// ---------- conversas ----------

let conversations = [], activeConvId = "";

async function updateConvButton(convId) {
  activeConvId = convId || activeConvId;
  let c = conversations.find((x) => x.id === activeConvId);
  if (!c) { conversations = await api().Conversations(); c = conversations.find((x) => x.id === activeConvId); }
  $("#convbtn").textContent = c ? c.title : "Conversa";
}

async function toggleConvMenu() {
  const menu = $("#convmenu");
  if (!menu.hidden) { menu.hidden = true; return; }
  conversations = await api().Conversations();
  const st = await api().State();
  activeConvId = st.status.conv;
  updateConvButton(activeConvId);
  const list = $("#convlist");
  list.textContent = "";
  for (const c of conversations) {
    const row = el("div", "convrow" + (c.id === activeConvId ? " current" : ""));
    const open = el("button", "menu-item");
    open.append(el("span", "", c.title));
    open.onclick = async () => {
      menu.hidden = true;
      const err = await api().SwitchConversation(c.id);
      if (err) return say("notice error", err);
      resetFeed();
      await refresh();
      updateConvButton(c.id);
    };
    const ren = button("✎", "ghost small", async (ev) => {
      ev.stopPropagation();
      const title = window.prompt("Nome da conversa:", c.title);
      if (title == null) return;
      await api().RenameConversation(c.id, title);
      toggleConvMenu(); toggleConvMenu();
    });
    row.append(open, ren);
    if (conversations.length > 1) {
      const del = button("✕", "ghost small", async (ev) => {
        ev.stopPropagation();
        const r = await api().DeleteConversation(c.id);
        if (r.error) return say("notice error", r.error);
        menu.hidden = true;
        if (c.id === activeConvId) { resetFeed(); await refresh(); }
        updateConvButton(r.conversation ? r.conversation.id : "");
      });
      del.title = "Apaga a conversa e as tarefas dela";
      row.append(del);
    }
    list.append(row);
  }
  menu.hidden = false;
}

async function toggleProjMenu() {
  const menu = $("#projmenu");
  if (!menu.hidden) { menu.hidden = true; return; }
  const st = await api().State();
  const list = $("#recent");
  list.textContent = "";
  const recent = st.config.recent_projects || [];
  if (!recent.length) list.append(el("div", "muted menu-note", "Nenhum projeto ainda."));
  for (const p of recent) {
    const row = el("div", "recent" + (p === st.status.project ? " current" : ""));
    const open = el("button", "menu-item");
    open.append(el("span", "", p.split(/[\\/]/).filter(Boolean).pop()), el("small", "", p));
    open.onclick = async () => {
      menu.hidden = true;
      const err = await api().OpenProject(p);
      if (err) return say("notice error", err);
      resetFeed(); refresh();
    };
    const del = button("✕", "ghost small", async () => {
      const err = await api().RemoveProject(p);
      if (err) return say("notice error", err);
      if (p === st.status.project) resetFeed();
      menu.hidden = true;
      say("notice", `Projeto removido da lista: ${p}`);
      refresh();
    });
    del.title = "Remover da lista e apagar as tarefas (não apaga os arquivos)";
    row.append(open, del);
    list.append(row);
  }
  $("#closeproj").hidden = $("#openfolder").hidden = !st.status.project;
  menu.hidden = false;
}

async function pickProject() {
  const err = await api().PickProject();
  if (err) say("notice error", err);
  resetFeed();
  refresh();
}

function autosize() { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 180) + "px"; }

// ---------- ajustes ----------

function reva(cfg) {
  cfg.mcp = cfg.mcp || [];
  let r = cfg.mcp.find((m) => m.name === "ReVa");
  if (!r) { r = { name: "ReVa", url: "http://localhost:8090/mcp/message", enabled: false }; cfg.mcp.push(r); }
  return r;
}

function nav(cfg) {
  cfg.mcp = cfg.mcp || [];
  return cfg.mcp.find((m) => m.name === "Navegador");
}

function visualRobot(cfg) {
  cfg.mcp = cfg.mcp || [];
  return cfg.mcp.find((m) => m.name === "Midscene");
}

function strixAudit(cfg) {
  cfg.mcp = cfg.mcp || [];
  return cfg.mcp.find((m) => m.name === "Strix");
}

function deskwin(cfg) {
  cfg.mcp = cfg.mcp || [];
  // o robô de desktop do sistema atual: DesktopWin (Windows) ou DesktopLinux
  return cfg.mcp.find((m) => m.name === "DesktopWin" || m.name === "DesktopLinux");
}

// Preenche a lista de modelos: "auto" + os modelos do servidor (escolha manual).
let providers = [];
const isLocal = (id) => !id || id === "local";
const providerOf = (id) => providers.find((p) => p.id === (id || "local")) || providers[0];

async function loadModels(baseURL, current) {
  const f = $("#settingsform"), sel = f.model;
  const r = await api().ListModels(baseURL, f.api_key.value.trim());
  sel.textContent = "";
  const auto = el("option", "", "auto — o Fábrica escolhe" + (r.auto ? ` (agora: ${r.auto})` : " um modelo de código"));
  auto.value = "auto";
  sel.append(auto);
  for (const m of r.models || []) {
    const o = el("option", "", m);
    o.value = m;
    sel.append(o);
  }
  if (current && current !== "auto" && !(r.models || []).includes(current)) {
    const o = el("option", "", current + " (não encontrado no servidor)");
    o.value = current;
    sel.append(o);
  }
  sel.value = current || "auto";
  $("#modelhint").textContent = (r.models || []).length
    ? `${r.models.length} modelo(s) no servidor. "auto" escolhe um de código; ou escolha um você mesmo.`
    : "Abra o servidor de IA e clique em Testar conexão para ver seus modelos.";
  const chips = $("#modelchips");
  chips.textContent = "";
  chips.hidden = !(r.models || []).length;
  for (const m of r.models || []) {
    const b = el("button", "chip", m);
    b.type = "button";
    b.onclick = () => { sel.value = m; };
    chips.append(b);
  }
}

// Troca de provedor: preenche o endereço e mostra a chave quando é nuvem.
function showProvider(id, keepURL) {
  const f = $("#settingsform"), p = providerOf(id);
  $("#cloudbox").hidden = isLocal(id);
  f.api_key.value = isLocal(id) ? (config.api_key || "") : ((config.keys || {})[id] || "");
  if (!keepURL) f.base_url.value = isLocal(id) ? (isLocal(config.provider) ? config.base_url : "http://localhost:8080/v1") : p.base_url;
  $("#getkey").onclick = () => p.key_url && api().OpenURL(p.key_url);
}

// ---------- skills e plugins ----------

async function loadSkills() {
  const r = await api().Skills();
  const box = $("#skilllist");
  box.textContent = "";
  const row = (key, title, source, desc, enabled, removable) => {
    const d = el("div", "skill");
    const cb = el("input"); cb.type = "checkbox"; cb.checked = enabled; cb.dataset.skill = key;
    cb.onchange = async () => { const err = await api().SetEnabled(key, cb.checked); if (err) $("#skillres").textContent = "✖ " + err; await refresh(); };
    const info = el("div", "info");
    const t = el("b", "", title); info.append(t, el("span", "src", source), el("span", "desc", desc));
    d.append(cb, info);
    if (removable) d.append(button("✕", "ghost small", async () => {
      const err = await api().RemoveSkill(key);
      $("#skillres").textContent = err ? "✖ " + err : `Removido: ${title}`;
      loadSkills();
    }));
    box.append(d);
  };
  for (const p of r.plugins || []) {
    const tools = (p.mcp || []).length;
    row("plugin:" + p.name, p.name, "plugin", `${p.description || ""} (${p.skills} skill(s)${tools ? `, ${tools} ferramenta(s)` : ""})`, p.enabled, true);
  }
  for (const s of r.skills || []) row(s.name, "/" + s.name, s.source, s.description, s.enabled, s.removable);
  if (!box.childElementCount) box.append(el("div", "muted", "Nenhuma skill."));
}

async function installSkills() {
  const src = $("#skillsrc").value.trim();
  if (!src) return;
  $("#skillres").textContent = "instalando…";
  const r = await api().InstallSkills(src);
  if (r.error) { $("#skillres").textContent = "✖ " + r.error; return; }
  const i = r.installed;
  $("#skillres").textContent = `✓ Instalado: ${[...(i.skills || []), ...(i.plugins || []).map((p) => "plugin " + p)].join(", ")}`;
  $("#skillsrc").value = "";
  loadSkills();
}

async function openSettings() {
  const f = $("#settingsform"), c = config;
  showTab("ia");
  if (!providers.length) providers = await api().Providers();
  f.provider.textContent = "";
  for (const p of providers) { const o = el("option", "", p.name); o.value = p.id; f.provider.append(o); }
  f.provider.value = c.provider || "local";
  f.base_url.value = c.base_url;
  showProvider(f.provider.value, true);
  f.provider.onchange = () => { showProvider(f.provider.value, false); loadModels(f.base_url.value.trim(), "auto"); };
  loadModels(c.base_url, c.model);
  loadSkills();
  $("#skillinstall").onclick = installSkills;
  $("#skillsrc").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); installSkills(); } };
  $("#skillzip").onclick = async () => { const p = await api().PickZipPath(); if (p) $("#skillsrc").value = p; };
  $("#envcheckbtn").onclick = runEnvCheck;
  f.level.value = c.level;
  f.green_mode.checked = c.green_mode; f.auto_fix_gates.checked = c.auto_fix_gates;
  f.on_open_init.checked = c.on_open_init; f.max_steps.value = c.max_steps;
  f.max_parallel.value = c.max_parallel || 1;
  f.auto_commit.checked = c.auto_commit;
  f.native_tools.checked = !c.no_native_tools;
  const r = reva(c);
  f.reva_enabled.checked = r.enabled; f.reva_url.value = r.url;
  const n = nav(c);
  f.nav_enabled.checked = !!(n && n.enabled);
  f.nav_show.checked = !(n && (n.args || []).includes("--headless"));
  const vr = visualRobot(c), vis = c.vision || {};
  f.visual_enabled.checked = !!(vr && vr.enabled);
  f.visual_enabled.closest("label").hidden = !vr;
  f.vision_url.value = vis.base_url || ""; f.vision_model.value = vis.model || "";
  f.vision_family.value = vis.family || "qwen3-vl"; f.vision_key.value = vis.api_key || "";
  const sx = strixAudit(c), stx = c.strix || {};
  f.strix_enabled.checked = !!(sx && sx.enabled);
  f.strix_enabled.closest("label").hidden = !sx;
  f.strix_llm.value = stx.llm || ""; f.strix_key.value = stx.api_key || "";
  f.strix_base.value = stx.api_base || ""; f.strix_budget.value = stx.max_budget || "";
  const dw = deskwin(c);
  f.desktop_enabled.checked = !!(dw && dw.enabled);
  f.desktop_enabled.closest("label").hidden = !dw; // só aparece no Windows (onde o servidor existe)
  const dirs = $("#dirs"); dirs.textContent = "";
  (c.allowed_dirs || []).forEach((d, i) => {
    const row = el("div", "dir"); row.append(el("span", "", d));
    row.append(button("remover", "ghost small", () => { c.allowed_dirs.splice(i, 1); openSettings(); }));
    dirs.append(row);
  });
  if (!(c.allowed_dirs || []).length) dirs.append(el("div", "muted", "nenhuma"));
  api().State().then((st) => {
    $("#mcpstatus").textContent = (st.status.mcp || []).map((m) =>
      `${m.name}: ${m.connected ? `conectado (${m.tools} ferramentas)` : m.error || "desligado"}`).join("\n");
  });
  $("#checkres").textContent = "";
  loadAgents();
  loadSchedules();
  $("#settings").hidden = false;
}

// ---------- agendamentos ----------

function fmtSchedule(s) {
  if (s.kind === "interval") return `a cada ${s.minutes} minuto(s)`;
  if (s.kind === "cron") return `cron: ${s.cron}`;
  return `uma vez em ${new Date(s.at).toLocaleString()}`;
}

async function loadSchedules() {
  const list = await api().Schedules();
  const box = $("#schedlist");
  box.textContent = "";
  for (const s of list || []) {
    const d = el("div", "skill");
    const cb = el("input"); cb.type = "checkbox"; cb.checked = s.enabled;
    cb.onchange = async () => { await api().SetScheduleEnabled(s.id, cb.checked); loadSchedules(); };
    const info = el("div", "info");
    const next = s.enabled && s.next_run ? ` · próxima: ${new Date(s.next_run).toLocaleString()}` : " · desligado";
    info.append(el("b", "", s.text), el("span", "src", fmtSchedule(s)), el("span", "desc", next));
    d.append(cb, info, button("✕", "ghost small", async () => { await api().RemoveSchedule(s.id); loadSchedules(); }));
    box.append(d);
  }
  if (!box.childElementCount) box.append(el("div", "muted", "Nenhum agendamento neste projeto."));
}

function schedKindChanged() {
  const k = $("#schedkind").value;
  $("#schedminutes").hidden = k !== "interval";
  $("#schedcron").hidden = k !== "cron";
  $("#schedat").hidden = k !== "once";
}

async function addSchedule() {
  const text = $("#schedtext").value.trim();
  if (!text) return;
  const k = $("#schedkind").value;
  const minutes = parseInt($("#schedminutes").value, 10) || 0;
  const cron = $("#schedcron").value.trim();
  const at = $("#schedat").value ? new Date($("#schedat").value).toISOString() : "";
  const r = await api().AddSchedule(text, k, cron, minutes, at);
  $("#schedres").textContent = r.error ? "✖ " + r.error : "✓ agendado";
  if (!r.error) { $("#schedtext").value = ""; loadSchedules(); }
}

function showTab(name) {
  for (const b of document.querySelectorAll(".tabs button")) b.classList.toggle("on", b.dataset.tab === name);
  for (const s of document.querySelectorAll("section.tab")) s.hidden = s.dataset.tab !== name;
}

async function loadAgents() {
  const r = await api().Choices();
  const box = $("#agentlist");
  box.textContent = "";
  for (const a of r.agents || []) {
    const d = el("div", "skill");
    const info = el("div", "info");
    info.append(el("b", "", a.name), el("span", "src", a.found ? "instalado" : "não instalado"),
      el("span", "desc", a.found ? a.path : "Para instalar: " + a.install));
    d.append(info);
    box.append(d);
  }
}

async function saveSettings(ev) {
  ev.preventDefault();
  const f = ev.target, c = structuredClone(config);
  c.provider = f.provider.value || "local";
  if (!isLocal(c.provider) && isLocal(config.provider) &&
      !window.confirm(`Usar ${providerOf(c.provider).name}?\n\nO código do projeto e os pedidos serão enviados para esse serviço na nuvem.`)) return;
  if (isLocal(c.provider)) c.api_key = f.api_key.value.trim();
  else c.keys = { ...(c.keys || {}), [c.provider]: f.api_key.value.trim() };
  c.base_url = f.base_url.value.trim(); c.model = f.model.value || "auto";
  c.level = f.level.value; c.green_mode = f.green_mode.checked; c.auto_fix_gates = f.auto_fix_gates.checked;
  c.on_open_init = f.on_open_init.checked; c.max_steps = parseInt(f.max_steps.value, 10) || 25;
  c.max_parallel = parseInt(f.max_parallel.value, 10) || 1;
  c.auto_commit = f.auto_commit.checked;
  c.no_native_tools = !f.native_tools.checked;
  c.allowed_dirs = config.allowed_dirs;
  const r = reva(c); r.enabled = f.reva_enabled.checked; r.url = f.reva_url.value.trim();
  const n = nav(c);
  if (n) {
    n.enabled = f.nav_enabled.checked;
    n.args = (n.args || []).filter((a) => a !== "--headless");
    if (!f.nav_show.checked) n.args.push("--headless");
  }
  const vr = visualRobot(c);
  if (vr) vr.enabled = f.visual_enabled.checked;
  c.vision = { base_url: f.vision_url.value.trim(), model: f.vision_model.value.trim(),
    family: f.vision_family.value, api_key: f.vision_key.value.trim() };
  const sx = strixAudit(c);
  if (sx) sx.enabled = f.strix_enabled.checked;
  c.strix = { llm: f.strix_llm.value.trim(), api_key: f.strix_key.value.trim(),
    api_base: f.strix_base.value.trim(), max_budget: parseFloat(f.strix_budget.value) || 0 };
  const dw = deskwin(c);
  if (dw) dw.enabled = f.desktop_enabled.checked;
  const err = await api().SaveConfig(c);
  if (err) return say("notice error", err);
  $("#settings").hidden = true;
  await refresh();
  checkAI();
}

// ---------- ligações ----------

function bind() {
  $("#send").onclick = () => submit();
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } });
  input.addEventListener("input", autosize);
  for (const c of document.querySelectorAll(".chip")) c.onclick = () => submit(c.textContent);
  for (const q of document.querySelectorAll(".quick")) q.onclick = () => { input.value = q.dataset.prompt; input.focus(); autosize(); };
  $("#project").onclick = toggleProjMenu;
  $("#convbtn").onclick = toggleConvMenu;
  $("#newconv").onclick = async () => {
    const c = await api().NewConversation("");
    $("#convmenu").hidden = true;
    resetFeed();
    await refresh();
    updateConvButton(c.conversation.id);
  };
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#convmenu") && !e.target.closest("#convbtn")) $("#convmenu").hidden = true;
  });
  $("#openother").onclick = () => { $("#projmenu").hidden = true; pickProject(); };
  $("#importzip").onclick = async () => {
    $("#projmenu").hidden = true;
    const before = (await api().State()).status.project;
    const err = await api().ImportZip();
    if (err) return say("notice error", err);
    resetFeed();
    await refresh();
    const st = await api().State();
    if (st.status.project && st.status.project !== before) say("notice", "ZIP importado em " + st.status.project);
  };
  $("#closeproj").onclick = async () => { $("#projmenu").hidden = true; await api().CloseProject(); resetFeed(); refresh(); };
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#projmenu") && !e.target.closest("#project")) $("#projmenu").hidden = true;
  });
  $("#openfolder").onclick = () => { $("#projmenu").hidden = true; api().OpenFolder(); };
  $("#tasksbtn").onclick = () => { $("#drawer").hidden = !$("#drawer").hidden; renderDrawer(); };
  $("#filesbtn").onclick = toggleFilePanel;
  $("#filebackbtn").onclick = () => { $("#fileview").hidden = true; };
  $("#clearbtn").onclick = async () => {
    const n = await api().ClearFinished();
    for (const [id, c] of cards) if (!["na fila", "trabalhando", "para revisar", "falhou"].includes(c._task?.status)) { c.remove(); cards.delete(id); }
    say("notice", `${n} tarefa(s) encerrada(s) apagada(s).`);
    refresh();
  };
  $("#settingsbtn").onclick = openSettings;
  for (const b of document.querySelectorAll(".tabs button")) b.onclick = () => showTab(b.dataset.tab);
  $("#who").onclick = toggleWho;
  $("#attachbtn").onclick = pickAttachment;
  $("#schedkind").onchange = schedKindChanged;
  $("#schedadd").onclick = addSchedule;
  input.addEventListener("input", slashMenu);
  input.addEventListener("keydown", slashKeys, true);
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#whomenu") && !e.target.closest("#who")) $("#whomenu").hidden = true;
    if (!e.target.closest("#slashmenu")) $("#slashmenu").hidden = true;
  });
  $("#settingsform").onsubmit = saveSettings;
  $("#checkai").onclick = async () => {
    const f = $("#settingsform");
    $("#checkres").textContent = "testando…";
    const r = await api().CheckAIAt(f.base_url.value.trim(), f.model.value || "auto", f.api_key.value.trim(), isLocal(f.provider.value));
    if (!r.ok && r.found) {
      f.base_url.value = r.found.url;
      await loadModels(r.found.url, "auto");
      $("#checkres").textContent = `✓ Achei a IA no ${r.found.name} (modelo ${r.found.model}). Endereço preenchido — clique em Salvar.`;
      return;
    }
    $("#checkres").textContent = (r.ok ? "✓ " : "✖ ") + r.message;
    if (r.ok) loadModels(f.base_url.value.trim(), f.model.value || "auto");
  };
  for (const b of document.querySelectorAll("[data-close]")) b.onclick = () => { $("#" + b.dataset.close).hidden = true; };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") for (const id of ["settings", "drawer", "viewer", "projmenu", "whomenu", "slashmenu", "filepanel", "convmenu"]) $("#" + id).hidden = true;
  });

  const on = window.runtime.EventsOn;
  on("task", upsertTask);
  on("tasks", refresh);
  on("status", (s) => renderStatus(s));
  on("notice", (m) => say("notice", m));
  on("chat", (piece) => {
    if (!chatEl) chatEl = say("ai", "");
    chatEl.textContent += piece;
    scrollChat();
  });
  on("chat_done", (r) => { if (r && r.error) { (chatEl || say("ai", "")).textContent = "✖ " + r.error; chatEl?.classList.add("error"); } chatEl = null; });
  on("step", ({ task, event }) => {
    const c = cards.get(task);
    if (!c) return;
    const live = $(".live", c);
    if (event.kind === "thinking") live.textContent = `passo ${event.n}: pensando…`;
    else if (event.kind === "tokens") {
      const act = event.action ? ` → ${ACTION_NAMES[event.action] || event.action}` : "";
      live.textContent = `passo ${event.n}${act} · ~${event.text} tokens` + (event.thought ? `\n💭 ${event.thought}` : "");
    }
    else if (event.kind === "gates") live.textContent = "rodando os testes…";
    else if (event.kind === "live") live.textContent = event.text;
    else if (event.kind === "step" && event.step) {
      const s = event.step;
      live.textContent = `${s.ok ? "✓" : "✖"} ${s.action} ${s.target || ""}`;
      const box = $(".steps", c), list = $(".steplist", c);
      list.append(stepBlock(s));
      $(".nsteps", c).textContent = list.childElementCount;
      box.hidden = false;
      box.open = true;
    }
  });
  on("gates", (rs) => {
    if (!rs || !rs.length) return say("notice", "Nenhum teste ou compilação encontrado neste projeto.");
    const bad = rs.filter((r) => r.status !== "PASS");
    say("notice", bad.length ? `Testes: ✖ ${bad.map((r) => r.name).join(", ")} falharam.` : `Testes: ✓ ${rs.length} verdes.`);
  });
}

// ---------- assistente e quem faz (um botão só, ao lado da caixa de texto) ----------

let choices = { assistants: [], agents: [], commands: [] };
const agentName = (id) => (id ? ((choices.agents || []).find((a) => a.id === id)?.name || id) : "");

async function loadChoices() {
  choices = await api().Choices();
  const a = (choices.assistants || []).find((x) => x.id === choices.assistant) || (choices.assistants || [])[0];
  $("#whoicon").textContent = a ? a.icon : "🛠";
  $("#whoname").textContent = (a ? a.name : "Programador") + (choices.engine ? " · " + agentName(choices.engine) : "");
}

async function toggleWho() {
  const m = $("#whomenu");
  if (!m.hidden) { m.hidden = true; return; }
  await loadChoices();
  m.textContent = "";
  const pick = async (assistant, engine) => {
    const err = await api().Choose(assistant, engine);
    if (err) say("notice error", err);
    m.hidden = true;
    loadChoices();
  };
  m.append(el("div", "menu-title", "Assistente"));
  for (const a of choices.assistants || []) {
    const b = button("", "menu-item" + (a.id === (choices.assistant || "programador") ? " current" : ""), () => pick(a.id, choices.engine || ""));
    b.append(el("span", "", `${a.icon} ${a.name}`), el("small", "", a.description || ""));
    b.dataset.assistant = a.id;
    m.append(b);
  }
  m.append(el("div", "menu-title", "Quem faz"));
  const eng = [{ id: "", name: "Fábrica (modelo dos Ajustes)", found: true }, ...(choices.agents || []).filter((a) => a.found)];
  for (const a of eng) {
    const b = button(a.name, "menu-item" + (a.id === (choices.engine || "") ? " current" : ""), () => pick(choices.assistant || "", a.id));
    b.dataset.engine = a.id;
    m.append(b);
  }
  if (eng.length === 1) m.append(el("p", "muted menu-note", "Claude Code, Codex e outros aparecem aqui quando estão instalados (veja Ajustes → Ferramentas)."));
  m.hidden = false;
}

// ---------- menu de /comandos ----------

let slashSel = 0;
function slashItems() {
  const v = input.value;
  if (!v.startsWith("/") || v.includes(" ")) return [];
  const q = v.slice(1).toLowerCase();
  return (choices.commands || []).filter((c) => c.name.toLowerCase().includes(q)).slice(0, 8);
}

function slashMenu() {
  const m = $("#slashmenu"), items = slashItems();
  m.textContent = "";
  m.hidden = !items.length;
  slashSel = Math.min(slashSel, Math.max(items.length - 1, 0));
  items.forEach((c, i) => {
    const b = button("", "menu-item" + (i === slashSel ? " current" : ""), () => slashPick(c));
    b.append(el("span", "", "/" + c.name + (c.hint ? " " + c.hint : "")), el("small", "", c.description || ""));
    m.append(b);
  });
}

function slashPick(c) {
  input.value = "/" + c.name + " ";
  $("#slashmenu").hidden = true;
  input.focus();
}

function slashKeys(e) {
  if ($("#slashmenu").hidden) return;
  const items = slashItems();
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    slashSel = (slashSel + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length;
    slashMenu();
  } else if ((e.key === "Tab" || e.key === "Enter") && items[slashSel]) {
    e.preventDefault();
    e.stopImmediatePropagation();
    slashPick(items[slashSel]);
  }
}

window.addEventListener("DOMContentLoaded", async () => {
  bind();
  startClock();
  loadChoices();
  await refresh();
  checkAI();
  input.focus();
});
