#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Constructor del Calendario de Efemérides (@culiojortazar).

Flujo completo:
  1) Carga data/efemerides_db.json existente (caché incremental).
  2) Sincroniza desde Substack (/api/v1/archive + /api/v1/posts/<slug>,
     o fallback RSS /feed con <content:encoded> si el Archive no responde).
  3) Clasifica todas las efemérides con classifier.py + data/overrides.json.
  4) Guarda data/efemerides_db.json y data/build_stats.json.
  5) Comprime el payload JSON con gzip+Base64, embebe logo y banner, y genera:
       - calendario_efemerides.html (portable autocontenido)
       - dist/index.html            (listo para GitHub Pages)
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from typing import Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from classifier import AMBITOS_DEF, AREAS_DEF, classify_item  # noqa: E402
from parser_substack import (  # noqa: E402
    PUBLICATION_URL,
    fetch_archive_index,
    fetch_posts_bodies_parallel,
    fetch_rss_efemerides,
    parse_substack_body,
)

DB_PATH = os.path.join(PROJECT_DIR, "data", "efemerides_db.json")
OVERRIDES_PATH = os.path.join(PROJECT_DIR, "data", "overrides.json")
STATS_PATH = os.path.join(PROJECT_DIR, "data", "build_stats.json")
TEMPLATE_PATH = os.path.join(PROJECT_DIR, "templates", "calendar_template.html")
LOGO_PATH = os.path.join(PROJECT_DIR, "assets", "logo_embed.jpg")
BANNER_PATH = os.path.join(PROJECT_DIR, "assets", "banner_embed.jpg")
OUT_PORTABLE = os.path.join(PROJECT_DIR, "calendario_efemerides.html")
OUT_PAGES = os.path.join(PROJECT_DIR, "dist", "index.html")


def _load_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _b64_file(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def sync_database(
    existing_days: dict[str, dict[str, Any]],
    *,
    refresh_recent: int = 5,
    force_refresh: bool = False,
    rss_only: bool = False,
    max_workers: int = 3,
) -> tuple[dict[str, dict[str, Any]], str]:
    """Devuelve (days_raw_map, sync_source)."""
    days: dict[str, dict[str, Any]] = dict(existing_days)

    if not rss_only:
        try:
            print(f"[sync] Consultando índice completo en {PUBLICATION_URL}/api/v1/archive ...", flush=True)
            archive_idx = fetch_archive_index()
            print(f"[sync] Entregas de efemérides publicadas en Substack: {len(archive_idx)}", flush=True)

            # Si el archive completo respondió OK (>100 días o no teníamos caché grande),
            # excluir cualquier día que ya no figure publicado (evita links 404).
            if len(archive_idx) >= 50 or len(days) < 50:
                removed = set(days.keys()) - set(archive_idx.keys())
                if removed:
                    print(f"[sync] Excluyendo {len(removed)} día(s) no publicados actualmente: {sorted(removed)}", flush=True)
                days = {k: v for k, v in days.items() if k in archive_idx}

            # Determinar qué posts necesitan descarga de body_html
            sorted_entries = sorted(
                archive_idx.values(),
                key=lambda x: x.get("post_date") or "",
                reverse=True,
            )
            recent_keys = {e["key"] for e in sorted_entries[: max(0, refresh_recent)]}

            to_fetch: list[dict[str, Any]] = []
            for entry in sorted_entries:
                k = entry["key"]
                prev = days.get(k)
                needs = (
                    force_refresh
                    or prev is None
                    or not prev.get("raw_items")
                    or prev.get("slug") != entry["slug"]
                    or prev.get("post_date") != entry["post_date"]
                    or k in recent_keys
                )
                if needs:
                    to_fetch.append(entry)
                else:
                    # Actualizar metadatos livianos si cambiaron
                    prev["title"] = entry["title"]
                    prev["url"] = entry["url"]
                    prev["post_date"] = entry["post_date"]

            print(f"[sync] Descargando cuerpo completo de {len(to_fetch)} día(s) (max_workers={max_workers})...", flush=True)
            fetched, errors = fetch_posts_bodies_parallel(to_fetch, max_workers=max_workers)
            if errors:
                print(f"[warn] {len(errors)} error(es) al descargar posts: {errors[:5]}", flush=True)

            for k, post in fetched.items():
                meta = archive_idx[k]
                raw_items = parse_substack_body(post.get("body_html") or "")
                days[k] = {
                    "key": k,
                    "month": meta["month"],
                    "month_name": meta["month_name"],
                    "day": meta["day"],
                    "slug": meta["slug"],
                    "title": (post.get("title") or meta["title"]).strip(),
                    "subtitle": (post.get("subtitle") or meta.get("subtitle") or "").strip(),
                    "url": post.get("canonical_url") or meta["url"],
                    "post_date": (post.get("post_date") or meta["post_date"])[:10],
                    "raw_items": raw_items,
                }

            return days, "archive_api"
        except Exception as exc:
            print(f"[warn] Falló /api/v1/archive ({exc}). Usando fallback RSS /feed...", flush=True)

    # Fallback RSS público con <content:encoded>
    try:
        print(f"[rss] Consultando {PUBLICATION_URL}/feed ...", flush=True)
        rss_entries = fetch_rss_efemerides()
        print(f"[rss] Efemérides encontradas en el feed RSS: {len(rss_entries)}", flush=True)
    except Exception as rss_exc:
        print(f"[warn] Fallback RSS también falló ({rss_exc}).", flush=True)
        if days:
            print(
                f"[ok] Conservando caché local existente ({len(days)} día(s)) para no interrumpir el despliegue.",
                flush=True,
            )
            return days, "local_cache"
        raise

    updated_count = 0
    for k, entry in rss_entries.items():
        body_html = entry.get("body_html") or ""
        raw_items = parse_substack_body(body_html) if body_html else []
        if not raw_items and k in days and days[k].get("raw_items"):
            # No pisar datos existentes con vacío si el RSS vino truncado
            continue
        days[k] = {
            "key": k,
            "month": entry["month"],
            "month_name": entry["month_name"],
            "day": entry["day"],
            "slug": entry["slug"],
            "title": entry["title"],
            "subtitle": entry.get("subtitle") or "",
            "url": entry["url"],
            "post_date": entry["post_date"],
            "raw_items": raw_items,
        }
        updated_count += 1
    print(f"[rss] Días actualizados/fusionados desde RSS: {updated_count} (total conservado: {len(days)})", flush=True)
    return days, "rss_feed"


def classify_all(days_raw: dict[str, dict[str, Any]], overrides: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Clasifica cada ítem y calcula estadísticas agregadas."""
    compact_days: dict[str, Any] = {}
    area_counts: Counter[str] = Counter()
    ambito_counts: Counter[str] = Counter()
    total_items = 0
    total_with_images = 0
    total_with_year = 0
    total_images = 0

    for k in sorted(days_raw.keys()):
        d = days_raw[k]
        raw_items = d.get("raw_items") or []
        classified_items = []
        compact_items = []

        for raw in raw_items:
            ci = classify_item(k, raw, overrides=overrides)
            classified_items.append(ci)

            total_items += 1
            if ci["images"]:
                total_with_images += 1
                total_images += len(ci["images"])
            if ci["year_num"] is not None:
                total_with_year += 1
            for aid in ci["areas"]:
                area_counts[aid] += 1
            ambito_counts[ci["ambito"]] += 1

            compact_items.append(
                {
                    "o": ci["order"],
                    "e": ci["emoji"],
                    "t": ci["title"],
                    "p": ci["paragraphs"],
                    "im": ci["images"],
                    "yn": ci["year_num"],
                    "yl": ci["year_label"],
                    "a": ci["areas"],
                    "g": ci["ambito"],
                }
            )

        d["items"] = classified_items
        compact_days[k] = {
            "t": d["title"],
            "u": d["url"],
            "pd": d["post_date"],
            "items": compact_items,
        }

    month_counts: Counter[str] = Counter(k.split("-")[0] for k in compact_days.keys())
    stats = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_days": len(compact_days),
        "total_items": total_items,
        "total_with_images": total_with_images,
        "total_images": total_images,
        "pct_with_images": round((total_with_images / total_items * 100), 1) if total_items else 0.0,
        "total_with_year": total_with_year,
        "pct_with_year": round((total_with_year / total_items * 100), 1) if total_items else 0.0,
        "days_by_month": dict(sorted(month_counts.items())),
        "items_by_area": {a["id"]: area_counts.get(a["id"], 0) for a in AREAS_DEF},
        "items_by_ambito": {amb["id"]: ambito_counts.get(amb["id"], 0) for amb in AMBITOS_DEF},
    }
    return compact_days, stats


def build_html(compact_days: dict[str, Any], stats: dict[str, Any]) -> tuple[int, int]:
    """Comprime payload con gzip+b64 e inyecta en el template HTML."""
    payload = {
        "meta": {
            "updated_at": stats["updated_at"],
            "total_days": stats["total_days"],
            "total_items": stats["total_items"],
            "total_with_images": stats["total_with_images"],
            "publication_url": PUBLICATION_URL,
        },
        "areas": AREAS_DEF,
        "ambitos": AMBITOS_DEF,
        "days": compact_days,
    }
    raw_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    gz_bytes = gzip.compress(raw_bytes, compresslevel=9)
    payload_b64 = base64.b64encode(gz_bytes).decode("ascii")

    logo_b64 = _b64_file(LOGO_PATH)
    banner_b64 = _b64_file(BANNER_PATH)

    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        tpl = f.read()

    html = (
        tpl.replace("__PAYLOAD_B64__", payload_b64)
        .replace("__LOGO_B64__", logo_b64)
        .replace("__BANNER_B64__", banner_b64)
    )

    os.makedirs(os.path.dirname(OUT_PAGES), exist_ok=True)
    with open(OUT_PORTABLE, "w", encoding="utf-8") as f:
        f.write(html)
    with open(OUT_PAGES, "w", encoding="utf-8") as f:
        f.write(html)

    return len(raw_bytes), os.path.getsize(OUT_PORTABLE)


def main() -> None:
    parser = argparse.ArgumentParser(description="Construye el Calendario de Efemérides autocontenido")
    parser.add_argument("--no-sync", action="store_true", help="Reconstruye solo desde data/efemerides_db.json")
    parser.add_argument("--refresh-recent", type=int, default=5, help="Re-descargar los N días más recientes (default 5)")
    parser.add_argument("--force-refresh", action="store_true", help="Re-descargar todos los posts publicados")
    parser.add_argument("--rss-only", action="store_true", help="Usar únicamente el fallback RSS /feed")
    parser.add_argument("--workers", type=int, default=3, help="Hilos paralelos para Substack API (default 3)")
    args = parser.parse_args()

    existing_db = _load_json(DB_PATH, {"days": {}})
    days_raw: dict[str, dict[str, Any]] = existing_db.get("days") or {}
    overrides_file = _load_json(OVERRIDES_PATH, {"items": {}})
    overrides = overrides_file.get("items") or {}

    sync_source = "local_cache"
    if not args.no_sync:
        days_raw, sync_source = sync_database(
            days_raw,
            refresh_recent=args.refresh_recent,
            force_refresh=args.force_refresh,
            rss_only=args.rss_only,
            max_workers=args.workers,
        )

    if not days_raw:
        print("[error] No hay días de efemérides para construir el calendario.", file=sys.stderr)
        sys.exit(1)

    compact_days, stats = classify_all(days_raw, overrides)
    stats["sync_source"] = sync_source
    # Si Substack no respondió (fallback a caché local sin novedades) y ya existe build previo,
    # preservar updated_at para evitar commits vacíos solo por cambio de timestamp.
    if (
        not args.no_sync
        and sync_source == "local_cache"
        and existing_db.get("updated_at")
        and os.path.exists(OUT_PAGES)
        and os.path.exists(OUT_PORTABLE)
    ):
        stats["updated_at"] = existing_db["updated_at"]
        print("[ok] Sin cambios remotos; preservando salidas y updated_at existentes.", flush=True)
        return

    _save_json(DB_PATH, {"updated_at": stats["updated_at"], "sync_source": sync_source, "days": days_raw})
    _save_json(STATS_PATH, stats)

    raw_len, html_len = build_html(compact_days, stats)

    print("\n=== CALENDARIO DE EFEMÉRIDES — RESUMEN DE BUILD ===")
    print(f"Fuente de sincronización : {sync_source}")
    print(f"Días publicados          : {stats['total_days']}")
    print(f"Efemérides totales       : {stats['total_items']}")
    print(f"Con ilustración          : {stats['total_with_images']} ({stats['pct_with_images']}%) — {stats['total_images']} imágenes")
    print(f"Con año identificado     : {stats['total_with_year']} ({stats['pct_with_year']}%)")
    print(f"JSON crudo               : {raw_len / (1024 * 1024):.2f} MB")
    print(f"HTML autocontenido final : {html_len / (1024 * 1024):.2f} MB")
    print("Por ámbito               :", stats["items_by_ambito"])
    print("Por área temática        :")
    for a in AREAS_DEF:
        cnt = stats["items_by_area"].get(a["id"], 0)
        print(f"  {a['emoji']} {a['label']:34s} {cnt:5d}")
    print(f"\nSalidas:\n  - {OUT_PORTABLE}\n  - {OUT_PAGES}")


if __name__ == "__main__":
    main()
