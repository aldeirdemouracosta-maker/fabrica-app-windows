// Robô de teste: abre a tela real (fabrica-web) num navegador e clica em
// todos os botões, conferindo a tela e os arquivos do projeto.
// Uso: node e2e/e2e.cjs URL PASTA_DO_PROJETO PASTA_DE_PRINTS
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [url, proj, shots] = process.argv.slice(2);
let zipNext = null; // próxima resposta para a pergunta de caminho (.zip)
let attachNext = null; // próxima resposta para a pergunta de caminho (anexar arquivo)
const calc = () => fs.readFileSync(path.join(proj, "calc.go"), "utf8");
let n = 0;
const ok = (msg) => console.log(`✓ ${++n}. ${msg}`);

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1180, height: 800 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const dialogs = [];
  page.on("dialog", (d) => {
    dialogs.push(d.message());
    if (d.type() !== "prompt") return d.accept();
    if (d.message().includes("anexar")) {
      const answer = attachNext || "";
      attachNext = null;
      return d.accept(answer);
    }
    const answer = zipNext || proj;
    zipNext = null;
    d.accept(answer);
  });
  const shot = (name) => page.screenshot({ path: path.join(shots, `${String(n).padStart(2, "0")}-${name}.png`) });
  const card = (goal) => page.locator("#feed .task", { hasText: goal });
  const status = (goal, s) => card(goal).locator(".chip-status", { hasText: s }).waitFor({ timeout: 60000 });
  const send = async (text) => { await page.fill("#input", text); await page.press("#input", "Enter"); };

  await page.goto(url);
  await page.locator("#projname", { hasText: "Abrir projeto" }).waitFor();
  ok("tela abre sem projeto");

  // Ajustes: endereço da IA, testar conexão, desligar modo verde, salvar
  await page.click("#settingsbtn");
  await page.fill("input[name=base_url]", process.env.FAKE_AI || "http://127.0.0.1:18080/v1");
  await page.click("[data-tab=auto]");
  await page.uncheck("input[name=green_mode]");
  await page.click("[data-tab=ia]");
  await page.uncheck("input[name=native_tools]");
  await page.click("#checkai");
  await page.locator("#checkres", { hasText: "IA conectada: qwen2.5-coder:7b" }).waitFor();
  // lista de modelos: auto (escolhe o de código, não o de decompilação) + manual
  await page.locator("select[name=model] option", { hasText: "llm4decompile-cpu:latest" }).waitFor({ state: "attached" });
  const autoLabel = await page.locator("select[name=model] option[value=auto]").textContent();
  if (!autoLabel.includes("qwen2.5-coder:7b")) throw new Error("auto não escolheu o modelo de código: " + autoLabel);
  await page.selectOption("select[name=model]", "qwen2.5-coder:7b");
  await shot("ajustes");
  await page.click("#settingsform button[type=submit]");
  await page.locator("#settings").waitFor({ state: "hidden" });
  const savedCfg = (await page.evaluate(() => window.go.main.App.State())).config;
  if (savedCfg.model !== "qwen2.5-coder:7b") throw new Error("modelo escolhido à mão não salvou: " + savedCfg.model);
  if (!savedCfg.no_native_tools) throw new Error("desligar o tool calling nativo não salvou");
  await page.click("#settingsbtn");
  await page.check("input[name=native_tools]");
  await page.click("#settingsform button[type=submit]");
  await page.locator("#settings").waitFor({ state: "hidden" }); // o salvar é assíncrono
  if ((await page.evaluate(() => window.go.main.App.State())).config.no_native_tools) throw new Error("religar não salvou");
  ok("Ajustes: Testar conexão, lista de modelos (auto e manual) e Salvar");

  // Provedor na nuvem: escolher ChatGPT preenche o endereço e pede a chave; volta para Local
  await page.click("#settingsbtn");
  await page.selectOption("select[name=provider]", "openai");
  if ((await page.inputValue("input[name=base_url]")) !== "https://api.openai.com/v1") throw new Error("endereço da OpenAI não preenchido");
  await page.locator("#cloudbox").waitFor();
  await page.fill("input[name=api_key]", "sk-teste-123");
  await page.click("#settingsform button[type=submit]"); // pede confirmação (aceita)
  await page.locator("#settings").waitFor({ state: "hidden" });
  let cfgNow = (await page.evaluate(() => window.go.main.App.State())).config;
  if (cfgNow.provider !== "openai" || cfgNow.keys.openai !== "sk-teste-123" || !dialogs.some((d) => d.includes("nuvem"))) throw new Error("provedor/chave não salvos: " + JSON.stringify(cfgNow.keys));
  await page.click("#settingsbtn");
  await page.selectOption("select[name=provider]", "local");
  await page.fill("input[name=base_url]", process.env.FAKE_AI || "http://127.0.0.1:18080/v1");
  await page.click("#settingsform button[type=submit]");
  await page.locator("#settings").waitFor({ state: "hidden" }); // o salvar é assíncrono
  cfgNow = (await page.evaluate(() => window.go.main.App.State())).config;
  if (cfgNow.provider !== "local" || cfgNow.keys.openai !== "sk-teste-123") throw new Error("voltar para Local falhou");
  ok("Ajustes: provedor na nuvem (ChatGPT) com chave, aviso e volta para Local");

  // Skills: lista com as embutidas, desligar, instalar de pasta, chamar com /nome e remover
  await page.click("#settingsbtn");
  await page.click("[data-tab=skills]");
  await page.locator("#skilllist .skill", { hasText: "/revisar-codigo" }).waitFor();
  await page.locator('#skilllist input[data-skill="refatorar"]').uncheck();
  await page.waitForTimeout(300);
  if (!(await page.evaluate(() => window.go.main.App.State())).config.disabled.includes("refatorar")) throw new Error("desligar skill não salvou");
  await page.locator('#skilllist input[data-skill="refatorar"]').check();
  await page.fill("#skillsrc", process.env.E2E_SKILL);
  await page.click("#skillinstall");
  await page.locator("#skillres", { hasText: "Instalado: minha-skill" }).waitFor();
  await page.locator("#skilllist .skill", { hasText: "/minha-skill" }).waitFor();
  await shot("skills");
  await page.click("[data-close=settings]");
  ok("Skills: lista, desligar/ligar e instalar de pasta");

  // Robô de tela: liga, sem mostrar navegador, confere que salvou; depois desliga
  const navCfg = async () => (await page.evaluate(() => window.go.main.App.State())).config.mcp.find((m) => m.name === "Navegador");
  await page.click("#settingsbtn");
  await page.click("[data-tab=ferr]");
  await page.locator("#agentlist .skill", { hasText: "Claude Code" }).waitFor();
  await page.check("input[name=nav_enabled]");
  await page.uncheck("input[name=nav_show]");
  await page.click("#settingsform button[type=submit]");
  await page.locator("#settings").waitFor({ state: "hidden" }); // o salvar é assíncrono
  let nc = await navCfg();
  if (!nc.enabled || !nc.args.includes("--headless") || !nc.args.some((a) => a.startsWith("@playwright/mcp@"))) throw new Error("robô de tela não salvou: " + JSON.stringify(nc));
  await page.click("#settingsbtn");
  await page.click("[data-tab=ferr]");
  if (!(await page.isChecked("input[name=nav_enabled]")) || (await page.isChecked("input[name=nav_show]"))) throw new Error("Ajustes não mostram o que foi salvo");
  await page.uncheck("input[name=nav_enabled]");
  await page.check("input[name=nav_show]");
  await page.click("#settingsform button[type=submit]");
  await page.locator("#settings").waitFor({ state: "hidden" }); // o salvar é assíncrono
  nc = await navCfg();
  if (nc.enabled || nc.args.includes("--headless")) throw new Error("desligar o robô não salvou");
  ok("Ajustes: liga e desliga o robô de tela (Playwright)");

  // Menu de projetos → Abrir outra pasta
  await page.click("#project");
  await page.click("#openother");
  await page.locator("#projname", { hasText: path.basename(proj) }).waitFor();
  ok("Abrir outra pasta… abre o projeto");

  // Botão do compositor: escolher o assistente; menu de /comandos com Tab
  await page.click("#who");
  await page.locator("#whomenu [data-assistant=testador]").click();
  await page.locator("#whoname", { hasText: "Testador" }).waitFor();
  if ((await page.evaluate(() => window.go.main.App.State())).config.assistant !== "testador") throw new Error("assistente não salvou");
  await page.click("#who");
  await page.locator("#whomenu [data-engine='']").waitFor();
  await shot("assistente");
  await page.locator("#whomenu [data-assistant=programador]").click();
  await page.locator("#whoname", { hasText: "Programador" }).waitFor();

  // Painel de arquivos: lista, abre um arquivo e mostra o diff pendente
  await page.click("#filesbtn");
  await page.locator("#filetree .ftrow", { hasText: "calc.go" }).waitFor();
  await page.locator("#filetree .ftrow", { hasText: "calc.go" }).click();
  await page.locator("#fileviewname", { hasText: "calc.go" }).waitFor();
  await page.locator("#fileviewtext", { hasText: "func Add" }).waitFor();
  await shot("painel-arquivos");
  await page.click("[data-close=filepanel]");
  ok("Painel de arquivos: lista e mostra o conteúdo/diff de um arquivo");

  // Agendamentos: criar com intervalo, listar e remover
  await page.click("#settingsbtn");
  await page.click("[data-tab=agenda]");
  await page.fill("#schedtext", "roda os testes");
  await page.selectOption("#schedkind", "interval");
  await page.fill("#schedminutes", "45");
  await page.click("#schedadd");
  await page.locator("#schedlist .skill", { hasText: "roda os testes" }).waitFor();
  await page.locator("#schedlist .skill", { hasText: "a cada 45 minuto(s)" }).waitFor();
  await page.locator("#schedlist .skill").locator("button").click();
  await page.locator("#schedlist", { hasText: "Nenhum agendamento" }).waitFor();
  await page.click("[data-close=settings]");
  ok("Agendamentos: criar com intervalo, listar e remover");

  await page.fill("#input", "/revis");
  await page.dispatchEvent("#input", "input");
  await page.locator("#slashmenu .menu-item", { hasText: "/revisar-codigo" }).waitFor();
  await page.press("#input", "Tab");
  if ((await page.inputValue("#input")) !== "/revisar-codigo ") throw new Error("Tab não completou o comando");
  await page.fill("#input", "");
  ok("Assistente no botão da caixa de texto e menu de /comandos");

  await send("alguma pergunta de teste simples sem anexo nenhum");
  await page.locator(".msg.ai").last().waitFor();
  ok("pergunta de bisseccao simples");

  // Projeto novo: a IA escreve o AGENTS.md sozinha
  await status("AGENTS.md", "aplicada");
  if (!fs.existsSync(path.join(proj, "AGENTS.md"))) throw new Error("AGENTS.md não foi criado");
  ok("AGENTS.md criado e aplicado sozinho ao abrir");

  // Pedido → tarefa aplicada sozinha, com progresso de tokens
  const goal = "adicione um comentário explicando a função Add";
  // o aviso de progresso some rápido com a IA falsa: registra quando aparece
  await page.evaluate(() => {
    window.__sawTokens = false;
    new MutationObserver(() => {
      const lives = [...document.querySelectorAll(".live")].map((e) => e.textContent);
      if (lives.some((t) => t.includes("tokens"))) window.__sawTokens = true;
      if (lives.some((t) => t.includes("💭"))) window.__sawThought = true;
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await send(goal);
  await status(goal, "aplicada");
  if (!(await page.evaluate(() => window.__sawTokens))) throw new Error("não mostrou o progresso em tokens");
  if (!(await page.evaluate(() => window.__sawThought))) throw new Error("não mostrou o pensamento da IA em tempo real");
  ok("mostra em tempo real o progresso e o que a IA está pensando");
  if (!calc().includes("// Add soma")) throw new Error("comentário não aplicado");
  await shot("aplicada");
  ok("pedido vira tarefa aplicada (arquivo mudou)");


  // Ver arquivo
  await card(goal).locator("button.file", { hasText: "calc.go" }).click();
  await page.locator("#viewertext", { hasText: "// Add soma" }).waitFor();
  await shot("ver-arquivo");
  await page.keyboard.press("Escape");
  await page.locator("#viewer").waitFor({ state: "hidden" });
  ok("clicar no arquivo mostra o conteúdo; Esc fecha");

  // Passos e mudanças
  await card(goal).locator(".steps > summary").click();
  await card(goal).locator(".steps .step", { hasText: "Editou" }).waitFor();
  await card(goal).locator(".diff summary").click();
  await card(goal).locator(".diff .add", { hasText: "// Add soma" }).waitFor();
  ok("'passos' e 'mudanças' abrem");

  // Desfazer
  await card(goal).locator("button", { hasText: "Desfazer" }).click();
  await status(goal, "desfeita");
  if (calc().includes("// Add soma")) throw new Error("desfazer não voltou o arquivo");
  ok("Desfazer volta o arquivo");

  // Chamar uma skill pelo nome
  await send("/minha-skill confira o projeto");
  await status("/minha-skill confira o projeto", "sem mudanças");
  await card("/minha-skill confira o projeto").locator("button.del").click();
  await page.click("#settingsbtn");
  await page.click("[data-tab=skills]");
  await page.locator("#skilllist .skill", { hasText: "/minha-skill" }).locator("button").click();
  await page.locator("#skillres", { hasText: "Removido" }).waitFor();
  await page.click("[data-close=settings]");
  ok("/minha-skill vira tarefa; ✕ remove a skill instalada");

  // Conversas: criar, trocar isola as tarefas (na tela e no servidor), renomear e apagar
  await page.click("#convbtn");
  await page.locator("#convlist .convrow", { hasText: "Conversa 1" }).waitFor();
  await page.click("#newconv");
  await page.locator("#convbtn", { hasText: "Conversa 2" }).waitFor();
  if ((await card(goal).count()) !== 0) throw new Error("a conversa nova não deveria mostrar a tarefa da conversa 1 na tela");
  await page.click("#tasksbtn");
  if ((await page.locator("#tasklist .task", { hasText: goal }).count()) !== 0) throw new Error("a conversa nova viu a tarefa de outra conversa na gaveta");
  await page.click("[data-close=drawer]");
  await send("roda os testes");
  await page.locator(".msg.notice", { hasText: "Testes: ✓" }).waitFor({ timeout: 60000 });
  await page.click("#convbtn");
  await page.locator("#convlist .convrow", { hasText: "Conversa 2" }).locator("button", { hasText: "✎" }).click();
  // o rename fecha e reabre o menu sozinho (para atualizar a lista); espera reabrir
  await page.locator("#convmenu:not([hidden]) .convrow.current button", { hasText: "✕" }).waitFor();
  await page.locator("#convlist .convrow.current button", { hasText: "✕" }).click();
  await page.locator("#convbtn", { hasText: "Conversa 1" }).waitFor();
  await card(goal).waitFor(); // a tarefa reaparece NO FEED, não só na gaveta — "as conversas não podem sumir"
  ok("Conversas: criar, trocar isola as tarefas, renomear e apagar volta para a anterior (e o feed não some)");

  // Comando com aprovação
  const inst = "instale as dependências do projeto";
  await send(inst);
  await status(inst, "sem mudanças");
  if (!dialogs.some((d) => d.includes("echo instalado-ok"))) throw new Error("não pediu aprovação do comando");
  await card(inst).locator(".steps > summary").click();
  await card(inst).locator(".steps .step", { hasText: "Executou comando" }).waitFor();
  await card(inst).locator(".steps .step", { hasText: "Executou comando" }).locator("summary").click();
  await card(inst).locator(".cmdbox", { hasText: "echo instalado-ok" }).waitFor();
  await card(inst).locator(".step pre", { hasText: "instalado-ok" }).waitFor();
  await shot("etapas");
  ok("comando pede aprovação e roda");

  // ✕ apaga a tarefa
  await card(inst).locator("button.del").click();
  await card(inst).waitFor({ state: "detached" });
  ok("✕ apaga a tarefa");

  // Nível Sugerir: Aplicar e Descartar
  await page.click("#settingsbtn");
  await page.click("[data-tab=auto]");
  await page.fill("input[name=max_parallel]", "3");
  await page.check("input[name=level][value=sugerir]");
  await page.click("#settingsform button[type=submit]");
  await page.locator("#settings").waitFor({ state: "hidden" }); // o salvar é assíncrono
  if ((await page.evaluate(() => window.go.main.App.State())).config.max_parallel !== 3) throw new Error("tarefas ao mesmo tempo não salvou");
  const sub = "adicione uma função Sub em calc.go";
  await send(sub);
  await status(sub, "para revisar");
  if (calc().includes("func Sub")) throw new Error("aplicou sem aprovação no nível Sugerir");
  await shot("para-revisar");
  await card(sub).locator("button", { hasText: "Aplicar" }).click();
  await status(sub, "aplicada");
  if (!calc().includes("func Sub")) throw new Error("Aplicar não gravou");
  ok("nível Sugerir: espera e o botão Aplicar grava");

  const sub2 = "adicione uma função Sub outra vez";
  await send(sub2);
  await status(sub2, "para revisar");
  await card(sub2).locator("button", { hasText: "Descartar" }).click();
  await status(sub2, "cancelada");
  ok("Descartar joga a mudança fora");

  // Parar
  const slow = "faça devagar uma revisão do projeto";
  await send(slow);
  await status(slow, "trabalhando");
  await card(slow).locator("button", { hasText: "Parar" }).click();
  await status(slow, "cancelada");
  ok("Parar cancela a tarefa em andamento");

  // Pedidos curtos e conversa
  await send("roda os testes");
  await page.locator(".msg.notice", { hasText: "Testes: ✓" }).waitFor({ timeout: 60000 });
  ok("'roda os testes' roda e mostra o resultado");
  await send("o que este projeto faz?");
  await page.locator(".msg.ai", { hasText: "calculadora" }).waitFor();
  ok("pergunta vira conversa com resposta aos pedaços");

  // Gaveta de tarefas: Limpar encerradas
  await page.click("#tasksbtn");
  await page.locator("#drawer").waitFor();
  await shot("gaveta");
  await page.click("#clearbtn");
  await page.locator("#tasklist .empty").waitFor();
  await page.click("[data-close=drawer]");
  ok("Tarefas → Limpar encerradas esvazia a lista");

  // Projeto: remover da lista (sem apagar arquivos) e não voltar ao recarregar
  await page.click("#project");
  await shot("menu-projetos");
  await page.locator(".recent.current button.ghost").click();
  await page.locator("#projname", { hasText: "Abrir projeto" }).waitFor();
  if (!fs.existsSync(path.join(proj, "calc.go"))) throw new Error("remover apagou arquivos!");
  await page.reload();
  await page.locator("#projname", { hasText: "Abrir projeto" }).waitFor();
  await page.click("#project");
  await page.locator("#recent", { hasText: "Nenhum projeto" }).waitFor();
  ok("✕ no menu tira o projeto da lista, sem apagar arquivos, e ele não volta");

  // Importar projeto .zip (o robô responde ao pedido do caminho)
  zipNext = process.env.E2E_ZIP;
  await page.keyboard.press("Escape");
  await page.click("#project");
  await page.click("#importzip");
  await page.locator("#projname", { hasText: "tatu-zip" }).waitFor();
  await page.locator(".msg.notice", { hasText: "ZIP importado" }).waitFor();
  ok("Importar projeto .zip descompacta e abre o projeto");

  if (errors.length) throw new Error("erros de JavaScript: " + errors.join(" | "));
  ok("nenhum erro de JavaScript na tela");
  await browser.close();
  console.log(`\nTODOS OS ${n} TESTES DE TELA PASSARAM`);
})().catch(async (e) => {
  console.error("✖ FALHOU depois do passo " + n + ": " + e.message);
  process.exit(1);
});
