
from __future__ import annotations

import json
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
from app.ai.profiles import is_auto_model
from app.ai.endpoints import is_external


class GenerationCancelled(RuntimeError):
    """A geração em streaming foi interrompida (on_token devolveu False)."""


MAX_RATE_RETRIES = 2
MAX_RATE_WAIT_S = 30


def _retry_after(r) -> float | None:
    """Segundos pedidos pelo provedor; sem o cabeçalho, uma espera curta padrão."""
    value = (getattr(r, "headers", None) or {}).get("Retry-After")
    if value is None:
        return 5.0
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _take_usage(data, usage: dict) -> None:
    """Lê os tokens reais de respostas OpenAI, Anthropic ou Ollama, se presentes."""
    if not isinstance(data, dict):
        return
    u = data.get("usage") or (data.get("x_groq") or {}).get("usage") or data
    for key, names in (("in", ("prompt_tokens", "input_tokens", "prompt_eval_count")),
                       ("out", ("completion_tokens", "output_tokens", "eval_count"))):
        for name in names:
            if isinstance(u.get(name), int):
                usage[key] = u[name]
                break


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
        self._auto_models: dict[str, str] = {}
        self._server_ctx: dict[str, int | None] = {}
        self._no_schema: set[str] = set()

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

    def discover_models(self, profile=None):
        p = profile or self.active_profile()
        if self.global_mode_manager and self.global_mode_manager.load().mode == "offline" and is_external(p):
            raise RuntimeError("Modo offline: descoberta remota bloqueada.")
        headers = self._headers_for(p) if p.provider != "ollama" else {}
        return self.discovery.discover(p, headers=headers)

    def chat(self, prompt: str, task: str = "chat", schema: dict | None = None, on_token=None) -> str:
        """``on_token(texto)``: recebe a resposta aos pedaços (streaming); se devolver
        False a geração é interrompida e ``GenerationCancelled`` é lançada."""
        primary_profile, primary_model = self.resolved_target(task)
        policy = self.task_policy_manager.get(task) if self.task_policy_manager else None

        try:
            return self._chat_target(
                primary_profile, primary_model, prompt, task, policy, used_fallback=False,
                schema=schema, on_token=on_token,
            )
        except GenerationCancelled:
            raise
        except Exception as primary_error:
            if not policy or not policy.fallback_enabled or not policy.fallback_profile_id:
                raise

            fallback_profile = self.profile_by_id(policy.fallback_profile_id)
            fallback_model = policy.fallback_model or fallback_profile.model

            try:
                return self._chat_target(
                    fallback_profile, fallback_model, prompt, task, policy, used_fallback=True,
                    schema=schema, on_token=on_token,
                )
            except Exception as fallback_error:
                raise RuntimeError(
                    f"Falha no modelo principal: {primary_error}; "
                    f"falha também no fallback: {fallback_error}"
                ) from fallback_error

    def chat_confirmed_external(self, prompt: str, task: str = "chat", schema: dict | None = None,
                                on_token=None) -> str:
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
            schema=schema, on_token=on_token,
        )

    def _chat_target(self, p, model, prompt, task, policy, used_fallback, confirmed_external=False,
                     schema=None, on_token=None):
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
        ctx_tokens, max_tokens = self._budget(p, policy)
        model = self._resolve_model(p, model)
        started = time.perf_counter()
        response_text = ""
        estimated_cost = 0.0
        usage: dict = {}   # contagem real informada pelo provedor, quando vier

        try:
            if p.provider == "ollama":
                payload = {
                    "model": model,
                    "prompt": prompt,
                    "stream": on_token is not None,
                    "options": {
                        "temperature": temperature,
                        "num_predict": max_tokens,
                        "num_ctx": ctx_tokens,
                    }
                }
                use_schema = bool(schema) and p.base_url not in self._no_schema
                if use_schema:
                    payload["format"] = schema
                r = self._post(f"{p.base_url}/api/generate", payload, None, p.timeout_s, on_token)
                if use_schema and r.status_code in (400, 422, 500, 501):
                    # Ollama < 0.5 não aceita JSON schema em "format": repete sem ele.
                    r.close()
                    self._no_schema.add(p.base_url)
                    payload.pop("format", None)
                    r = self._post(f"{p.base_url}/api/generate", payload, None, p.timeout_s, on_token)
                r.raise_for_status()
                response_text = self._read(r, "ollama", on_token, usage)

            elif p.provider == "anthropic":
                r = self._post(
                    f"{p.base_url}/messages",
                    {"model": model, "max_tokens": max_tokens,
                     "messages": [{"role": "user", "content": prompt}]},
                    self._headers_for(p), p.timeout_s, None,
                )
                r.raise_for_status()
                data = r.json()
                _take_usage(data, usage)
                response_text = "\n".join(
                    block.get("text", "") for block in data.get("content", [])
                    if block.get("type") == "text"
                )

            elif p.provider == "openai_compatible":
                headers = self._headers_for(p)
                model = self._resolve_model(p, model)
                payload = {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "stream": on_token is not None,
                }
                if urlsplit(p.base_url).hostname == "api.openai.com" and model.startswith(("gpt-5", "o1", "o3", "o4")):
                    payload["max_completion_tokens"] = payload.pop("max_tokens")
                    payload.pop("temperature", None)
                use_schema = bool(schema) and p.base_url not in self._no_schema
                if use_schema:
                    payload["response_format"] = {
                        "type": "json_schema",
                        "json_schema": {"name": "resposta", "strict": True, "schema": schema},
                    }
                url = f"{p.base_url}/chat/completions"
                r = self._post(url, payload, headers, p.timeout_s, on_token)
                if use_schema and r.status_code in (400, 422, 501):
                    # Servidor não aceita saída estruturada: lembra e repete sem ela.
                    r.close()
                    self._no_schema.add(p.base_url)
                    payload.pop("response_format", None)
                    r = self._post(url, payload, headers, p.timeout_s, on_token)
                r.raise_for_status()
                response_text = self._read(r, "openai", on_token, usage)

            else:
                raise RuntimeError(f"Provider não suportado: {p.provider}")

            if external and self.budget_manager is not None:
                in_tok = usage.get("in") or self.budget_manager.estimate_tokens(prompt)
                out_tok = usage.get("out") or self.budget_manager.estimate_tokens(response_text)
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

    # ----- Envio e leitura (com ou sem streaming) -----

    @staticmethod
    def _post(url, payload, headers, timeout, on_token):
        """POST com espera curta em limite de taxa (429): falhar no meio de uma tarefa
        obrigaria a repetir (e pagar de novo) todos os passos anteriores."""
        for attempt in range(MAX_RATE_RETRIES + 1):
            # allow_redirects=False: um redirecionamento não pode levar a chave/código a outro host.
            r = requests.post(url, json=payload, headers=headers, timeout=timeout,
                              stream=on_token is not None, allow_redirects=False)
            if getattr(r, "status_code", None) != 429:
                return r
            wait = _retry_after(r)
            if attempt == MAX_RATE_RETRIES or wait is None or wait > MAX_RATE_WAIT_S:
                r.close()
                hint = f" O provedor pede para esperar {int(wait)} s." if wait else ""
                raise RuntimeError("Limite de uso da API atingido (HTTP 429)." + hint)
            r.close()
            time.sleep(wait)

    @staticmethod
    def _read(r, kind: str, on_token, usage: dict | None = None) -> str:
        usage = {} if usage is None else usage
        if on_token is None:
            data = r.json()
            _take_usage(data, usage)
            if kind == "ollama":
                return data.get("response", "")
            return data["choices"][0]["message"]["content"] or ""
        parts, raw, saw_event = [], [], False
        try:
            # Lê em bytes e quebra só em "\n": com decode_unicode o requests usa
            # str.splitlines(), que também quebra em U+2028, U+0085 etc. — caracteres
            # que o llama.cpp envia sem escapar dentro do JSON, cortando a linha no meio.
            for raw_line in r.iter_lines(delimiter=b"\n"):
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r")
                if not line:
                    continue
                if kind != "ollama" and not saw_event and not line.startswith("data:"):
                    raw.append(line)  # talvez JSON comum (servidor sem streaming)
                    continue
                if kind == "ollama":
                    obj = json.loads(line)
                    _take_usage(obj, usage)
                    piece, done = obj.get("response", ""), bool(obj.get("done"))
                else:
                    if not line.startswith("data:"):
                        continue
                    saw_event = True
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    obj = json.loads(data)
                    _take_usage(obj, usage)
                    choice = (obj.get("choices") or [{}])[0]
                    piece = (choice.get("delta") or {}).get("content") or ""
                    done = False
                if piece:
                    parts.append(piece)
                    if on_token(piece) is False:
                        raise GenerationCancelled("Geração interrompida.")
                if done:
                    break
            if kind != "ollama" and not saw_event and raw:
                # Servidor ignorou "stream": a resposta veio inteira em JSON.
                text = json.loads("\n".join(raw))["choices"][0]["message"]["content"] or ""
                if text and on_token(text) is False:
                    raise GenerationCancelled("Geração interrompida.")
                return text
        finally:
            r.close()  # fechar a conexão faz o servidor parar de gerar
        return "".join(parts)

    # ----- Modelo automático e orçamento de contexto -----

    def _resolve_model(self, p, model, headers=None):
        """Troca "auto" pelo primeiro modelo que o servidor anuncia."""
        if not is_auto_model(model):
            return model
        if p.base_url in self._auto_models:
            return self._auto_models[p.base_url]
        try:
            found = self.discover_models(p)
        except Exception:
            found = []
        resolved = found[0].id if found else "local-model"
        if found:
            self._auto_models[p.base_url] = resolved
        return resolved

    def server_context_tokens(self, p) -> int | None:
        """Contexto real do servidor (llama.cpp informa em /props). None se desconhecido."""
        if p.provider != "openai_compatible" or p.requires_key:
            return None
        if p.base_url in self._server_ctx:
            return self._server_ctx[p.base_url]
        root = p.base_url[:-3] if p.base_url.endswith("/v1") else p.base_url
        n_ctx = None
        try:
            r = requests.get(f"{root}/props", timeout=3)
            if r.ok:
                data = r.json()
                settings = data.get("default_generation_settings") or {}
                n_ctx = settings.get("n_ctx") or data.get("n_ctx")
                n_ctx = int(n_ctx) if n_ctx else None
        except (requests.RequestException, ValueError):
            # Servidor fora do ar: não memoriza, tenta de novo no próximo pedido.
            return None
        self._server_ctx[p.base_url] = n_ctx
        return n_ctx

    def _budget(self, p, policy):
        """(tokens de contexto, tokens máximos de resposta) para esta chamada."""
        ctx = self.server_context_tokens(p) or (policy.context_window if policy else 8192)
        max_tokens = policy.max_tokens if policy else 1024
        # A resposta nunca pode ocupar mais da metade do contexto.
        max_tokens = max(256, min(max_tokens, ctx // 2))
        if is_external(p) and self.budget_manager is not None:
            cfg = self.budget_manager.load_config()
            if cfg.economy_external and cfg.max_input_tokens > 0:
                # Quem monta o prompt (contexto e agente) usa ctx - resposta.
                ctx = min(ctx, cfg.max_input_tokens + max_tokens)
        return ctx, max_tokens

    def context_budget(self, task: str = "chat"):
        p, _model = self.resolved_target(task)
        policy = self.task_policy_manager.get(task) if self.task_policy_manager else None
        return self._budget(p, policy)

    def forget_server_info(self):
        """Esquece contexto/modelo detectados (ex.: após trocar de perfil)."""
        self._auto_models.clear()
        self._server_ctx.clear()
        self._no_schema.clear()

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
