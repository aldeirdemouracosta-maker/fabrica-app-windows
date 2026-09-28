from fabrica.agent.agent import Agent, Callbacks, system_prompt
from fabrica.core.usage import UsageLedger
from fabrica.providers.base import Provider, ProviderError, ToolCall, Turn


class ScriptedProvider(Provider):
    """Provedor falso que devolve voltas pré-definidas e guarda o que recebeu."""

    def __init__(self, turns, is_cloud=True):
        self.turns = list(turns)
        self.is_cloud = is_cloud
        self.model = "claude-opus-5"
        self.history = []

    def add_user(self, text):
        self.history.append(("user", text))

    def run_turn(self, on_text, should_stop):
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        on_text(turn.text)
        self.history.append(("assistant", turn))
        return turn

    def add_tool_results(self, results):
        self.history.append(("tools", results))

    def history_len(self):
        return len(self.history)

    def truncate_history(self, length):
        del self.history[length:]


def call(name, **args):
    return ToolCall(id=f"id-{name}", name=name, args=args)


def test_agent_edits_runs_and_finishes(tmp_path):
    (tmp_path / "app.py").write_text("print('ola')\n", encoding="utf-8")
    provider = ScriptedProvider([
        Turn(tool_calls=[call("read_file", path="app.py")], stop="tool_use", cost_usd=0.01),
        Turn(tool_calls=[call("edit_file", path="app.py", old_text="ola", new_text="olá")],
             stop="tool_use", cost_usd=0.01),
        Turn(text="Pronto: corrigi o acento.", stop="end", cost_usd=0.01),
    ])
    texts = []
    agent = Agent(provider, tmp_path, Callbacks(on_text=texts.append), ledger=UsageLedger(tmp_path / "l.json"))
    result = agent.run("corrija o acento")

    assert result.error is None and not result.stopped
    assert result.final_text == "Pronto: corrigi o acento."
    assert result.changed_files == ["app.py"]
    assert result.change_id is not None
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "print('olá')\n"
    assert round(result.cost_usd, 2) == 0.03
    tool_results = [h[1] for h in provider.history if h[0] == "tools"]
    assert "print('ola')" in tool_results[0][0][1]


def test_denied_action_is_reported_to_model(tmp_path):
    provider = ScriptedProvider([
        Turn(tool_calls=[call("run_command", command="del *")], stop="tool_use"),
        Turn(text="Ok, não vou rodar.", stop="end"),
    ])
    agent = Agent(provider, tmp_path, Callbacks(approve=lambda name, args: False))
    result = agent.run("apague tudo")
    tools = [h[1] for h in provider.history if h[0] == "tools"][0]
    assert tools[0][2] is True and "recusou" in tools[0][1]
    assert result.change_id is None


def test_secrets_are_masked_for_cloud(tmp_path):
    (tmp_path / ".env").write_text("API_KEY=abcdef1234567890\n", encoding="utf-8")
    provider = ScriptedProvider([
        Turn(tool_calls=[call("read_file", path=".env")], stop="tool_use"),
        Turn(text="ok", stop="end"),
    ])
    Agent(provider, tmp_path).run("leia o .env")
    sent = [h[1] for h in provider.history if h[0] == "tools"][0][0][1]
    assert "abcdef1234567890" not in sent


def test_invalid_tool_input_returns_error(tmp_path):
    provider = ScriptedProvider([
        Turn(tool_calls=[ToolCall("x", "write_file", {"path": "a.txt"})], stop="tool_use"),
        Turn(text="ok", stop="end"),
    ])
    Agent(provider, tmp_path).run("crie")
    tools = [h[1] for h in provider.history if h[0] == "tools"][0]
    assert tools[0][2] is True and "content" in tools[0][1]
    assert not (tmp_path / "a.txt").exists()


def test_api_error_keeps_change_id_for_rollback(tmp_path):
    provider = ScriptedProvider([
        Turn(tool_calls=[call("write_file", path="n.txt", content="x")], stop="tool_use"),
        ProviderError("Sem conexão"),
    ])
    result = Agent(provider, tmp_path).run("crie")
    assert result.error == "Sem conexão"
    assert result.changed_files == ["n.txt"] and result.change_id
    assert provider.history == []  # histórico volta ao ponto anterior


def test_budget_blocks_cloud_calls(tmp_path):
    ledger = UsageLedger(tmp_path / "l.json")
    ledger.record("claude-opus-5", 10, 10, 5.0)
    provider = ScriptedProvider([Turn(text="nunca", stop="end")])
    result = Agent(provider, tmp_path, ledger=ledger, daily_budget_usd=1.0).run("oi")
    assert "Limite diário" in result.error


def test_stop_from_callback(tmp_path):
    provider = ScriptedProvider([
        Turn(tool_calls=[call("run_command", command="echo 1")], stop="tool_use"),
    ])
    holder = {}

    def approve(name, args):
        holder["agent"].stop()
        return True

    agent = Agent(provider, tmp_path, Callbacks(approve=approve))
    holder["agent"] = agent
    result = agent.run("rode")
    assert result.stopped


def test_system_prompt_includes_project_instructions(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Use tabs.", encoding="utf-8")
    assert "Use tabs." in system_prompt(tmp_path)


def test_plan_and_read_only_mode(tmp_path):
    steps = [{"text": "Ler código", "status": "concluido"}, {"text": "Corrigir", "status": "pendente"}]
    provider = ScriptedProvider([
        Turn(tool_calls=[call("update_plan", steps=steps),
                         call("write_file", path="x.txt", content="x")], stop="tool_use"),
        Turn(text="Só analisei.", stop="end"),
    ])
    plans = []
    agent = Agent(provider, tmp_path, Callbacks(on_plan=plans.append))
    agent.read_only = True
    result = agent.run("analise")
    assert plans == [steps]
    assert not (tmp_path / "x.txt").exists() and result.change_id is None
    tools = [h[1] for h in provider.history if h[0] == "tools"][0]
    assert tools[0][2] is False and tools[1][2] is True and "Somente leitura" in tools[1][1]
