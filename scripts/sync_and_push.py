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

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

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

TZ_ART = timezone(timedelta(hours=-3))
STATE_DIR = os.path.expanduser("~/.config/tuiteador_sync_state")
STATUS_PATH = os.path.join(STATE_DIR, "calendario_efemerides_sync.json")


def today_art_str() -> str:
    return datetime.now(TZ_ART).strftime("%Y-%m-%d")


def _load_status() -> dict:
    try:
        with open(STATUS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def is_done_for_date(date_str: str) -> bool:
    st = _load_status()
    return st.get("date") == date_str and st.get("ok") is True


def write_status(ok: bool, note: str = "") -> None:
    today = today_art_str()
    if not ok and is_done_for_date(today):
        # Preservar éxito previo del mismo día para no disparar reintentos innecesarios
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    os.chmod(STATE_DIR, 0o700)
    payload: dict = {
        "date": today,
        "ok": bool(ok),
        "updated_at": datetime.now(TZ_ART).isoformat(timespec="seconds"),
    }
    if note:
        payload["note"] = note
    tmp_path = f"{STATUS_PATH}.tmp.{os.getpid()}"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, STATUS_PATH)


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
    parser = argparse.ArgumentParser(
        description="Sincroniza Calendario de Efemérides y Repositorio de Substack con GitHub Pages"
    )
    parser.add_argument(
        "--check-status",
        action="store_true",
        help="Sale con código 0 si hoy (ART) ya finalizó correctamente; 1 si está pendiente o falló.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="No imprime salida al usar --check-status.",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Fecha YYYY-MM-DD (ART) opcional para evaluar con --check-status.",
    )
    args = parser.parse_args()

    if args.check_status:
        target_date = args.date or today_art_str()
        done = is_done_for_date(target_date)
        if not args.quiet:
            print(f"[status] {target_date}: {'DONE' if done else 'PENDING'}")
        sys.exit(0 if done else 1)

    try:
        ok_cal = sync_calendario_efemerides()
        ok_repo = sync_repositorio_substack()
    except Exception as exc:
        print(f"[error] Excepción durante la sincronización: {exc}", file=sys.stderr)
        write_status(False, note=str(exc))
        sys.exit(1)

    if not (ok_cal and ok_repo):
        write_status(False, note=f"ok_cal={ok_cal}, ok_repo={ok_repo}")
        sys.exit(1)

    write_status(True)
    print("\n[ok] Sincronización completa de ambos sitios finalizada.")


if __name__ == "__main__":
    main()
