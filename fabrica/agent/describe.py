"""Textos curtos das ações do agente (usados na janela e no terminal)."""

from __future__ import annotations

import json


def describe_action(name: str, args: dict) -> str:
    if name == "run_command":
        return args.get("command", "")
    if name in ("search", "glob"):
        return args.get("pattern", "")
    if "path" in args:
        return args["path"]
    return json.dumps(args, ensure_ascii=False)[:200]


def approval_detail(name: str, args: dict) -> str:
    if name == "write_file":
        return f"{args['path']}\n\n{args['content'][:4000]}"
    if name == "edit_file":
        return (f"{args['path']}\n\n--- antes ---\n{args['old_text'][:2000]}"
                f"\n\n--- depois ---\n{args['new_text'][:2000]}")
    return describe_action(name, args)
