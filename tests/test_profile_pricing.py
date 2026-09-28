
from app.ai.profiles import AIProfile

def test_profile_pricing_defaults_zero():
    p = AIProfile.create("x","ollama","http://x","m",False)
    assert p.input_cost_per_million == 0.0
    assert p.output_cost_per_million == 0.0
