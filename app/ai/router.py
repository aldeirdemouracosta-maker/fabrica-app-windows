
from __future__ import annotations

import time
import requests
from urllib.parse import urlsplit

from app.ai.secrets import SecretStore, SecretStoreError
from app.ai.model_discovery import ModelDiscovery
from app.ai.budget import SpendRecord
from app.audit.ai_audit import AIAuditRecord
from app.privacy.redaction import redact_secrets
from app.privacy.external_guard import decide_external_call
from app.privacy.confirmation import ExternalConfirmationRequired
from app.ai.profiles import AUTO_MODELS
from app.ai.endpoints import is_external


class AIRouter:
    def __init__(
        self,
        profile_manager,
        task_routing_manager=None,
        task_policy_manager=None,
        budget_manager=None,
        audit_logger=None,
        global_mode_manager=None,
        project_privacy_store=None,
        project_root_getter=None,
    ):
        self.profile_manager = profile_manager
        self.task_routing_manager = task_routing_manager
        self.task_policy_manager = task_policy_manager
        self.budget_manager = budget_manager
        self.audit_logger = audit_logger
        self.global_mode_manager = global_mode_manager
        self.project_privacy_store = project_privacy_store
        self.project_root_getter = project_root_getter
        self.discovery = ModelDiscovery()

    def active_profile(self):
        return self.profile_manager.get_active()

    def profile_by_id(self, profile_id: str | None):
        if not profile_id:
            return self.active_profile()
        for p in self.profile_manager.list_profiles():
            if p.id == profile_id:
                return p
        return self.active_profile()

    def resolved_target(self, task: str = "chat"):
        profile = self.active_profile()
        model = profile.model
        if self.task_routing_manager is not None:
            route = self.task_routing_manager.get(task)
            if route.profile_id:
                profile = self.profile_by_id(route.profile_id)
            model = route.model or profile.model
        return profile, model

    def health(self, task: str = "chat") -> bool:
        p, _ = self.resolved_target(task)
        return self._health_profile(p)

    def _health_profile(self, p) -> bool:
        if self.global_mode_manager and self.global_mode_manager.load().mode == "offline" and is_external(p):
            return False
        try:
            if p.provider == "ollama":
                return requests.get(f"{p.base_url}/api/tags", timeout=2, allow_redirects=False).ok
            return requests.get(
                f"{p.base_url}/models",
                headers=self._headers_for(p),
                timeout=4,
                allow_redirects=False,
            ).ok
        except Exception:
            return False

    def _post_with_schema_fallback(self, url, payload, headers, timeout_s, schema_keys):
        """Servidores antigos recusam response_format/format: tenta de novo sem o schema
        (o agente ainda entende JSON com texto em volta)."""
        r = requests.post(url, json=payload, headers=headers, timeout=timeout_s, allow_redirects=False)
        if (any(k in payload for k in schema_keys)
                and getattr(r, "status_code", 200) in (400, 422, 500, 501)):
            plain = {k: v for k, v in payload.items() if k not in schema_keys}
            r = requests.post(url, json=plain, headers=headers, timeout=timeout_s, allow_redirects=False)
        r.raise_for_status()
        return r

    def _resolve_model(self, p, model, headers=None):
        """Modelo "auto" (ou o antigo "local-model"): usa o modelo carregado no servidor
        (llama-server, LM Studio). Se o servidor não listar, manda como está."""
        if model not in AUTO_MODELS:
            return model
        cache = self.__dict__.setdefault("_model_cache", {})
        if p.base_url in cache:
            return cache[p.base_url]
        try:
            r = requests.get(f"{p.base_url}/models", headers=headers or {}, timeout=4,
                             allow_redirects=False)
            r.raise_for_status()
            ids = [m.get("id") for m in r.json().get("data", []) if m.get("id")]
        except Exception:
            return model or "local-model"
        if not ids:
            return model or "local-model"
        cache[p.base_url] = ids[0]
        return ids[0]

    def discover_models(self, profile=None):
        p = profile or self.active_profile()
        if self.global_mode_manager and self.global_mode_manager.load().mode == "offline" and is_external(p):
            raise RuntimeError("Modo offline: descoberta remota bloqueada.")
        headers = self._headers_for(p) if p.provider != "ollama" else {}
        return self.discovery.discover(p, headers=headers)

    def chat(self, prompt: str, task: str = "chat", schema: dict | None = None) -> str:
        primary_profile, primary_model = self.resolved_target(task)
        policy = self.task_policy_manager.get(task) if self.task_policy_manager else None

        try:
            return self._chat_target(
                primary_profile, primary_model, prompt, task, policy, used_fallback=False,
                schema=schema,
            )
        except Exception as primary_error:
            if not policy or not policy.fallback_enabled or not policy.fallback_profile_id:
                raise

            fallback_profile = self.profile_by_id(policy.fallback_profile_id)
            fallback_model = policy.fallback_model or fallback_profile.model

            try:
                return self._chat_target(
                    fallback_profile, fallback_model, prompt, task, policy, used_fallback=True,
                    schema=schema,
                )
            except Exception as fallback_error:
                raise RuntimeError(
                    f"Falha no modelo principal: {primary_error}; "
                    f"falha também no fallback: {fallback_error}"
                ) from fallback_error

    def chat_confirmed_external(self, prompt: str, task: str = "chat", schema: dict | None = None) -> str:
        """
        Executa uma chamada já confirmada pela UI.
        Respeita bloqueios offline/projeto/tarefa e redaction,
        mas pula apenas a etapa interativa de confirmação.
        """
        p, model = self.resolved_target(task)
        policy = self.task_policy_manager.get(task) if self.task_policy_manager else None

        global_mode = self.global_mode_manager.load() if self.global_mode_manager else None
        project_policy = None
        if self.project_privacy_store and self.project_root_getter:
            root = self.project_root_getter()
            if root:
                project_policy = self.project_privacy_store.load(root)

        if is_external(p) and global_mode is not None:
            decision = decide_external_call(global_mode, policy, project_policy)
            if not decision.allowed:
                raise RuntimeError(decision.reason)

        return self._chat_target(
            p, model, prompt, task, policy, used_fallback=False, confirmed_external=True,
            schema=schema,
        )

    def _chat_target(self, p, model, prompt, task, policy, used_fallback, confirmed_external=False,
                     schema=None):
        external = is_external(p)

        global_mode = self.global_mode_manager.load() if self.global_mode_manager else None
        project_policy = None
        if self.project_privacy_store and self.project_root_getter:
            try:
                root = self.project_root_getter()
                if root:
                    project_policy = self.project_privacy_store.load(root)
            except Exception:
                project_policy = None

        if external and global_mode is not None:
            decision = decide_external_call(global_mode, policy, project_policy)
            if not decision.allowed:
                raise RuntimeError(decision.reason)

            if decision.requires_confirmation and not confirmed_external:
                raise ExternalConfirmationRequired(p.name, model, task)

        should_redact = False
        if global_mode is not None and global_mode.redact_secrets:
            should_redact = True
        if project_policy is not None and project_policy.redact_secrets:
            should_redact = True

        if external and should_redact:
            prompt, _redacted_types = redact_secrets(prompt)
        if external and policy is not None and not policy.external_allowed:
            raise RuntimeError(
                f"A política da tarefa '{task}' não permite envio para API externa."
            )

        if external and self.budget_manager is not None:
            self.budget_manager.ensure_allowed()

        temperature = policy.temperature if policy else p.temperature
        max_tokens = policy.max_tokens if policy else 1024
        started = time.perf_counter()
        response_text = ""
        estimated_cost = 0.0

        try:
            if p.provider == "ollama":
                payload = {
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": temperature,
                        "num_predict": max_tokens,
                        # Sem num_ctx o Ollama usa 2-4k tokens e corta o contexto do projeto
                        # sem avisar.
                        "num_ctx": policy.context_window if policy else 8192,
                    }
                }
                if schema:
                    payload["format"] = schema   # saída garantida no formato do agente
                r = self._post_with_schema_fallback(
                    f"{p.base_url}/api/generate", payload, None, p.timeout_s,
                    schema_keys=("format",))
                response_text = r.json().get("response", "")

            elif p.provider == "anthropic":
                r = requests.post(
                    f"{p.base_url}/messages",
                    headers=self._headers_for(p),
                    json={"model": model, "max_tokens": max_tokens,
                          "messages": [{"role": "user", "content": prompt}]},
                    timeout=p.timeout_s,
                    allow_redirects=False,
                )
                r.raise_for_status()
                response_text = "\n".join(
                    block.get("text", "") for block in r.json().get("content", [])
                    if block.get("type") == "text"
                )

            elif p.provider == "openai_compatible":
                headers = self._headers_for(p)
                model = self._resolve_model(p, model, headers)
                payload = {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "stream": False,
                }
                if urlsplit(p.base_url).hostname == "api.openai.com" and model.startswith(("gpt-5", "o1", "o3", "o4")):
                    payload["max_completion_tokens"] = payload.pop("max_tokens")
                    payload.pop("temperature", None)
                if schema:
                    # llama-server/LM Studio transformam o schema em gramática: o modelo
                    # só consegue responder JSON válido para o agente.
                    payload["response_format"] = {
                        "type": "json_schema",
                        "json_schema": {"name": "resposta", "strict": True, "schema": schema},
                    }
                r = self._post_with_schema_fallback(
                    f"{p.base_url}/chat/completions", payload, headers, p.timeout_s,
                    schema_keys=("response_format",))
                data = r.json()
                response_text = data["choices"][0]["message"]["content"]

            else:
                raise RuntimeError(f"Provider não suportado: {p.provider}")

            if external and self.budget_manager is not None:
                in_tok = self.budget_manager.estimate_tokens(prompt)
                out_tok = self.budget_manager.estimate_tokens(response_text)
                estimated_cost = self.budget_manager.estimate_cost(
                    in_tok,
                    out_tok,
                    getattr(p, "input_cost_per_million", 0.0),
                    getattr(p, "output_cost_per_million", 0.0),
                )
                self.budget_manager.record(SpendRecord(
                    timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                    profile_id=p.id,
                    model=model,
                    task=task,
                    estimated_cost_usd=round(estimated_cost, 8),
                    input_tokens_est=in_tok,
                    output_tokens_est=out_tok,
                ))

            self._audit(
                task, p, model, external, True,
                time.perf_counter() - started,
                len(prompt), len(response_text),
                used_fallback, estimated_cost, None
            )
            return response_text

        except Exception as e:
            self._audit(
                task, p, model, external, False,
                time.perf_counter() - started,
                len(prompt), len(response_text),
                used_fallback, estimated_cost, str(e)
            )
            raise

    def _audit(self, task, p, model, external, success, latency,
               prompt_chars, response_chars, used_fallback, cost, error):
        if self.audit_logger is None:
            return
        try:
            self.audit_logger.append(AIAuditRecord(
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                task=task,
                provider=p.provider,
                profile_name=p.name,
                model=model,
                external=external,
                success=success,
                latency_s=round(latency, 3),
                prompt_chars=prompt_chars,
                response_chars=response_chars,
                used_fallback=used_fallback,
                estimated_cost_usd=round(cost, 8),
                error=error,
            ))
        except Exception:
            pass

    def _headers_for(self, profile):
        headers = {"Content-Type": "application/json"}
        if profile.requires_key:
            try:
                secret = SecretStore().get(profile.id)
            except SecretStoreError as e:
                raise RuntimeError(str(e)) from e
            if not secret:
                raise RuntimeError("Este perfil exige uma chave de API.")
            if profile.provider == "anthropic":
                headers["x-api-key"] = secret
            else:
                headers["Authorization"] = f"Bearer {secret}"
        if profile.provider == "anthropic":
            headers["anthropic-version"] = "2023-06-01"
        return headers
