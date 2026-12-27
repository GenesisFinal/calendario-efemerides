#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Descarga resiliente y parseo estructurado de entregas de Efemérides
desde El Substack de Culio Jortázar (https://culiojortazar.substack.com).

Estrategia de sincronización:
  1) /api/v1/archive?sort=new (paginado por cursor) -> índice completo publicado
     + /api/v1/posts/<slug> (ThreadPoolExecutor max_workers=3 con backoff).
  2) Fallback público /feed (RSS 2.0) leyendo <content:encoded> para soportar
     entornos de CI donde /api/v1/archive pudiera devolver 403.
"""
from __future__ import annotations

import concurrent.futures
import email.utils
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timezone
from typing import Any

from bs4 import BeautifulSoup, Tag

PUBLICATION_URL = "https://culiojortazar.substack.com"
EFEMERIDES_SECTION_ID = 533745
ARCHIVE_URL = f"{PUBLICATION_URL}/api/v1/archive?sort=new"
SECTION_ARCHIVE_URL = f"{PUBLICATION_URL}/api/v1/archive?sort=new&section_id={EFEMERIDES_SECTION_ID}"
POST_API_URL = f"{PUBLICATION_URL}/api/v1/posts/{{slug}}"
RSS_FEED_URL = f"{PUBLICATION_URL}/feed"
SECTION_RSS_FEED_URL = f"{PUBLICATION_URL}/feed?sectionId={EFEMERIDES_SECTION_ID}"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

MONTHS_ES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

MONTH_NAMES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}

IGNORED_CONTAINER_CLASSES = (
    "subscription-widget",
    "captioned-button-wrap",
    "button-wrapper",
    "subscribe-widget",
    "footer",
)

BOILERPLATE_SUBSTRINGS = (
    "gracias por leerme",
    "si te gustó este contenido y quieres apoyar este proyecto",
    "el mail podría cortarse",
    "sugiero abrir aparte",
    "invítame un cafecito",
    "invitame un cafecito",
    "invitar un cafecito",
    "cafecito.app",
    "subscribe now",
    "suscribite gratis",
    "suscríbete gratis",
    "compartir esta publicación",
)

NON_EFEM_IMAGE_PATTERNS = (
    "cafecito.app",
    "substack-custom-email-assets",
    "substack-post-media.s3.amazonaws.com/public/images/static",
    "favicon",
    "avatar",
)

GEO_HEADING_MAP = {
    "argentina": "ar",
    "efemerides de argentina": "ar",
    "efemerides argentinas": "ar",
    "en argentina": "ar",
    "en la argentina": "ar",
    "ambito nacional": "ar",
    "nacionales": "ar",
    "latinoamerica": "latam",
    "america latina": "latam",
    "efemerides de latinoamerica": "latam",
    "efemerides latinoamericanas": "latam",
    "en latinoamerica": "latam",
    "region": "latam",
    "mundo": "mundo",
    "internacionales": "mundo",
    "internacional": "mundo",
    "efemerides del mundo": "mundo",
    "efemerides internacionales": "mundo",
    "en el mundo": "mundo",
    "resto del mundo": "mundo",
    "ambito internacional": "mundo",
}


def _strip_accents(text: str) -> str:
    rep = str.maketrans("áéíóúÁÉÍÓÚüÜñÑ", "aeiouAEIOUuUnN")
    return text.translate(rep)


def _fetch_json(url: str, timeout: int = 25, max_retries: int = 5) -> Any:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
        "Referer": f"{PUBLICATION_URL}/archive",
    }
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait = min(16.0, 1.5 * (2 ** (attempt - 1)))
                time.sleep(wait)
                continue
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(min(8.0, 1.2 * attempt))
                continue
            raise
    assert last_exc is not None
    raise last_exc


def parse_efemeride_date_from_post(title: str, slug: str) -> tuple[int, int] | None:
    """Devuelve (mes, dia) si el post es una efeméride diaria; si no, None."""
    t_low = (title or "").strip().lower()
    s_low = (slug or "").strip().lower()
    if "efem" not in t_low and "efem" not in s_low:
        return None
    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)", t_low)
    if not m:
        m = re.search(r"(\d{1,2})-de-([a-z]+)", s_low)
    if not m:
        return None
    day = int(m.group(1))
    month = MONTHS_ES.get(m.group(2))
    if not month or not (1 <= day <= 31):
        return None
    return month, day


def fetch_archive_index(max_pages: int = 80) -> dict[str, dict[str, Any]]:
    """Pagina /api/v1/archive (sección Efemérides + raíz) y devuelve dict indexado por 'MM-DD'."""
    efem_index: dict[str, dict[str, Any]] = {}
    seen_ids: set[Any] = set()

    for base_url in (SECTION_ARCHIVE_URL, ARCHIVE_URL):
        cursor: str | None = None
        page = 0
        while page < max_pages:
            url = base_url + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else "")
            data = _fetch_json(url, timeout=25)
            posts = data.get("posts", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            if not posts:
                break

            for p in posts:
                pid = p.get("id")
                if pid in seen_ids:
                    continue
                seen_ids.add(pid)
                title = (p.get("title") or "").strip()
                slug = (p.get("slug") or "").strip()
                dt = parse_efemeride_date_from_post(title, slug)
                if not dt:
                    continue
                month, day = dt
                key = f"{month:02d}-{day:02d}"
                # Como sort=new, la primera ocurrencia es la más reciente publicada
                if key not in efem_index:
                    efem_index[key] = {
                        "key": key,
                        "month": month,
                        "month_name": MONTH_NAMES[month],
                        "day": day,
                        "id": pid,
                        "slug": slug,
                        "title": title,
                        "subtitle": (p.get("subtitle") or p.get("description") or "").strip(),
                        "url": p.get("canonical_url") or f"{PUBLICATION_URL}/p/{slug}",
                        "post_date": (p.get("post_date") or "")[:10],
                        "cover_image": p.get("cover_image") or "",
                        "section_id": p.get("section_id"),
                    }

            cursor = data.get("nextCursor") if isinstance(data, dict) else None
            page += 1
            if not cursor:
                break
            time.sleep(0.15)

    return efem_index


def fetch_post_body(slug: str) -> dict[str, Any]:
    """Obtiene el JSON completo del post (incluye body_html)."""
    return _fetch_json(POST_API_URL.format(slug=slug), timeout=30)


def fetch_posts_bodies_parallel(
    entries: list[dict[str, Any]],
    max_workers: int = 3,
    progress_every: int = 25,
) -> tuple[dict[str, dict[str, Any]], list[tuple[str, str]]]:
    """Descarga body_html en paralelo respetando rate limits de Substack."""
    fetched: dict[str, dict[str, Any]] = {}
    errors: list[tuple[str, str]] = []
    total = len(entries)
    if total == 0:
        return fetched, errors

    def _one(entry: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        key = entry["key"]
        post = fetch_post_body(entry["slug"])
        time.sleep(0.08)
        return key, post

    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {pool.submit(_one, e): e["key"] for e in entries}
        for fut in concurrent.futures.as_completed(futs):
            key = futs[fut]
            done += 1
            try:
                k, post = fut.result()
                fetched[k] = post
            except Exception as exc:
                errors.append((key, str(exc)))
            if done % progress_every == 0 or done == total:
                print(f"  [sync] Progreso posts: {done}/{total} (errores: {len(errors)})", flush=True)

    return fetched, errors


def fetch_rss_efemerides() -> dict[str, dict[str, Any]]:
    """Fallback público: obtiene los últimos posts desde RSS (sección Efemérides + raíz)."""
    ns = {"content": "http://purl.org/rss/1.0/modules/content/"}
    found: dict[str, dict[str, Any]] = {}
    errors: list[tuple[str, Exception]] = []
    succeeded = 0

    for feed_url in (SECTION_RSS_FEED_URL, RSS_FEED_URL):
        try:
            req = urllib.request.Request(
                feed_url,
                headers={
                    "User-Agent": "FeedFetcher-CalendarioEfemerides/1.0 (+https://culiojortazar.substack.com)",
                    "Accept": "application/rss+xml, application/xml, text/xml, */*",
                },
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            succeeded += 1
        except Exception as exc:
            print(f"  [warn] Falló RSS {feed_url}: {exc}", flush=True)
            errors.append((feed_url, exc))
            continue

        for item in root.findall("./channel/item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()
            body_html = item.findtext("content:encoded", namespaces=ns) or ""

            slug = ""
            m = re.search(r"/p/([^/?#]+)", link)
            if m:
                slug = m.group(1).strip()

            dt = parse_efemeride_date_from_post(title, slug)
            if not dt:
                continue
            month, day = dt
            key = f"{month:02d}-{day:02d}"
            if key in found:
                continue

            post_date = ""
            if pub_raw:
                try:
                    pdt = email.utils.parsedate_to_datetime(pub_raw)
                    post_date = pdt.astimezone(timezone.utc).strftime("%Y-%m-%d")
                except Exception:
                    post_date = ""

            cover = ""
            enc = item.find("enclosure")
            if enc is not None and enc.attrib.get("url"):
                cover = enc.attrib["url"]

            found[key] = {
                "key": key,
                "month": month,
                "month_name": MONTH_NAMES[month],
                "day": day,
                "slug": slug,
                "title": title,
                "subtitle": desc,
                "url": link or f"{PUBLICATION_URL}/p/{slug}",
                "post_date": post_date,
                "cover_image": cover,
                "body_html": body_html,
            }

    if succeeded == 0 and errors:
        raise errors[-1][1]

    return found


def _split_leading_emoji(heading_text: str) -> tuple[str, str]:
    """Separa el emoji inicial (incluyendo banderas regionales y ZWJ) del título."""
    text = re.sub(r"\s+", " ", heading_text).strip()
    if not text:
        return "", ""
    # Banderas (pares de regional indicators) o emojis generales + ZWJ
    emoji_atom = (
        r"(?:[\U0001F1E6-\U0001F1FF]{2}"
        r"|[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF]"
        r"(?:\uFE0F|\u200D[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F])*)"
    )
    m = re.match(rf"^({emoji_atom}(?:\s+{emoji_atom})*)\s*(.+)$", text)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", text


def _detect_geo_divider(title_text: str) -> str | None:
    """Detecta si un encabezado vacío actúa como separador geográfico."""
    clean = _strip_accents(title_text).lower()
    clean = re.sub(r"[^a-z\s]", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    return GEO_HEADING_MAP.get(clean)


def _extract_image_info(img_tag: Tag) -> str | None:
    src = (img_tag.get("src") or "").strip()
    width: int | None = None
    height: int | None = None

    raw_attrs = img_tag.get("data-attrs")
    if raw_attrs:
        try:
            attrs = json.loads(raw_attrs)
            if isinstance(attrs, dict):
                if attrs.get("src"):
                    src = str(attrs["src"]).strip()
                w = attrs.get("width")
                h = attrs.get("height")
                if isinstance(w, (int, float)):
                    width = int(w)
                if isinstance(h, (int, float)):
                    height = int(h)
        except Exception:
            pass

    if not src or src.startswith("data:"):
        return None

    low = src.lower()
    if any(pat in low for pat in NON_EFEM_IMAGE_PATTERNS):
        return None
    if width is not None and height is not None and (width < 100 or height < 100):
        return None

    # Limpiar wrapper substackcdn para conservar la URL canónica S3
    if "substackcdn.com/image/fetch/" in src and "https%3A%2F%2F" in src:
        idx = src.find("https%3A%2F%2F")
        decoded = urllib.parse.unquote(src[idx:])
        if decoded.startswith("https://"):
            src = decoded
    elif "substackcdn.com/image/fetch/" in src and "/https://" in src:
        idx = src.find("/https://") + 1
        src = src[idx:]

    return src


def _is_ignored_container(el: Tag) -> bool:
    classes = " ".join(el.get("class") or []).lower()
    if any(c in classes for c in IGNORED_CONTAINER_CLASSES):
        return True
    return False


def _is_boilerplate_text(text: str) -> bool:
    low = text.strip().lower()
    if not low:
        return True
    if any(b in low for b in BOILERPLATE_SUBSTRINGS):
        return True
    # Descartar líneas que son solo separadores gráficos
    if re.fullmatch(r"[\s\-—–_=*·•.~]+", low):
        return True
    return False


def parse_substack_body(body_html: str) -> list[dict[str, Any]]:
    """
    Parsea body_html dividiendo por h1/h2/h3 y extrae TODAS las efemérides
    (con y sin imagen). Absorbe divisores geográficos vacíos como geo_hint.
    """
    soup = BeautifulSoup(body_html or "", "html.parser")
    raw_sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for el in soup.children:
        if not isinstance(el, Tag):
            continue

        if el.name in ("h1", "h2", "h3"):
            heading_text = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
            if not heading_text:
                continue
            if _is_boilerplate_text(heading_text):
                if current is not None:
                    raw_sections.append(current)
                    current = None
                continue
            if current is not None:
                raw_sections.append(current)
            emoji, title = _split_leading_emoji(heading_text)
            current = {
                "emoji": emoji,
                "title": title,
                "paragraphs": [],
                "images": [],
            }
            continue

        if current is None:
            continue

        if _is_ignored_container(el):
            continue

        for img in el.find_all("img"):
            u = _extract_image_info(img)
            if u and u not in current["images"]:
                current["images"].append(u)

        if el.name in ("p", "blockquote", "ul", "ol"):
            txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
            if txt and not _is_boilerplate_text(txt):
                current["paragraphs"].append(txt)

    if current is not None:
        raw_sections.append(current)

    items: list[dict[str, Any]] = []
    active_geo_hint: str | None = None
    order = 0

    for sec in raw_sections:
        title = sec["title"].strip()
        paras = sec["paragraphs"]
        imgs = sec["images"]

        # Absorber encabezados puramente divisores de sección geográfica
        if not paras and not imgs:
            geo = _detect_geo_divider(title)
            if geo:
                active_geo_hint = geo
            continue

        # Descartar encabezados de cierre o suscripción sin contenido relevante
        if _is_boilerplate_text(title):
            continue

        # Si por alguna razón un título es exactamente una sección geográfica
        # con solo una nota introductoria mínima, ignorar
        if _detect_geo_divider(title) and len(" ".join(paras)) < 60 and not imgs:
            active_geo_hint = _detect_geo_divider(title)
            continue

        order += 1
        items.append(
            {
                "order": order,
                "emoji": sec["emoji"],
                "title": title,
                "paragraphs": paras,
                "images": imgs[:4],
                "geo_hint": active_geo_hint,
            }
        )

    return items
