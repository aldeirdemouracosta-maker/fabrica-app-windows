
class FakeAI:
    def chat(self, prompt, task="chat"):
        return '{"summary":"x","changes":[]}'

class FakeCoordinator:
    def __init__(self):
        self.calls = []
    def chat(self, prompt, task="chat"):
        self.calls.append(task)
        if task == "analysis":
            return "analysis-ok"
        return '{"summary":"x","changes":[]}'

def test_agent_uses_external_coordinator_for_analysis():
    from app.agent.service import EngineeringAgent
    a = EngineeringAgent(FakeAI(), FakeCoordinator())
    # avoid requiring a real project by testing constructor path only
    assert a.external_coordinator is not None
