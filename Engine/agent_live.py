#!/usr/bin/env python3
"""
agent_live.py - Zero-Token Live Control Telemetry Emitter for CAedit v2 (macOS & Windows).

Whenever an AI Agent (Antigravity / Claude) runs CAedit's local Engine CLI tools
(`pipeline.py`, `agent_toolkit.py`, `capcut_engine.py`), this module atomically writes a tiny
JSON heartbeat into `~/Documents/CAedit_Data/Cache/agent_live.json`.

Both the macOS SwiftUI app and the Windows PyWebView app observe that file (~0% idle CPU)
to illuminate active pipeline buttons/steps, display live HyperFrames & frame previews,
and auto-load exported director plans into the Timeline Draft tab — costing ZERO extra AI tokens!
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from platform_compat import get_caedit_data_root


def get_agent_live_path() -> Path:
    return get_caedit_data_root() / "Cache" / "agent_live.json"


def emit_agent_live(
    stage: str,
    step_index: int,
    title: str,
    detail: str = "",
    *,
    active: bool = True,
    progress: float = 0.0,
    project_name: str = "",
    preview_image: str = "",
    plan_path: str = "",
    qc_passed: Optional[bool] = None,
) -> None:
    """Atomically update agent_live.json; silently no-ops if Documents is read-only inside sandbox."""
    try:
        live_path = get_agent_live_path()
        live_path.parent.mkdir(parents=True, exist_ok=True)
        prev: Dict[str, Any] = {}
        if live_path.is_file():
            try:
                prev = json.loads(live_path.read_text(encoding="utf-8"))
            except Exception:
                prev = {}

        now = time.time()
        ts_str = time.strftime("%H:%M:%S")
        events: List[Dict[str, Any]] = list(prev.get("recent_events") or [])
        # Reset old history if previous session was > 15 minutes ago
        if now - float(prev.get("updated_at") or 0) > 900:
            events = []
            prev = {}

        ev_line = f"{title}" + (f" · {detail}" if detail else "")
        if not events or events[-1].get("text") != ev_line:
            events.append({"time": ts_str, "stage": stage, "text": ev_line})
        events = events[-24:]

        payload: Dict[str, Any] = {
            "active": bool(active),
            "updated_at": round(now, 3),
            "stage": stage,
            "step_index": max(1, min(5, int(step_index))),
            "title": title,
            "detail": detail,
            "progress": round(max(0.0, min(1.0, float(progress))), 3),
            "project_name": project_name or str(prev.get("project_name") or ""),
            "preview_image": preview_image if preview_image else str(prev.get("preview_image") or ""),
            "plan_path": plan_path if plan_path else str(prev.get("plan_path") or ""),
            "qc_passed": qc_passed if qc_passed is not None else prev.get("qc_passed"),
            "recent_events": events,
        }
        tmp_path = live_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, live_path)
    except Exception:
        pass
