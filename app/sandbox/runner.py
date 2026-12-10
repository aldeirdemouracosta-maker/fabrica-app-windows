
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import threading
import time

import psutil

from app.sandbox.windows_job import WindowsJobObject
from app.sandbox.network import network_isolation_prefix


@dataclass
class SandboxPolicy:
    timeout_s: int = 90
    memory_limit_mb: int | None = 768
    copy_project: bool = True
    preserve_temp: bool = False
    network_policy: str = "not_enforced"   # "block" = sem rede, se o SO permitir
    allow_project_write: bool = True
    use_windows_job_object: bool = True


@dataclass
class SandboxResult:
    status: str
    returncode: int | None
    duration_s: float
    stdout: str
    stderr: str
    command: list[str]
    working_dir: str
    timed_out: bool
    cancelled: bool
    killed_processes: int
    isolation_level: str
    network_enforced: bool
    memory_limit_enforced: bool

    def to_dict(self):
        return asdict(self)


class SandboxError(RuntimeError):
    pass


class SandboxRunner:
    SKIP_NAMES = {
        ".git", ".fabrica", ".venv", "venv", "node_modules",
        "__pycache__", ".pytest_cache", "dist", "build",
        ".venv*", "venv-*", "venv_*"
    }

    def __init__(self, policy: SandboxPolicy | None = None):
        self.policy = policy or SandboxPolicy()
        self._last_temp: Path | None = None
        self._active_proc: subprocess.Popen | None = None
        self._job = None
        self._cancel_requested = threading.Event()

    def stage_project(self, project_root: Path) -> Path:
        project_root = Path(project_root).resolve()
        if not project_root.is_dir():
            raise SandboxError(f"Projeto inválido: {project_root}")

        temp_root = Path(tempfile.mkdtemp(prefix="fabrica-sandbox-"))
        staged = temp_root / "project"

        if self.policy.copy_project:
            shutil.copytree(
                project_root,
                staged,
                ignore=shutil.ignore_patterns(*self.SKIP_NAMES),
                dirs_exist_ok=True,
            )
        else:
            staged.mkdir(parents=True, exist_ok=True)

        self._last_temp = temp_root
        return staged.resolve()

    def cancel(self):
        self._cancel_requested.set()

        if self._job is not None:
            try:
                self._job.terminate(2)
                return
            except Exception:
                pass

        if self._active_proc is not None and self._active_proc.poll() is None:
            self._kill_tree(self._active_proc.pid)

    def run(self, command: list[str], project_root: Path, cwd_relative: str = ".") -> SandboxResult:
        if not command or not all(isinstance(x, str) and x for x in command):
            raise SandboxError("Comando inválido.")

        self._cancel_requested.clear()

        staged = self.stage_project(project_root) if self.policy.copy_project else Path(project_root).resolve()
        cwd = (staged / cwd_relative).resolve()

        if staged != cwd and staged not in cwd.parents:
            raise SandboxError("Diretório de trabalho fora da sandbox.")
        if not cwd.exists():
            raise SandboxError(f"Diretório de trabalho inexistente: {cwd}")

        env = self._restricted_env()
        creationflags = 0
        start_new_session = False

        if os.name == "nt":
            creationflags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            creationflags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            start_new_session = True

        started = time.perf_counter()
        timed_out = False
        cancelled = False
        killed = 0
        memory_limit_enforced = False
        isolation = ["temporary-copy", "process-tree"]
        exec_command = list(command)
        network_enforced = False
        if self.policy.network_policy == "block":
            prefix = network_isolation_prefix()
            if prefix:
                exec_command = prefix + exec_command
                network_enforced = True
                isolation.append("no-network")

        try:
            proc = subprocess.Popen(
                exec_command,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                env=env,
                shell=False,
                creationflags=creationflags,
                start_new_session=start_new_session,
            )
            self._active_proc = proc

            if os.name == "nt" and self.policy.use_windows_job_object:
                try:
                    self._job = WindowsJobObject(self.policy.memory_limit_mb)
                    self._job.assign_pid(proc.pid)
                    isolation.append("windows-job-object")
                    memory_limit_enforced = bool(self.policy.memory_limit_mb)
                except Exception:
                    self._job = None

            deadline = time.monotonic() + self.policy.timeout_s

            while True:
                if self._cancel_requested.is_set():
                    cancelled = True
                    killed += self._terminate_active()
                    break

                if proc.poll() is not None:
                    break

                if time.monotonic() >= deadline:
                    timed_out = True
                    killed += self._terminate_active()
                    break

                time.sleep(0.05)

            try:
                stdout, stderr = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                killed += self._kill_tree(proc.pid)
                stdout, stderr = proc.communicate(timeout=5)

            duration = round(time.perf_counter() - started, 3)

            if cancelled:
                status = "CANCELLED"
            elif timed_out:
                status = "TIMEOUT"
            elif proc.returncode == 0:
                status = "PASS"
            else:
                status = "FAIL"

            return SandboxResult(
                status=status,
                returncode=proc.returncode,
                duration_s=duration,
                stdout=(stdout or "")[-30000:],
                stderr=(stderr or "")[-30000:],
                command=command,
                working_dir=str(cwd),
                timed_out=timed_out,
                cancelled=cancelled,
                killed_processes=killed,
                isolation_level="+".join(isolation),
                network_enforced=network_enforced,
                memory_limit_enforced=memory_limit_enforced,
            )
        finally:
            if self._job is not None:
                try:
                    self._job.close()
                except Exception:
                    pass
                self._job = None
            self._active_proc = None

            if not self.policy.preserve_temp and self._last_temp and self._last_temp.exists():
                shutil.rmtree(self._last_temp, ignore_errors=True)
                self._last_temp = None

    def _terminate_active(self) -> int:
        if self._job is not None:
            try:
                self._job.terminate(2)
                return 1
            except Exception:
                pass

        if self._active_proc is not None:
            return self._kill_tree(self._active_proc.pid)
        return 0

    def cleanup(self):
        self.cancel()
        if self._last_temp and self._last_temp.exists():
            shutil.rmtree(self._last_temp, ignore_errors=True)
        self._last_temp = None

    def _restricted_env(self) -> dict[str, str]:
        src = os.environ
        keep = [
            "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC",
            "PATHEXT", "TEMP", "TMP", "USERPROFILE",
            "LOCALAPPDATA", "APPDATA", "PROGRAMFILES",
            "PROGRAMFILES(X86)", "PROGRAMDATA",
            "PYTHONPATH", "PYTHONHOME",
            "HOME", "LANG", "LC_ALL", "USER", "LOGNAME",
        ]
        env = {k: src[k] for k in keep if k in src}
        env["PYTHONUNBUFFERED"] = "1"
        env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        env["FABRICA_SANDBOX"] = "1"

        for k in list(env):
            if "PROXY" in k.upper():
                env.pop(k, None)
        return env

    def _kill_tree(self, pid: int) -> int:
        killed = 0
        try:
            parent = psutil.Process(pid)
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            return 0
        except Exception:
            return 0

        try:
            children = parent.children(recursive=True)
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            children = []
        except Exception:
            children = []

        for proc in children:
            try:
                proc.kill()
                killed += 1
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                pass
            except Exception:
                pass

        try:
            parent.kill()
            killed += 1
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            pass
        except Exception:
            pass

        try:
            psutil.wait_procs(children, timeout=2)
        except Exception:
            pass

        return killed
