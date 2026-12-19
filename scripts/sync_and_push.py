#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sincronización idempotente del Calendario de Efemérides (@culiojortazar)
con GitHub Pages.

Flujo:
  1) Ejecuta scripts/build_calendar.py --refresh-recent 5 para bajar
     entregas nuevas desde Substack y regenerar HTML autocontenido.
  2) Compara `data/efemerides_db.json` contra HEAD ignorando `updated_at`
     para evitar commits innecesarios cuando no hubo cambios reales.
  3) Si hubo novedades reales, hace commit + push a `origin main`,
     disparando el despliegue automático en GitHub Pages.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
BUILD_SCRIPT = os.path.join(SCRIPT_DIR, "build_calendar.py")
DB_REL = "data/efemerides_db.json"
STATS_REL = "data/build_stats.json"
TRACKED_FILES = [
    DB_REL,
    STATS_REL,
    "dist/index.html",
    "calendario_efemerides.html",
]


def run_cmd(args: list[str], cwd: str = PROJECT_DIR, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=check,
    )


def has_real_db_changes() -> tuple[bool, dict]:
    """Compara data/efemerides_db.json local contra HEAD ignorando updated_at."""
    local_path = os.path.join(PROJECT_DIR, DB_REL)
    with open(local_path, "r", encoding="utf-8") as f:
        local_db = json.load(f)

    stats_path = os.path.join(PROJECT_DIR, STATS_REL)
    stats = {}
    if os.path.exists(stats_path):
        with open(stats_path, "r", encoding="utf-8") as f:
            stats = json.load(f)

    head_proc = run_cmd(["git", "show", f"HEAD:{DB_REL}"], check=False)
    if head_proc.returncode != 0:
        return True, stats

    try:
        head_db = json.loads(head_proc.stdout)
    except Exception:
        return True, stats

    # Comparar únicamente el contenido de `days` (ignora `updated_at` y `sync_source`)
    changed = local_db.get("days") != head_db.get("days")
    return changed, stats


def restore_unchanged_outputs() -> None:
    """Restaura archivos rastreados modificados solo por timestamp."""
    run_cmd(["git", "checkout", "--", *TRACKED_FILES], check=False)


def main() -> None:
    print("[sync_and_push] Sincronizando rama local con origin/main ...", flush=True)
    pull_res = run_cmd(["git", "pull", "--rebase", "--autostash", "origin", "main"], check=False)
    if pull_res.returncode != 0:
        print(f"[warn] git pull --rebase falló (continuando con estado local):\n{pull_res.stderr}", file=sys.stderr)

    print("[sync_and_push] Ejecutando build_calendar.py --refresh-recent 5 ...", flush=True)
    res = subprocess.run(
        [sys.executable, BUILD_SCRIPT, "--refresh-recent", "5"],
        cwd=PROJECT_DIR,
    )
    if res.returncode != 0:
        print(f"[error] build_calendar.py falló con código {res.returncode}", file=sys.stderr)
        sys.exit(res.returncode)

    status = run_cmd(["git", "status", "--porcelain", *TRACKED_FILES]).stdout.strip()
    if not status:
        print("[ok] Sin novedades para subir.")
        return

    changed, stats = has_real_db_changes()
    if not changed:
        print("[ok] Solo cambió updated_at (sin nuevas efemérides ni cambios reales). Restaurando archivos y omitiendo commit.")
        restore_unchanged_outputs()
        print("[ok] Sin novedades para subir.")
        return

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    total_days = stats.get("total_days", "?")
    total_items = stats.get("total_items", "?")
    commit_msg = f"chore: sincronizar efemérides Substack ({today_str})"

    print(f"[sync_and_push] Novedades detectadas ({total_days} días, {total_items} efemérides). Commiteando y subiendo...", flush=True)
    run_cmd(["git", "add", *TRACKED_FILES])
    run_cmd(["git", "commit", "-m", commit_msg])
    push_res = run_cmd(["git", "push", "origin", "main"], check=False)
    if push_res.returncode != 0:
        print(f"[error] Falló git push:\n{push_res.stdout}\n{push_res.stderr}", file=sys.stderr)
        sys.exit(push_res.returncode)

    print(f"[ok] Cambios subidos a GitHub ({commit_msg}) — {total_days} días, {total_items} efemérides.")


if __name__ == "__main__":
    main()
