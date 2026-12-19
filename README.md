# Calendario de Efemérides — El Substack de Culio Jortázar (`@culiojortazar`)

Archivo anual interactivo y autocontenido de las efemérides publicadas en [culiojortazar.substack.com](https://culiojortazar.substack.com).

## Características principales

- **HTML autocontenido portable (`calendario_efemerides.html`):** se abre con doble clic (`file://`) sin servidor. Todos los textos, años, categorías, logo y banner están embebidos (payload comprimido con `gzip + Base64` y descomprimido al instante en el navegador mediante `DecompressionStream`).
- **Imágenes bajo demanda:** las ilustraciones Claymation se cargan en *lazy loading* desde el CDN permanente de Substack (`substackcdn.com`, con fallback automático a la URL original S3) y cuentan con **Lightbox** navegable con teclado (`Esc`, `←`, `→`).
- **Calendario anual interactivo:** alterna orden `Ene → Dic` y ciclo editorial `Abr → Mar`, muestra conteos dinámicos por día según los filtros activos y marca las fechas futuras aún no publicadas como **«Próximamente»** (sin spoilers ni enlaces 404).
- **Filtros combinables:**
  - **10 áreas temáticas** (multi-selección, hasta 2 áreas por efeméride): Historia y Política, Economía/Finanzas/Empresas, Ciencia/Matemática/Medicina, Tecnología/Espacio/Industria, Deportes, Música, Cine/TV/Medios, Literatura/Arte/Filosofía, Derecho/Sociedad/Educación y Catástrofes/Crímenes/Misterios.
  - **Ámbito geográfico:** `Argentina` · `Latinoamérica` · `Mundo`.
  - **Solo con imagen**, **Orden** (editorial / cronológico / más recientes), **Vista** (editorial / compacta) y **Buscador global** en todo el año.
- **Doble estética:** modo claro editorial fiel a Substack (`#f7f5f1` / `#8C4A2F`) y modo oscuro estilo X.com (`#0f1419` / `#16181c`).
- **Enlaces profundos por hash:** compartí cualquier vista filtrada (`#fecha=12-19&areas=economia,deportes&ambito=ar&img=1`).

## Uso local y actualización manual

```bash
# Instalar dependencia (solo beautifulsoup4)
pip install -r requirements.txt

# Sincronizar con Substack y regenerar calendario_efemerides.html + dist/index.html
python3 scripts/build_calendar.py

# Reconstruir rápidamente sin descargar de Substack (ej. tras editar overrides o CSS)
python3 scripts/build_calendar.py --no-sync

# Forzar re-descarga completa de todos los posts publicados
python3 scripts/build_calendar.py --force-refresh

# Sincronizar solo vía feed RSS público (prueba de fallback)
python3 scripts/build_calendar.py --rss-only
```

## Correcciones manuales de clasificación (`data/overrides.json`)

Si alguna efeméride necesita ajustar sus áreas, ámbito o año, agregala en `data/overrides.json` dentro de `"items"` usando la clave `"MM-DD::<titulo normalizado sin tildes ni puntuacion>"`:

```json
{
  "items": {
    "12-19::la palomita de aldo pedro poy en el clasico rosarino": {
      "areas": ["deportes"],
      "ambito": "ar",
      "year_num": 1971,
      "year_label": "1971"
    }
  }
}
```

Luego ejecutá `python3 scripts/build_calendar.py --no-sync`.

## Publicación en GitHub Pages con actualización diaria automática

1. Creá un repositorio nuevo en GitHub (ej. `calendario-culiojortazar`) y subí el contenido de la carpeta `calendario_efemerides/`.
2. En **Settings → Pages**, seleccioná **Source: GitHub Actions**.
3. El workflow `.github/workflows/sync.yml` corre dos veces al día (09:30 y 18:30 ART), sincroniza automáticamente cualquier entrega nueva (vía Archive API con fallback automático a RSS `/feed`), recompila `dist/index.html` y `calendario_efemerides.html` y redespliega el sitio.
