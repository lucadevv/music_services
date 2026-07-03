# API Documentation - YouTube Music Service

Referencia completa de endpoints del servicio FastAPI `music_services`.

## Base URL

```
http://localhost:8000/api/v1
```

Documentación interactiva:

- Swagger UI: `/docs`
- ReDoc: `/redoc`
- OpenAPI JSON: `/openapi.json`
- OpenAPI YAML: `/openapi.yaml`

---

## Autenticación

El servicio expone dos esquemas de autenticación, asignados por prefijo:

| Prefijo | Header | Quién lo usa |
|---|---|---|
| `/api/v1/music/*` | `Authorization: Bearer <api_key>` | Clientes finales (apps, backends de terceros) |
| `/api/v1/admin/*` | `X-Admin-Key: <ADMIN_SECRET_KEY>` | Solo administradores del servicio |

> Los endpoints admin **NO** aceptan Bearer; los endpoints music **NO** aceptan `X-Admin-Key`. La separación es estricta y se enforce vía middleware + dependencias.

Endpoints públicos (sin auth): `GET /`, `GET /health`, `/docs`, `/openapi.json`, `/openapi.yaml`.

```bash
# Ejemplo música
curl -H "Authorization: Bearer sk_live_xxx" \
  "http://localhost:8000/api/v1/music/search/?q=eminem"

# Ejemplo admin
curl -H "X-Admin-Key: mi-clave-super-secreta" \
  "http://localhost:8000/api/v1/admin/auth/status"
```

---

## Endpoints overview

| Dominio | Prefijo | Auth |
|---|---|---|
| Search | `/api/v1/music/search` | Bearer |
| Browse | `/api/v1/music/browse` | Bearer |
| Explore | `/api/v1/music/explore` | Bearer |
| Playlists | `/api/v1/music/playlists` | Bearer |
| Watch | `/api/v1/music/watch` | Bearer |
| Stream | `/api/v1/music/stream` | Bearer |
| yt-dlp genérico | `/api/v1/music/ytdlp` | Bearer |
| API Keys | `/api/v1/admin/api-keys` | X-Admin-Key |
| Auth (browser accounts) | `/api/v1/admin/auth` | X-Admin-Key |
| Stats | `/api/v1/admin/stats` | X-Admin-Key |
| Cache | `/api/v1/admin/cache` | X-Admin-Key |

---

# General

### GET /

Información del servicio. **Público.**

**Response:** `200 OK`
```json
{
  "status": "online",
  "service": "YouTube Music Service",
  "version": "1.0.0",
  "auth": "browser",
  "docs": "/docs",
  "api": "/api/v1"
}
```

### GET /health

Health check para Docker / monitoreo. **Público.**

**Response:** `200 OK`
```json
{ "status": "healthy", "authenticated": true }
```

---

# Music — Search

Prefijo: `/api/v1/music/search` — Auth: Bearer.

### GET /api/v1/music/search/

Busca contenido musical (wraps `ytmusicapi.search`).

**Query params:**

| Name | Type | Required | Description |
|---|---|---|---|
| `q` | string | sí | Query de búsqueda |
| `filter` | string | no | `songs`, `videos`, `albums`, `artists`, `playlists` |
| `scope` | string | no | `library`, `uploads` |
| `limit` | int | no | Máx YTM (default 10, max 50) |
| `start_index` | int | no | Offset legacy |
| `page` | int | no | Página 1-indexed (default 1) |
| `page_size` | int | no | Items por página (default 10, max 50) |
| `ignore_spelling` | bool | no | Default false |
| `include_stream_urls` | bool | no | Enriquecer songs/videos con `stream_url` (default true) |

**Response 200:**
```json
{
  "items": [
    {
      "videoId": "rMbATaj7Il8",
      "title": "Song Title",
      "artists": [{"name": "Artist"}],
      "album": {"name": "Album"},
      "duration": 225,
      "duration_text": "3:45",
      "thumbnail": "https://...",
      "stream_url": "https://...googlevideo.com/...itag=140..."
    }
  ],
  "pagination": {
    "total_results": 42,
    "total_pages": 5,
    "page": 1,
    "page_size": 10,
    "start_index": 0,
    "end_index": 10,
    "has_next": true,
    "has_prev": false
  },
  "query": "eminem"
}
```

**Errores:** 401 (auth), 422 (`VALIDATION_ERROR`), 429, 502, 500.

### GET /api/v1/music/search/suggestions

Sugerencias de autocompletado (`get_search_suggestions`).

**Query params:**

| Name | Type | Required | Description |
|---|---|---|---|
| `q` | string | sí | Query parcial |
| `detailed` | bool | no | `true` devuelve dicts ytmusicapi (con `text`, `runs`, `feedbackToken`...). Default false. |

**Response 200 (plano):**
```json
{ "suggestions": ["cumbia peruana", "cumbia colombiana"] }
```

**Response 200 (detailed):** lista de objetos con `text`, `runs`, `fromHistory`, `feedbackToken`.

**Errores:** 401, 422, 502.

> El antiguo `DELETE /search/suggestions` no existe en este código.

---

# Music — Browse

Prefijo: `/api/v1/music/browse` — Auth: Bearer.

### GET /api/v1/music/browse/home

Página principal de YouTube Music con paginación.

**Query params:** `limit` (1-50, def 20), `page` (def 1), `page_size` (def 10, max 50), `include_stream_urls` (def true).

**Response 200:** `HomeResponse` (`extra="allow"`) — incluye `items`/`contents` con secciones, enriquecidas con `stream_url` cuando hay `videoId`.

**Errores:** 401, 422, 429, 502, 500.

### GET /api/v1/music/browse/artist/{channel_id}

Información completa de un artista.

**Path:** `channel_id` (string, ej. `UC...`).
**Query:** `include_stream_urls` (def true).

**Response 200:** `ArtistResponse`. Notable:

```json
{
  "name": "Tame Impala",
  "channelId": "UC...",
  "subscribers": "5.6M",
  "thumbnail": "https://...",
  "songs": { "results": [{"videoId": "...", "stream_url": "..."}] },
  "albums": { "results": [...] },
  "singles": { "results": [...] },
  "videos": { "results": [...] },
  "related": {
    "browseId": null,
    "results": [
      { "title": "Pond", "browseId": "UC...", "subscribers": "326M", "thumbnails": [...] }
    ]
  }
}
```

> **Nuevo shape de `related`:** ytmusicapi 2025+ devuelve `related` como dict `{browseId, results: [...]}` en vez de lista plana. El schema (`app/schemas/browse.py:34`) refleja esto.

**Errores:** 401, 422, 502, 500.

### GET /api/v1/music/browse/artist/{channel_id}/albums

Todos los álbumes de un artista.

**Path:** `channel_id`.
**Query:** `params` (string, paginación opcional).

**Response 200:**
```json
{
  "results": [
    {"title": "Currents", "year": "2015", "browseId": "MPREb_...", "thumbnail": "..."}
  ],
  "browseId": "...",
  "params": "..."
}
```

### GET /api/v1/music/browse/album/{album_id}

Álbum completo con tracks paginados.

**Path:** `album_id` (ej. `MPREb...`).
**Query:** `page` (def 1), `page_size` (def 10, max 50), `include_stream_urls` (def true).

**Response 200:** `AlbumResponse` con `items`/`tracks`, `pagination`, etc. Cada track incluye `videoId`, `title`, `duration`, `stream_url`, `thumbnail`.

### GET /api/v1/music/browse/album/{album_id}/browse-id

Convierte `album_id` a `browseId` (fallback a `get_album` si ytmusicapi devuelve None).

**Response 200:** `{ "browseId": "MPREb_..." }`
**404:** álbum no encontrado.

### GET /api/v1/music/browse/song/{video_id}

Metadata de canción (normalizada del player de YouTube).

**Path:** `video_id` (11 chars).
**Query:** `signature_timestamp` (int, opcional).

**Response 200:** `SongResponse`:
```json
{
  "videoId": "rMbATaj7Il8",
  "title": "Song Title",
  "artists": [{"name": "Artist"}],
  "album": {"name": "Album"},
  "duration": 225,
  "thumbnail": "https://...",
  "stream_url": "https://..."
}
```

**Errores:** 502 (`EXTERNAL_SERVICE_ERROR`) si YouTube responde algo inesperado o el video no se puede normalizar.

### GET /api/v1/music/browse/song/{video_id}/related

Canciones relacionadas con paginación.

**Query:** `page`, `page_size`, `include_stream_urls`.

**Response 200:**
```json
{
  "items": [
    {"videoId": "...", "title": "...", "stream_url": "...", "thumbnail": "..."}
  ],
  "pagination": { "page": 1, "page_size": 10, "total_pages": 5, "has_next": true, "has_prev": false }
}
```

### GET /api/v1/music/browse/lyrics/{browse_id}

Letras por browse ID (tipo `MPLY...`).

**Path:** `browse_id`.

**Response 200 — con letras:**
```json
{
  "lyrics": "Texto de la letra...\n...",
  "source": "Source: musixmatch",
  "hasTimestamps": false,
  "available": true
}
```

**Response 200 — sin letras (graceful):**
```json
{
  "lyrics": null,
  "source": null,
  "hasTimestamps": null,
  "available": false,
  "message": "Esta canción no tiene letras disponibles."
}
```

> **Cambio de comportamiento:** antes este caso devolvía 502. Ahora siempre 200 con el shape de arriba. El schema `LyricsResponse` usa `extra="allow"` para permitir `available`/`message`.

**Errores:** 401, 422, 502 (sólo si YouTube falla de verdad), 500.

### GET /api/v1/music/browse/lyrics-by-video/{video_id}

Letras por video ID directamente (sin pasar por browseId).

**Path:** `video_id` (ej. `dQw4w9WgXcQ`).

**Response:** mismo shape que `/lyrics/{browse_id}` — incluye el caso sin letras (200 con `available: false`).

---

# Music — Explore

Prefijo: `/api/v1/music/explore` — Auth: Bearer.

### GET /api/v1/music/explore/

Contenido completo de exploración (moods + home + charts).

**Query:** `include_stream_urls` (def true), `limit` (1-50, def 10), `start_index` (def 0), `prefetch_count` (def 10, -1=todas).

**Response 200:**
```json
{
  "moods_genres": [{"title": "Cumbia", "params": "ggMPOg1uX3hRRFdlaEhHU09k"}],
  "home": [...],
  "charts": {
    "top_songs": [{"videoId": "...", "title": "...", "stream_url": "..."}],
    "trending": [...],
    "pagination": {"limit": 10, "start_index": 0, "prefetch_count": 10},
    "stream_urls_prefetched": 10,
    "stream_urls_total": 10
  },
  "info": { "usage": "...", "charts_usage": "..." }
}
```

### GET /api/v1/music/explore/moods

Categorías de moods/géneros agrupadas por sección.

**Response 200:**
```json
{
  "categories": {
    "For you": [{"params": "...", "title": "1980s"}],
    "Genres": [{"params": "...", "title": "Cumbia"}],
    "Moods & moments": [{"params": "...", "title": "Chill"}]
  },
  "structure": "Las categorías están organizadas en secciones..."
}
```

### GET /api/v1/music/explore/moods/{params}

Playlists de una categoría.

**Path:** `params` (string codificado, ej. `ggMPOg1uX3hRRFdlaEhHU09k`).
**Query:** `page`, `page_size`.

**Response 200:**
```json
{
  "items": [{"title": "Cumbia Mix", "playlistId": "PL..."}],
  "pagination": { "page": 1, "page_size": 10, "total_pages": 1, "has_next": false, "has_prev": false }
}
```

**404:** params inválidos. **502:** YouTube error.

### GET /api/v1/music/explore/charts

Charts globales o por país.

**Query:** `country` (ISO 3166-1 alpha-2, opcional), `page`, `page_size`, `include_stream_urls`.

**Response 200:**
```json
{
  "charts": [{"videoId": "...", "title": "Top Song", "stream_url": "..."}],
  "trending": [...],
  "country": "global",
  "pagination": {...}
}
```

---

# Music — Playlists

Prefijo: `/api/v1/music/playlists` — Auth: Bearer.

### GET /api/v1/music/playlists/{playlist_id}

Información completa de una playlist pública. **No hay listing root sin ID.**

**Path:** `playlist_id` (acepta `PL...` o `browseId` con prefijo `VL`).
**Query:** `limit` (1-5000, def 100), `start_index`, `page`, `page_size`, `related` (bool), `suggestions_limit` (0-50), `include_stream_urls` (def true), `prefetch_count` (def 10, -1=todas).

**Response 200:** `PlaylistResponse` con `items`, `pagination`, opcionalmente `stream_urls_prefetched`/`stream_urls_total`.

```json
{
  "playlistId": "PL...",
  "title": "Mi Playlist",
  "trackCount": 50,
  "items": [
    {"videoId": "...", "title": "...", "stream_url": "...", "thumbnail": "..."}
  ],
  "pagination": {...},
  "streamUrlsPrefetched": 10,
  "streamUrlsTotal": 50
}
```

---

# Music — Watch

Prefijo: `/api/v1/music/watch` — Auth: Bearer.

### GET /api/v1/music/watch/

Playlist de reproducción (radio / shuffle / next songs).

**Query:**

| Name | Type | Description |
|---|---|---|
| `video_id` | string | Video inicial (al menos uno entre `video_id`/`playlist_id` requerido) |
| `playlist_id` | string | Playlist ID |
| `limit` | int | 1-100, def 25 |
| `start_index` | int | def 0 |
| `page` | int | def 1 |
| `page_size` | int | def 10 (max 50) |
| `radio` | bool | def false |
| `shuffle` | bool | def false (requiere `playlist_id`) |
| `include_stream_urls` | bool | def true |
| `prefetch_count` | int | def 10 (-1=todas) |

**Response 200:** `WatchPlaylistResponse` con `items`, `pagination`, etc.

**Errores:** 400 (sin `video_id` ni `playlist_id`, o `shuffle=true` sin `playlist_id`), 401, 502.

---

# Music — Stream

Prefijo: `/api/v1/music/stream` — Auth: Bearer.

> **Importante — formato del stream:** la URL devuelta es **audio-only m4a, ~129 kbps (itag 140, mime `audio/mp4`)**. No es video+audio combinado. YouTube firma la URL con expiración (~5h); el servicio cachea por 5h con margen de 15min y refetch automático en respuesta 403. Internamente usa los player clients `ios_music` y `tv_embedded` (no requieren PO Token).

### GET /api/v1/music/stream/{video_id}

URL directa de stream.

**Path:** `video_id`.
**Query:** `bypass_cache` (bool, def false).

**Response 200:** `StreamUrlResponse`
```json
{
  "streamUrl": "https://...googlevideo.com/...itag=140&mime=audio%2Fmp4...",
  "title": "Radiohead - Creep",
  "artist": "Radiohead",
  "duration": 237,
  "thumbnail": "https://...",
  "fromCache": false
}
```

**Errores:** 401, 422 (`video_id` inválido), 429, 502, 500.

### GET /api/v1/music/stream/batch

URLs de stream para múltiples videos en una request.

**Query:**

| Name | Type | Description |
|---|---|---|
| `ids` | string | **Comma-separated** video IDs (máx 50). El parámetro real se llama `ids` (alias), no `video_ids`. |
| `bypass_cache` | bool | Default false |

**Ejemplo:** `GET /api/v1/music/stream/batch?ids=rMbATaj7Il8,dQw4w9WgXcQ`

**Response 200:** `StreamBatchResponse`
```json
{
  "results": [
    {
      "videoId": "rMbATaj7Il8",
      "url": "https://...itag=140...",
      "title": "Song",
      "artist": "Artist",
      "duration": 225,
      "thumbnail": "...",
      "cached": true,
      "error": null
    }
  ],
  "summary": { "total": 2, "cached": 1, "fetched": 1, "failed": 0 }
}
```

**Errores:** 400 (lista vacía o > 50), 401, 502.

### GET /api/v1/music/stream/proxy/{video_id}

Proxy de audio (StreamingResponse, evita CORS). Sirve el m4a directamente con re-fetch automático en 403.

**Path:** `video_id`.

**Response 200:** `audio/mpeg` (chunks de 8 KiB), headers `Accept-Ranges: bytes`, `Cache-Control: public, max-age=14400`.

**Errores:** 401, 404 (no se pudo obtener URL), 500/502 (upstream fallido tras retry).

---

# Music — yt-dlp genérico

Prefijo: `/api/v1/music/ytdlp` — Auth: Bearer.

Extracción genérica para casi cualquier URL soportada por yt-dlp (TikTok, IG, Twitter, Vimeo, etc.).

### GET /api/v1/music/ytdlp/extract

**Query:** `url` (string, requerido).

### POST /api/v1/music/ytdlp/extract

**Body:**
```json
{ "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ" }
```

**Response 200 (ambos):** `YtdlpResponse`
```json
{
  "id": "dQw4w9WgXcQ",
  "title": "Rick Astley - Never Gonna Give You Up",
  "description": "...",
  "duration": 213,
  "uploader": "Rick Astley",
  "uploaderUrl": "https://...",
  "thumbnail": "https://...",
  "webpageUrl": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  "formats": [
    { "formatId": "140", "ext": "m4a", "acodec": "mp4a.40.2", "vcodec": "none", "url": "https://...", "filesize": 3500000 }
  ],
  "bestAudioUrl": "https://...",
  "bestVideoUrl": "https://..."
}
```

**Errores:** 401, 422, 502, 500.

---

# Admin — API Keys

Prefijo: `/api/v1/admin/api-keys` — Auth: `X-Admin-Key`.

### POST /api/v1/admin/api-keys/

Crea una API key nueva.

**Body:**
```json
{ "title": "Mobile App", "description": "App móvil iOS" }
```

**Response 200:** `APIKeyResponse`
```json
{
  "key_id": "abc123",
  "api_key": "sk_live_xyz...",
  "title": "Mobile App",
  "description": "App móvil iOS",
  "enabled": true,
  "created_at": "2026-04-14T10:00:00Z",
  "last_used": null,
  "is_admin": false
}
```

> La key completa **solo se devuelve al crearla**. En `GET /api-keys/` aparece truncada.

**Errores:** 403 (admin key inválida).

### GET /api/v1/admin/api-keys/

Lista todas las keys (truncadas).

**Response 200:**
```json
{
  "total": 3,
  "keys": [
    { "key_id": "...", "api_key": "sk_live_xxxxxxxxxxxxxxx...", "title": "...", "enabled": true, "is_admin": false, "created_at": "...", "last_used": "..." }
  ]
}
```

### GET /api/v1/admin/api-keys/{key_id}

Detalle (con la key completa).

**404:** key no encontrada. **403:** admin key inválida.

### PATCH /api/v1/admin/api-keys/{key_id}

Actualiza `title`, `description`, `enabled`. Sólo los campos enviados se modifican.

**Body:**
```json
{ "enabled": false }
```

**Errores:** 404, 403.

### DELETE /api/v1/admin/api-keys/{key_id}

Elimina una key. **No** se pueden eliminar keys admin.

**Response 200:** `{ "success": true, "message": "API key deleted" }`
**Errores:** 400 (admin key), 404, 403.

---

# Admin — Auth (browser accounts + API keys mirror)

Prefijo: `/api/v1/admin/auth` — Auth: `X-Admin-Key`.

> Este sub-router también expone gestión de API keys bajo `/auth/api-keys/*` con la misma semántica que `/admin/api-keys/*` (usado por el frontend admin original). Documentamos sólo los endpoints específicos de browser accounts y status.

### POST /api/v1/admin/auth/browser/from-headers

Agrega una cuenta browser pasando los headers crudos (después de copiarlos desde DevTools en `music.youtube.com`).

**Query:** `name` (opcional, default `cuenta_<timestamp>`).
**Body (raw dict):** todos los headers del request, como JSON.
```json
{
  "Authorization": "SAPISIDHASH ...",
  "User-Agent": "Mozilla/5.0 ...",
  "X-Goog-AuthUser": "0",
  "x-origin": "https://music.youtube.com",
  "Cookie": "VISITOR_INFO1_LIVE=...; SID=...; SAPISID=..."
}
```

**Response 200:**
```json
{ "success": true, "account_name": "cuenta_1", "message": "Cuenta agregada exitosamente" }
```

**Errores:** 400 (headers inválidos), 403 (admin).

### GET /api/v1/admin/auth/browser

Lista cuentas y su estado.

**Response 200:** `BrowserListResponse`
```json
{
  "total": 2,
  "available": 1,
  "accounts": [
    {
      "name": "cuenta_1",
      "available": true,
      "error_count": 0,
      "rate_limited_until": null,
      "last_used": 1734567890.0,
      "invalid": false,
      "invalid_reason": null
    },
    {
      "name": "cuenta_2",
      "available": false,
      "error_count": 5,
      "rate_limited_until": 1734568200.0,
      "last_used": 1734567880.0,
      "invalid": true,
      "invalid_reason": "cookies expired"
    }
  ]
}
```

### DELETE /api/v1/admin/auth/browser/{account_name}

Elimina una cuenta.

**Response 200:** `{ "success": true, "message": "Cuenta eliminada" }`
**404:** no encontrada.

### POST /api/v1/admin/auth/browser/{account_name}/reactivate

Limpia los flags `invalid`/`invalid_reason`/`error_count` y resetea el rate-limit interno. Se usa después de actualizar el JSON con cookies frescas. **Nunca expone el contenido de los headers.**

**Response 200:**
```json
{ "success": true, "account_name": "cuenta_1", "message": "Cuenta reactivada" }
```
**404:** cuenta no existe.

### POST /api/v1/admin/auth/browser/test

Prueba la autenticación contra YTM (llama `get_search_suggestions("test")`).

**Response 200:** `BrowserTestResponse`
```json
{ "success": true, "message": "Autenticación exitosa", "account_used": "cuenta_1" }
```

### GET /api/v1/admin/auth/status

Estado global de auth.

**Response 200:** `AuthStatusResponse`
```json
{
  "authenticated": true,
  "method": "browser",
  "total_accounts": 2,
  "available_accounts": 1,
  "accounts": [ /* BrowserAccountInfo[] */ ]
}
```

### API keys bajo /auth (mirror)

Estos paths existen y tienen el mismo contrato que `/admin/api-keys/*`:

- `POST /api/v1/admin/auth/api-keys`
- `GET  /api/v1/admin/auth/api-keys`
- `GET  /api/v1/admin/auth/api-keys/{key_id}`
- `PATCH /api/v1/admin/auth/api-keys/{key_id}`
- `DELETE /api/v1/admin/auth/api-keys/{key_id}`

---

# Admin — Stats

Prefijo: `/api/v1/admin/stats` — Auth: `X-Admin-Key`.

### GET /api/v1/admin/stats/stats

Estadísticas del servicio. **El path tiene `stats` duplicado** (prefijo `/stats` + endpoint `/stats`).

**Response 200:** `StatsResponse`
```json
{
  "service": "YouTube Music Service",
  "version": "1.0.0",
  "rate_limiting": { "enabled": true, "limit_per_minute": 60, "limit_per_hour": 1000 },
  "caching": { "enabled": true, "size": 150 },
  "cache_manager": { "...": "..." },
  "circuit_breaker": { "youtube_stream": { "state": "CLOSED", "failure_count": 0 } },
  "performance": { "compression": true, "http_timeout": 30, "max_workers": 10 }
}
```

### GET /api/v1/admin/stats/cache-manager

Métricas detalladas del Cache Manager + load balancing entre browser accounts.

**Response 200:** dict con métricas `cache_manager` mergeadas con `browser_load_balancing`.

---

# Admin — Cache

Prefijo: `/api/v1/admin/cache` — Auth: `X-Admin-Key`.

### GET /api/v1/admin/cache/stats

Stats del cache de Redis para streams. **Response:** `CacheStatsResponse`.

### DELETE /api/v1/admin/cache/clear

Elimina todas las entradas con prefijo `music:stream`.

**Response 200:** `{ "status": "cleared", "pattern": "music:stream" }`

### GET /api/v1/admin/cache/info/{video_id}

Info de cache para un video.

**Response 200:**
```json
{
  "videoId": "rMbATaj7Il8",
  "cached": {
    "metadata": true,
    "metadata_timestamp": 1734567890,
    "metadata_value": {...},
    "stream_url": true,
    "url_timestamp": 1734567890,
    "url_value": "https://...googlevideo.com/...(truncado a 200 chars)..."
  }
}
```

### DELETE /api/v1/admin/cache/{video_id}

Elimina cache (metadata + URL) para un video.

**Response 200:**
```json
{ "videoId": "rMbATaj7Il8", "deleted": { "metadata": true, "stream_url": true } }
```

### GET /api/v1/admin/cache/status/{video_id}

Estado detallado de expiración / TTL.

**Response 200:** `StreamCacheStatusResponse`
```json
{ "videoId": "...", "is_cached": true, "cached_at": 1734567890, "has_metadata": true, "ttl_seconds": 16500 }
```

---

## Cómo funciona la autenticación con browser accounts

El servicio puede operar contra YouTube Music sin cookies (anónimo), pero rinde mucho mejor con cuentas autenticadas. Las cuentas browser son JSONs con headers que se montan en `data/browser_accounts/<name>.json`.

**Reparto de headers entre las dos librerías:**

| Cliente | Headers usados |
|---|---|
| `ytmusicapi` (búsquedas, browse, metadata) | **Todos** los headers del JSON, incluyendo `Cookie` |
| `yt-dlp` (extracción de stream URLs) | Headers **filtrados**: `Authorization` (SAPISIDHASH), `User-Agent`, `X-Goog-AuthUser`, `x-origin`, `Accept-Language`. **NO** se le pasa `Cookie` — cuando YouTube ve cookies de sesión autenticada, no expone audio-only sin PO Token. |

**Rotación automática:**

- El servicio mantiene un pool de cuentas y rota entre ellas (max 3 intentos por request).
- Estados de cuenta:
  - `available` — OK.
  - `rate_limited_until=<ts>` — cooldown 5 min automático ante 429/403.
  - `invalid=true` — permanente, requiere `POST /admin/auth/browser/{name}/reactivate` después de refrescar el JSON.

**Detección automática de errores:**

| Tipo | Triggers (substrings en el error de yt-dlp / ytmusicapi) | Acción |
|---|---|---|
| `auth_expired` | `sign in to confirm`, `login required`, `requires login`, `private video and you are not signed in`, `this video is private`, `account cookies are no longer valid` | Marca cuenta como `invalid` permanente |
| `rate_limited` | `429`, `403`, `rate limit`, `too many requests`, `forbidden`, `401`, `unauthorized` | Marca como rate-limited 5 min, rota |

**Recuperación de una cuenta inválida:**

1. Sobrescribir el archivo JSON con headers nuevos (DevTools → copy as JSON).
2. `POST /api/v1/admin/auth/browser/{name}/reactivate` con `X-Admin-Key`.

---

## Códigos de error comunes

Todos los endpoints pueden devolver respuestas de error en formato:

```json
{
  "error": true,
  "error_code": "ERROR_CODE",
  "message": "Mensaje legible",
  "details": {}
}
```

Los errores del middleware de auth tienen un shape más simple (`{"error": "...", "message": "..."}`).

| Status | Code / detail | Cuándo |
|---|---|---|
| 401 | `Missing Authorization header` | Falta `Authorization: Bearer <key>` en endpoint music |
| 401 | `Invalid API key` | Bearer no existe en DB |
| 401 | `API key disabled` | Existe pero `enabled=false` |
| 401 | `Invalid Authorization header format` | No empieza con `Bearer ` |
| 403 | `Admin key inválida.` | `X-Admin-Key` falta o incorrecto |
| 403 | `ADMIN_SECRET_KEY no configurado` | Variable de entorno faltante en server |
| 403 | `Admin access required` | Bearer key no es admin para endpoint admin-only legacy |
| 404 | varios | Recurso no encontrado |
| 422 | `VALIDATION_ERROR` | Pydantic validation falló (params, body) |
| 429 | `RATE_LIMIT_ERROR` | 60 req/min/IP por default |
| 502 | `EXTERNAL_SERVICE_ERROR` | YouTube/yt-dlp falló sin recuperación |
| 503 | `SERVICE_UNAVAILABLE` | Sin cuentas browser disponibles |
| 500 | `INTERNAL_ERROR` | Error inesperado |

---

## Rate limiting

- **Default:** 60 req/min/IP (vía `RATE_LIMIT_PER_MINUTE`), con storage en Redis para entornos distribuidos.
- Honra `X-Forwarded-For` (toma el primer IP).
- Respuesta 429 incluye header `Retry-After`.
- Se puede deshabilitar con `RATE_LIMIT_ENABLED=false`.

---

## Caching

| Tipo | TTL | Notas |
|---|---|---|
| Metadata (songs, albums, playlists) | 1-24h | Redis |
| Stream URLs (m4a) | 5h con margen 15 min | Refetch automático en 403 |
| HTTP `Cache-Control` (search) | 5 min | Set en middleware |
| HTTP `Cache-Control` (explore/charts) | 30 min | |
| HTTP `Cache-Control` (playlists/album) | 1h | |
| HTTP `Cache-Control` (stream) | sin caching HTTP | Redis maneja todo |

---

## OpenAPI

- `/openapi.json` y `/openapi.yaml` para la spec generada (incluye security schemes `BearerAuth` y `AdminKey`).
- Asignación automática por prefijo: `/admin/*` → `AdminKey`, `/music/*` → `BearerAuth`.
