
from __future__ import annotations
from dataclasses import dataclass, asdict
import os
import platform

from app.sandbox.network import network_isolation_prefix

@dataclass
class SandboxCapabilities:
    platform: str
    process_tree_control: bool
    temp_project_copy: bool
    timeout_control: bool
    shell_disabled: bool
    network_block: bool
    appcontainer: bool
    windows_sandbox: bool
    windows_job_object: bool
    memory_limit: bool
    manual_cancel: bool

    def to_dict(self):
        return asdict(self)

def detect_capabilities() -> SandboxCapabilities:
    is_windows = os.name == "nt"
    return SandboxCapabilities(
        platform=platform.system(),
        process_tree_control=True,
        temp_project_copy=True,
        timeout_control=True,
        shell_disabled=True,
        network_block=network_isolation_prefix() is not None,
        appcontainer=False,
        windows_sandbox=False,
        windows_job_object=is_windows,
        memory_limit=is_windows,
        manual_cancel=True,
    )
