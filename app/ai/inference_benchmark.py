
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
import time
import requests


class BenchmarkCancelled(RuntimeError):
    pass


@dataclass
class InferenceBenchmarkResult:
    provider: str
    model: str
    prompt: str
    success: bool
    ttft_s: float | None
    total_s: float | None
    eval_count: int | None
    eval_duration_ns: int | None
    tokens_per_second: float | None
    response_chars: int
    error: str | None = None
    timestamp: str | None = None
    cancelled: bool = False

    def to_dict(self):
        return asdict(self)


class InferenceBenchmark:
    """
    Benchmark real de inferência, agora com cancelamento cooperativo.
    """

    DEFAULT_PROMPT = (
        "Responda em português com exatamente três frases curtas explicando "
        "o que é uma função em programação."
    )

    def __init__(self, timeout_s: int = 120):
        self.timeout_s = timeout_s

    def run(
        self,
        profile,
        model: str,
        headers: dict | None = None,
        prompt: str | None = None,
        cancel_event=None,
    ):
        prompt = prompt or self.DEFAULT_PROMPT
        if profile.provider == "ollama":
            return self._run_ollama(profile, model, prompt, cancel_event)
        if profile.provider == "openai_compatible":
            return self._run_openai_compatible(profile, model, prompt, headers or {}, cancel_event)
        return InferenceBenchmarkResult(
            provider=profile.provider,
            model=model,
            prompt=prompt,
            success=False,
            ttft_s=None,
            total_s=None,
            eval_count=None,
            eval_duration_ns=None,
            tokens_per_second=None,
            response_chars=0,
            error=f"Provider não suportado: {profile.provider}",
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
        )

    @staticmethod
    def _cancelled(cancel_event):
        return bool(cancel_event is not None and cancel_event.is_set())

    def _run_ollama(self, profile, model: str, prompt: str, cancel_event=None):
        started = time.perf_counter()
        first_token_at = None
        response_chars = 0
        eval_count = None
        eval_duration = None

        payload = {
            "model": model,
            "prompt": prompt,
            "stream": True,
            "options": {"temperature": 0, "num_predict": 64},
        }

        try:
            if self._cancelled(cancel_event):
                raise BenchmarkCancelled("Benchmark cancelado.")

            with requests.post(
                f"{profile.base_url}/api/generate",
                json=payload,
                timeout=self.timeout_s,
                stream=True,
            ) as r:
                r.raise_for_status()

                for raw in r.iter_lines():
                    if self._cancelled(cancel_event):
                        raise BenchmarkCancelled("Benchmark cancelado.")
                    if not raw:
                        continue

                    data = json.loads(raw.decode("utf-8", errors="replace"))
                    piece = data.get("response") or ""
                    if piece and first_token_at is None:
                        first_token_at = time.perf_counter()
                    response_chars += len(piece)

                    if data.get("done"):
                        eval_count = data.get("eval_count")
                        eval_duration = data.get("eval_duration")

            total = time.perf_counter() - started
            ttft = None if first_token_at is None else first_token_at - started

            tps = None
            if eval_count and eval_duration:
                seconds = eval_duration / 1_000_000_000
                if seconds > 0:
                    tps = eval_count / seconds

            return InferenceBenchmarkResult(
                provider="ollama",
                model=model,
                prompt=prompt,
                success=True,
                ttft_s=round(ttft, 3) if ttft is not None else None,
                total_s=round(total, 3),
                eval_count=int(eval_count) if eval_count is not None else None,
                eval_duration_ns=int(eval_duration) if eval_duration is not None else None,
                tokens_per_second=round(tps, 2) if tps is not None else None,
                response_chars=response_chars,
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
            )

        except BenchmarkCancelled as e:
            return InferenceBenchmarkResult(
                provider="ollama",
                model=model,
                prompt=prompt,
                success=False,
                ttft_s=None,
                total_s=round(time.perf_counter() - started, 3),
                eval_count=None,
                eval_duration_ns=None,
                tokens_per_second=None,
                response_chars=response_chars,
                error=str(e),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                cancelled=True,
            )
        except Exception as e:
            return InferenceBenchmarkResult(
                provider="ollama",
                model=model,
                prompt=prompt,
                success=False,
                ttft_s=None,
                total_s=round(time.perf_counter() - started, 3),
                eval_count=None,
                eval_duration_ns=None,
                tokens_per_second=None,
                response_chars=response_chars,
                error=str(e),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
            )

    def _run_openai_compatible(self, profile, model: str, prompt: str, headers: dict, cancel_event=None):
        started = time.perf_counter()

        if self._cancelled(cancel_event):
            return InferenceBenchmarkResult(
                provider="openai_compatible",
                model=model,
                prompt=prompt,
                success=False,
                ttft_s=None,
                total_s=0.0,
                eval_count=None,
                eval_duration_ns=None,
                tokens_per_second=None,
                response_chars=0,
                error="Benchmark cancelado.",
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                cancelled=True,
            )

        try:
            r = requests.post(
                f"{profile.base_url}/chat/completions",
                headers=headers,
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0,
                    "max_tokens": 128,
                    "stream": False,
                },
                timeout=self.timeout_s,
            )
            r.raise_for_status()

            if self._cancelled(cancel_event):
                raise BenchmarkCancelled("Benchmark cancelado.")

            total = time.perf_counter() - started
            data = r.json()

            text = ""
            try:
                text = data["choices"][0]["message"]["content"] or ""
            except Exception:
                pass

            completion_tokens = None
            try:
                completion_tokens = int(data.get("usage", {}).get("completion_tokens"))
            except Exception:
                completion_tokens = None

            # llama.cpp informa a velocidade real de geração em "timings".
            timings = data.get("timings") or {}
            tps = timings.get("predicted_per_second")
            ttft = None
            if timings.get("prompt_ms") is not None:
                ttft = float(timings["prompt_ms"]) / 1000.0
            eval_ns = int(timings["predicted_ms"] * 1e6) if timings.get("predicted_ms") else None
            if tps is None and completion_tokens and total > 0:
                tps = completion_tokens / total  # estimativa (inclui processamento do prompt)

            return InferenceBenchmarkResult(
                provider="openai_compatible",
                model=model,
                prompt=prompt,
                success=True,
                ttft_s=round(ttft, 3) if ttft is not None else None,
                total_s=round(total, 3),
                eval_count=completion_tokens or timings.get("predicted_n"),
                eval_duration_ns=eval_ns,
                tokens_per_second=round(tps, 2) if tps is not None else None,
                response_chars=len(text),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
            )

        except BenchmarkCancelled as e:
            return InferenceBenchmarkResult(
                provider="openai_compatible",
                model=model,
                prompt=prompt,
                success=False,
                ttft_s=None,
                total_s=round(time.perf_counter() - started, 3),
                eval_count=None,
                eval_duration_ns=None,
                tokens_per_second=None,
                response_chars=0,
                error=str(e),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                cancelled=True,
            )
        except Exception as e:
            return InferenceBenchmarkResult(
                provider="openai_compatible",
                model=model,
                prompt=prompt,
                success=False,
                ttft_s=None,
                total_s=round(time.perf_counter() - started, 3),
                eval_count=None,
                eval_duration_ns=None,
                tokens_per_second=None,
                response_chars=0,
                error=str(e),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
            )


class BenchmarkCache:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load_all(self) -> list[InferenceBenchmarkResult]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        out = []
        for item in data if isinstance(data, list) else []:
            try:
                # compatibilidade com resultados anteriores sem "cancelled"
                item.setdefault("cancelled", False)
                out.append(InferenceBenchmarkResult(**item))
            except Exception:
                continue
        return out

    def append(self, result: InferenceBenchmarkResult):
        items = self.load_all()
        items.append(result)
        self.path.write_text(
            json.dumps([x.to_dict() for x in items[-300:]], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def latest_for_model(self, provider: str, model: str):
        matches = [
            x for x in self.load_all()
            if x.provider == provider and x.model == model and x.success
        ]
        return matches[-1] if matches else None

    def history_for_model(self, provider: str, model: str):
        return [
            x for x in self.load_all()
            if x.provider == provider and x.model == model and x.success
        ]
