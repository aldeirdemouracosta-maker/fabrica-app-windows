use eframe::egui;
use std::{
    io::{Read, Seek},
    path::PathBuf,
    process::{Command, Stdio},
    sync::mpsc::{self, Receiver, TryRecvError},
    thread,
    time::{Duration, Instant},
};

const REPO: &str = "aldeirdemouracosta-maker/fabrica-app-windows";
const FLOW: &str = "ada-windows.yml";
type Report = Result<String,String>;

#[derive(Debug)]
enum Action {
    History, Dispatch(bool), Machines,
    Inspect(String), Start(String), Save(String), Restore(String,String),
}

fn uuid(s: &str) -> bool {
    s.len() == 36 && s.bytes().enumerate().all(|(i,b)| {
        if matches!(i,8|13|18|23) { b == b'-' } else { b.is_ascii_hexdigit() }
    })
}

impl Action {
    fn args(&self) -> Result<Vec<&str>,String> {
        let id = match self {
            Self::History => return Ok(vec!["run","list","--repo",REPO,"--workflow",FLOW,
                "--branch","main","--limit","8","--json","databaseId,displayTitle,status,conclusion,createdAt"]),
            Self::Dispatch(visual) => return Ok(vec!["workflow","run",FLOW,"--repo",REPO,
                "--ref","main","-f",if *visual {"suite=visual"} else {"suite=native"}]),
            Self::Machines => return Ok(vec!["list","vms"]),
            Self::Inspect(v)|Self::Start(v)|Self::Save(v)|Self::Restore(v,_) => v,
        };
        if !uuid(id) {return Err("Use o UUID da máquina sem chaves.".into());}
        match self {
            Self::Inspect(_) => Ok(vec!["snapshot",id,"list","--machinereadable"]),
            Self::Start(_) => Ok(vec!["startvm",id,"--type","gui"]),
            Self::Save(_) => Ok(vec!["snapshot",id,"take"]),
            Self::Restore(_,snapshot) if uuid(snapshot) => Ok(vec!["snapshot",id,"restore",snapshot]),
            _ => Err("Confira o UUID do snapshot.".into()),
        }
    }

    fn question(&self) -> Option<String> {
        match self {
            Self::Dispatch(v) => Some(format!("Executar {} na main de {}? Pode consumir minutos do GitHub Actions.",
                if *v {"Midscene"} else {"Windows e Ubuntu"}, REPO)),
            Self::Start(id) => Some(format!("Iniciar a máquina {id} neste computador?")),
            Self::Save(id) => Some(format!("Criar um snapshot local de {id}? Isso consome espaço em disco.")),
            Self::Restore(id,s) => Some(format!("Restaurar {s} em {id}? Alterações posteriores serão perdidas. Desligue a VM e salve um snapshot antes de continuar.")),
            _ => None,
        }
    }
}

fn program(cloud: bool) -> Result<PathBuf,String> {
    #[cfg(windows)]
    let paths = {
        let base = std::env::var_os("ProgramFiles").ok_or("ProgramFiles indisponível")?;
        vec![PathBuf::from(base).join(if cloud {"GitHub CLI/gh.exe"} else {"Oracle/VirtualBox/VBoxManage.exe"})]
    };
    #[cfg(not(windows))]
    let paths = ["/usr/bin","/usr/local/bin","/snap/bin"].map(|p| {
        PathBuf::from(p).join(if cloud {"gh"} else {"VBoxManage"})
    });
    paths.into_iter().find(|p| p.is_file()).ok_or_else(|| {
        (if cloud {"Instale GitHub CLI no diretório padrão e execute gh auth login."}
        else {"Instale o VirtualBox no diretório padrão."}).to_string()
    })
}

fn execute(action: Action) -> Report {
    let mut args = action.args()?.into_iter().map(str::to_owned).collect::<Vec<_>>();
    let cloud = matches!(action, Action::History | Action::Dispatch(_));
    let name = format!("Ada-{}", std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_secs());
    if matches!(action, Action::Save(_)) {args.push(name.clone());}
    let mut output = tempfile::tempfile().map_err(|e|e.to_string())?;
    let mut command = Command::new(program(cloud)?);
    command.args(args).stdin(Stdio::null())
        .stdout(output.try_clone().map_err(|e|e.to_string())?)
        .stderr(output.try_clone().map_err(|e|e.to_string())?);
    if cloud {
        command.env("GH_PROMPT_DISABLED","1").env("GH_HOST","github.com")
            .env("GH_NO_UPDATE_NOTIFIER","1").env("NO_COLOR","1");
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command.spawn().map_err(|e|e.to_string())?;
    let start = Instant::now();
    let status = loop {
        if let Some(s) = child.try_wait().map_err(|e|e.to_string())? {break s;}
        if start.elapsed() > Duration::from_secs(if cloud {60} else {600}) {
            let _ = child.kill();
            let _ = child.wait();
            return Err("Tempo esgotado. Verifique o estado antes de repetir.".into());
        }
        thread::sleep(Duration::from_millis(120));
    };
    output.rewind().map_err(|e|e.to_string())?;
    let mut bytes = Vec::new();
    output.take(128*1024).read_to_end(&mut bytes).map_err(|e|e.to_string())?;
    let text = String::from_utf8_lossy(&bytes).trim().to_string();
    if !status.success() {return Err(format!("Falha ({status})\n{text}"));}
    match action {
        Action::Dispatch(_) => Ok(format!("Solicitação enviada. Atualize o histórico para consultar o resultado.\n{text}")),
        Action::History => history(&text),
        Action::Machines if text.is_empty() => Ok("Nenhuma máquina registrada.".into()),
        Action::Save(_) => Ok(format!("Snapshot {name} criado.\n{text}")),
        _ => Ok(text),
    }
}

fn history(text: &str) -> Report {
    let runs: Vec<serde_json::Value> = serde_json::from_str(text)
        .map_err(|_|"Histórico inválido. Confira a autenticação do GitHub CLI.")?;
    if runs.is_empty() {return Ok("Nenhuma execução encontrada.".into());}
    let mut lines = Vec::new();
    for run in runs {
        let id = run["databaseId"].as_u64().ok_or("Execução sem ID")?;
        let status = run["conclusion"].as_str().filter(|v|!v.is_empty())
            .or_else(||run["status"].as_str()).unwrap_or("desconhecido");
        lines.push(format!("{}   #{id}   {status}\n{}",
            run["createdAt"].as_str().unwrap_or(""),run["displayTitle"].as_str().unwrap_or("")));
    }
    Ok(lines.join("\n\n"))
}

#[derive(Default)]
pub(crate) struct Lab {
    pub open: bool,
    tab: usize,
    vm: String,
    snap: String,
    pending: Option<Action>,
    job: Option<Receiver<Report>>,
    logs: [String; 3],
}

impl Lab {
    fn launch(&mut self, action: Action, ctx: &egui::Context) {
        let (tx,rx) = mpsc::channel();
        self.job = Some(rx);
        self.logs[self.tab] = "Aguardando resposta…".into();
        let repaint = ctx.clone();
        thread::spawn(move || {
            let _ = tx.send(execute(action));
            repaint.request_repaint();
        });
    }

    pub fn show(&mut self, ctx: &egui::Context) {
        if let Some(rx) = &self.job {
            let value = match rx.try_recv() {
                Ok(r) => Some(r.unwrap_or_else(|s|s)),
                Err(TryRecvError::Disconnected) => Some("Processo interrompido.".into()),
                Err(TryRecvError::Empty) => None,
            };
            if let Some(text) = value { self.logs[self.tab] = text; self.job = None; }
        }
        if !self.open {return;}
        let mut visible = true;
        let mut next = None;
        egui::Window::new("Laboratório de testes").open(&mut visible)
            .default_width(540.0_f32).collapsible(false).show(ctx,|ui|{
            ui.add_enabled_ui(self.job.is_none() && self.pending.is_none(),|ui|{
                ui.horizontal(|ui|{
                    for (i,label) in ["GitHub Actions","Midscene","VirtualBox"].iter().enumerate() {
                        ui.selectable_value(&mut self.tab,i,*label);
                    }
                });
                ui.separator();
                if self.tab < 2 {
                    ui.label(if self.tab == 0 {
                        "Testa a Ada no Ubuntu e no Windows x64. O pacote fica nos artefatos do GitHub."
                    } else {
                        "O Midscene clica em um botão no Chrome e confere o efeito. Usa uma página de teste e um modelo de visão simulado."
                    });
                    ui.small("Usa a main do Fábrica. Nenhum arquivo do projeto aberto é enviado. Requer gh auth login.");
                    ui.horizontal_wrapped(|ui|{
                        if ui.button("Solicitar execução").clicked(){next=Some(Action::Dispatch(self.tab==1));}
                        if ui.button("Atualizar histórico").clicked(){next=Some(Action::History);}
                        ui.hyperlink_to("Ver resultados",format!("https://github.com/{REPO}/actions/workflows/{FLOW}"));
                    });
                    ui.small("Histórico compartilhado das duas suítes na main.");
                } else {
                    ui.label("Máquinas registradas no VirtualBox local. Use os UUIDs sem chaves.");
                    if ui.button("Listar máquinas").clicked(){next=Some(Action::Machines);}
                    ui.label("UUID da máquina");
                    ui.text_edit_singleline(&mut self.vm);
                    ui.horizontal_wrapped(|ui|{
                        if ui.button("Iniciar VM").clicked(){next=Some(Action::Start(self.vm.clone()));}
                        if ui.button("Listar snapshots").clicked(){next=Some(Action::Inspect(self.vm.clone()));}
                        if ui.button("Criar snapshot").clicked(){next=Some(Action::Save(self.vm.clone()));}
                    });
                    ui.label("UUID do snapshot para restauração");
                    ui.text_edit_singleline(&mut self.snap);
                    if ui.button("Restaurar snapshot…").clicked(){next=Some(Action::Restore(self.vm.clone(),self.snap.clone()));}
                }
            });
            if let Some(a)=next {
                if let Err(e)=a.args(){self.logs[self.tab]=e;}
                else if a.question().is_some(){self.pending=Some(a);}
                else {self.launch(a,ctx);}
            }
            if let Some(question)=self.pending.as_ref().and_then(Action::question) {
                ui.separator();
                ui.label(question);
                ui.horizontal(|ui|{
                    if ui.button("Cancelar").clicked(){self.pending=None;}
                    if ui.button("Confirmar operação").clicked(){
                        if let Some(a)=self.pending.take(){self.launch(a,ctx);}
                    }
                });
            }
            if self.job.is_some(){ui.spinner();}
            ui.separator();
            egui::ScrollArea::vertical().max_height(210.0_f32).show(ui,|ui|{
                ui.add(egui::Label::new(self.logs[self.tab].as_str()).selectable(true).wrap());
            });
        });
        self.open=visible;
        if !visible {self.pending=None;}
    }
}

#[cfg(test)]
#[path="../tests/ui/lab.rs"]
mod tests;
