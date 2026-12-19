#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sincronización idempotente del Calendario de Efemérides y del Repositorio
de Substack (@culiojortazar) con GitHub Pages.

Flujo:
  A) calendario_efemerides:
     1) git pull --rebase --autostash origin main
     2) python3 scripts/build_calendar.py --refresh-recent 5
     3) Compara data/efemerides_db.json contra HEAD ignorando updated_at
     4) Si hubo novedades reales, commit + push a origin main.
  B) repositorio_substack (../repositorio_substack):
     1) git pull --rebase --autostash origin main
     2) python3 scripts/sync_catalog.py
     3) Compara web/catalog.json contra HEAD ignorando updated_at
     4) Si hubo novedades reales, commit + push a origin main.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
WORKSPACE_DIR = os.path.dirname(PROJECT_DIR)
REPO_SUBSTACK_DIR = os.path.join(WORKSPACE_DIR, "repositorio_substack")

BUILD_SCRIPT = os.path.join(SCRIPT_DIR, "build_calendar.py")
DB_REL = "data/efemerides_db.json"
STATS_REL = "data/build_stats.json"
TRACKED_FILES = [
    DB_REL,
    STATS_REL,
    "dist/index.html",
    "calendario_efemerides.html",
]

CATALOG_REL = "web/catalog.json"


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


def sync_calendario_efemerides() -> bool:
    print("=== [1/2] Calendario de Efemérides ===", flush=True)
    print("[calendario] Sincronizando rama local con origin/main ...", flush=True)
    pull_res = run_cmd(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=PROJECT_DIR, check=False)
    if pull_res.returncode != 0:
        print(f"[warn] git pull --rebase falló (continuando con estado local):\n{pull_res.stderr}", file=sys.stderr)

    print("[calendario] Ejecutando build_calendar.py --refresh-recent 5 ...", flush=True)
    res = subprocess.run(
        [sys.executable, BUILD_SCRIPT, "--refresh-recent", "5"],
        cwd=PROJECT_DIR,
    )
    if res.returncode != 0:
        print(f"[error] build_calendar.py falló con código {res.returncode}", file=sys.stderr)
        return False

    status = run_cmd(["git", "status", "--porcelain", *TRACKED_FILES], cwd=PROJECT_DIR).stdout.strip()
    if not status:
        print("[calendario] Sin novedades para subir.")
        return True

    changed, stats = has_real_db_changes()
    if not changed:
        print("[calendario] Solo cambió updated_at (sin novedades reales). Restaurando archivos.")
        restore_unchanged_outputs()
        return True

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    total_days = stats.get("total_days", "?")
    total_items = stats.get("total_items", "?")
    commit_msg = f"chore: sincronizar efemérides Substack ({today_str})"

    print(f"[calendario] Novedades detectadas ({total_days} días, {total_items} efemérides). Commiteando y subiendo...", flush=True)
    run_cmd(["git", "add", *TRACKED_FILES], cwd=PROJECT_DIR)
    run_cmd(["git", "commit", "-m", commit_msg], cwd=PROJECT_DIR)
    push_res = run_cmd(["git", "push", "origin", "main"], cwd=PROJECT_DIR, check=False)
    if push_res.returncode != 0:
        print(f"[error] Falló git push en calendario_efemerides:\n{push_res.stdout}\n{push_res.stderr}", file=sys.stderr)
        return False

    print(f"[calendario] Cambios subidos ({commit_msg}) — {total_days} días, {total_items} efemérides.")
    return True


def sync_repositorio_substack() -> bool:
    print("\n=== [2/2] Repositorio de Substack (repositorio-culiojortazar) ===", flush=True)
    sync_script = os.path.join(REPO_SUBSTACK_DIR, "scripts", "sync_catalog.py")
    if not os.path.isfile(sync_script):
        print(f"[warn] No se encontró {sync_script}; omitiendo.", file=sys.stderr)
        return True

    print("[repositorio] Sincronizando rama local con origin/main ...", flush=True)
    pull_res = run_cmd(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=REPO_SUBSTACK_DIR, check=False)
    if pull_res.returncode != 0:
        print(f"[warn] git pull --rebase falló en repositorio_substack:\n{pull_res.stderr}", file=sys.stderr)

    print("[repositorio] Ejecutando scripts/sync_catalog.py ...", flush=True)
    res = subprocess.run([sys.executable, sync_script], cwd=REPO_SUBSTACK_DIR)
    if res.returncode != 0:
        print(f"[error] sync_catalog.py falló con código {res.returncode}", file=sys.stderr)
        return False

    status = run_cmd(["git", "status", "--porcelain", CATALOG_REL], cwd=REPO_SUBSTACK_DIR).stdout.strip()
    if not status:
        print("[repositorio] Sin novedades para subir.")
        return True

    local_path = os.path.join(REPO_SUBSTACK_DIR, CATALOG_REL)
    with open(local_path, "r", encoding="utf-8") as f:
        local_cat = json.load(f)

    changed = True
    head_proc = run_cmd(["git", "show", f"HEAD:{CATALOG_REL}"], cwd=REPO_SUBSTACK_DIR, check=False)
    if head_proc.returncode == 0:
        try:
            head_cat = json.loads(head_proc.stdout)
            loc_cmp = {k: v for k, v in local_cat.items() if k != "updated_at"}
            head_cmp = {k: v for k, v in head_cat.items() if k != "updated_at"}
            changed = loc_cmp != head_cmp
        except Exception:
            changed = True

    if not changed:
        print("[repositorio] Solo cambió updated_at (sin novedades reales). Restaurando web/catalog.json.")
        run_cmd(["git", "checkout", "--", CATALOG_REL], cwd=REPO_SUBSTACK_DIR, check=False)
        return True

    st = local_cat.get("stats") or {}
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    commit_msg = f"chore: sincronizar catálogo Substack ({today_str})"

    print(
        f"[repositorio] Novedades detectadas ({st.get('total_efemerides', '?')} efemérides, "
        f"{st.get('total_articulos_series', '?')} artículos de series). Commiteando y subiendo...",
        flush=True,
    )
    run_cmd(["git", "add", CATALOG_REL], cwd=REPO_SUBSTACK_DIR)
    run_cmd(["git", "commit", "-m", commit_msg], cwd=REPO_SUBSTACK_DIR)
    push_res = run_cmd(["git", "push", "origin", "main"], cwd=REPO_SUBSTACK_DIR, check=False)
    if push_res.returncode != 0:
        print(f"[error] Falló git push en repositorio_substack:\n{push_res.stdout}\n{push_res.stderr}", file=sys.stderr)
        return False

    print(
        f"[repositorio] Cambios subidos ({commit_msg}) — "
        f"{st.get('total_efemerides', '?')} efemérides, {st.get('total_articulos_series', '?')} artículos."
    )
    return True


def main() -> None:
    ok_cal = sync_calendario_efemerides()
    ok_repo = sync_repositorio_substack()
    if not (ok_cal and ok_repo):
        sys.exit(1)
    print("\n[ok] Sincronización completa de ambos sitios finalizada.")


if __name__ == "__main__":
    main()
