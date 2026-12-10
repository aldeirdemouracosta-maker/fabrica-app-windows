
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
from app.core.atomic_json import AtomicJSONStore
import uuid

# Modelo "auto": usa o modelo que o servidor informar em /v1/models.
AUTO_MODEL = "auto"
AUTO_MODELS = {"", "auto", "local-model"}


def is_auto_model(model: str | None) -> bool:
    return (model or "").strip().lower() in {"", "auto", "local-model"}

@dataclass
class AIProfile:
    id: str
    name: str
    provider: str
    base_url: str
    model: str
    requires_key: bool = False
    timeout_s: int = 600   # modelo local a ~10-20 tokens/s leva minutos numa resposta longa
    temperature: float = 0.2
    input_cost_per_million: float = 0.0
    output_cost_per_million: float = 0.0

    @classmethod
    def create(cls, name, provider, base_url, model, requires_key=False):
        return cls(
            id=str(uuid.uuid4()),
            name=name,
            provider=provider,
            base_url=base_url.rstrip("/"),
            model=model,
            requires_key=requires_key,
        )

class ProfileManager:
    def __init__(self, config_path: Path):
        self.config_path = Path(config_path)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.store = AtomicJSONStore(self.config_path)
        if not self.config_path.exists():
            self._save({
                "active_profile_id": None,
                "profiles": []
            })

    def _load(self):
        return self.store.load({"active_profile_id": None, "profiles": []})

    def _save(self, data):
        self.store.save(data)

    def ensure_defaults(self):
        data = self._load()
        if data.get("profiles"):
            return

        # Servidores locais compatíveis com a API OpenAI (portas padrão de cada projeto).
        # O primeiro (llama.cpp) é o perfil ativo inicial.
        local = [
            ("llama.cpp (llama-server)", "http://127.0.0.1:8080/v1"),
            ("KoboldCpp", "http://127.0.0.1:5001/v1"),
            ("Jan", "http://127.0.0.1:1337/v1"),
            ("llamafile", "http://127.0.0.1:8080/v1"),
            ("LocalAI", "http://127.0.0.1:8080/v1"),
            ("MLC LLM", "http://127.0.0.1:8000/v1"),
            ("mistral.rs", "http://127.0.0.1:1234/v1"),
            ("LM Studio", "http://127.0.0.1:1234/v1"),
        ]
        defaults = [
            AIProfile.create(name, "openai_compatible", url, AUTO_MODEL, False)
            for name, url in local
        ]
        defaults += [
            AIProfile.create(
                "Ollama",
                "ollama",
                "http://127.0.0.1:11434",
                "qwen2.5-coder:7b",
                False
            ),
            AIProfile.create(
                "API com chave",
                "openai_compatible",
                "https://api.openai.com/v1",
                "gpt-5.6",
                True
            ),
        ]
        data["profiles"] = [asdict(p) for p in defaults]
        data["active_profile_id"] = defaults[0].id
        self._save(data)

    def list_profiles(self):
        self.ensure_defaults()
        data = self._load()
        return [AIProfile(**p) for p in data.get("profiles", [])]

    def get_active(self) -> AIProfile:
        profiles = self.list_profiles()
        data = self._load()
        active_id = data.get("active_profile_id")
        for p in profiles:
            if p.id == active_id:
                return p
        if not profiles:
            raise RuntimeError("Nenhum perfil de IA configurado.")
        self.set_active(profiles[0].id)
        return profiles[0]

    def set_active(self, profile_id: str):
        data = self._load()
        data["active_profile_id"] = profile_id
        self._save(data)

    def upsert(self, profile: AIProfile):
        data = self._load()
        items = data.get("profiles", [])
        replaced = False
        for i, item in enumerate(items):
            if item.get("id") == profile.id:
                items[i] = asdict(profile)
                replaced = True
                break
        if not replaced:
            items.append(asdict(profile))
        data["profiles"] = items
        if not data.get("active_profile_id"):
            data["active_profile_id"] = profile.id
        self._save(data)

    def delete(self, profile_id: str):
        data = self._load()
        data["profiles"] = [p for p in data.get("profiles", []) if p.get("id") != profile_id]
        if data.get("active_profile_id") == profile_id:
            data["active_profile_id"] = data["profiles"][0]["id"] if data["profiles"] else None
        self._save(data)
