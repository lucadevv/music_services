# Swagger Reference (Endpoints + Schemas)

Referencia rápida del spec generado (`/openapi.json`).

## Source of truth

- JSON spec: `/openapi.json`
- YAML spec: `/openapi.yaml`
- Swagger UI: `/docs`
- ReDoc: `/redoc`

## Authentication model

El servicio expone dos esquemas de seguridad (asignados por prefijo en `custom_openapi`):

- **`BearerAuth`** — `Authorization: Bearer <api_key>` — se aplica a todo `/api/v1/music/*`.
- **`AdminKey`** — `X-Admin-Key: <ADMIN_SECRET_KEY>` — se aplica a todo `/api/v1/admin/*`.

Los únicos endpoints sin security son `/`, `/health`, `/docs`, `/openapi.json`, `/openapi.yaml`.

## Endpoint inventory

### General (sin auth)

- `GET /`
- `GET /health`

### Music — Search (`/api/v1/music/search`)

- `GET /api/v1/music/search/` — query **`q`** (obligatorio); respuesta con `items` + `pagination` + `query`
- `GET /api/v1/music/search/suggestions` — `q` obligatorio, `detailed` opcional

### Music — Browse (`/api/v1/music/browse`)

- `GET /api/v1/music/browse/home`
- `GET /api/v1/music/browse/artist/{channel_id}` — `related` es dict `{browseId, results[]}` (nuevo shape)
- `GET /api/v1/music/browse/artist/{channel_id}/albums`
- `GET /api/v1/music/browse/album/{album_id}`
- `GET /api/v1/music/browse/album/{album_id}/browse-id`
- `GET /api/v1/music/browse/song/{video_id}`
- `GET /api/v1/music/browse/song/{video_id}/related`
- `GET /api/v1/music/browse/lyrics/{browse_id}` — 200 OK aún sin letras (shape graceful con `available: false`)
- `GET /api/v1/music/browse/lyrics-by-video/{video_id}` — idem graceful

### Music — Explore (`/api/v1/music/explore`)

- `GET /api/v1/music/explore/`
- `GET /api/v1/music/explore/moods`
- `GET /api/v1/music/explore/moods/{params}`
- `GET /api/v1/music/explore/charts`

### Music — Playlists (`/api/v1/music/playlists`)

- `GET /api/v1/music/playlists/{playlist_id}`

### Music — Watch (`/api/v1/music/watch`)

- `GET /api/v1/music/watch/` — requiere `video_id` o `playlist_id`

### Music — Stream (`/api/v1/music/stream`)

> El `streamUrl` devuelto es audio-only m4a (~129 kbps, itag 140). Cache 5h con refetch automático en 403.

- `GET /api/v1/music/stream/{video_id}`
- `GET /api/v1/music/stream/batch?ids=<csv>` — parámetro se llama **`ids`** (alias), máx 50
- `GET /api/v1/music/stream/proxy/{video_id}` — StreamingResponse

### Music — yt-dlp (`/api/v1/music/ytdlp`)

- `GET /api/v1/music/ytdlp/extract?url=...`
- `POST /api/v1/music/ytdlp/extract` (body JSON)

### Admin — API Keys (`/api/v1/admin/api-keys`)

- `POST   /api/v1/admin/api-keys/`
- `GET    /api/v1/admin/api-keys/`
- `GET    /api/v1/admin/api-keys/{key_id}`
- `PATCH  /api/v1/admin/api-keys/{key_id}`
- `DELETE /api/v1/admin/api-keys/{key_id}`

### Admin — Auth (`/api/v1/admin/auth`)

Browser accounts:
- `POST   /api/v1/admin/auth/browser/from-headers`
- `GET    /api/v1/admin/auth/browser`
- `DELETE /api/v1/admin/auth/browser/{account_name}`
- `POST   /api/v1/admin/auth/browser/{account_name}/reactivate`
- `POST   /api/v1/admin/auth/browser/test`
- `GET    /api/v1/admin/auth/status`

API keys (mirror del sub-router api-keys):
- `POST   /api/v1/admin/auth/api-keys`
- `GET    /api/v1/admin/auth/api-keys`
- `GET    /api/v1/admin/auth/api-keys/{key_id}`
- `PATCH  /api/v1/admin/auth/api-keys/{key_id}`
- `DELETE /api/v1/admin/auth/api-keys/{key_id}`

### Admin — Stats (`/api/v1/admin/stats`)

- `GET /api/v1/admin/stats/stats` (doble `stats` intencional: prefijo + endpoint)
- `GET /api/v1/admin/stats/cache-manager`

### Admin — Cache (`/api/v1/admin/cache`)

- `GET    /api/v1/admin/cache/stats`
- `DELETE /api/v1/admin/cache/clear`
- `GET    /api/v1/admin/cache/info/{video_id}`
- `DELETE /api/v1/admin/cache/{video_id}`
- `GET    /api/v1/admin/cache/status/{video_id}`

## Schema inventory (`components.schemas`)

Principales (ver `app/schemas/`):

- `APIKeyCreate`, `APIKeyResponse`, `APIKeyUpdate`, `APIKeyListResponse`, `APIKeyVerifyResponse`
- `AlbumBrowseIdResponse`, `AlbumResponse`, `AlbumTrack`, `ArtistAlbumsResponse`, `ArtistResponse` (con `related: Dict`)
- `AuthStatusResponse`, `BrowserAccountInfo` (con `invalid`/`invalid_reason`), `BrowserAddResponse`, `BrowserListResponse`, `BrowserTestResponse`
- `BatchResultItem`, `BatchSummary`, `StreamBatchResponse`, `StreamUrlResponse` (audio-only m4a)
- `CacheClearResponse`, `CacheDeleteResponse`, `CacheInfoResponse`, `CacheStatsResponse`, `StreamCacheStatusResponse`
- `ChartsResponse`, `ChartItem`, `ExploreResponse`, `HomeResponse`
- `ErrorResponse`, `ErrorDetails`, `ErrorDetailItem`, `HTTPValidationError`, `ValidationError`
- `LyricsResponse` (con `extra="allow"`: permite `available`/`message` cuando no hay letras)
- `MoodCategoriesResponse`, `MoodCategory`, `MoodPlaylistItem`, `MoodPlaylistsPaginatedResponse`
- `PlaylistResponse`, `PlaylistTrack`, `PaginationMeta`
- `RelatedSongItem`, `RelatedSongsResponse`
- `SearchResponse` (`items` + `pagination` + `query`), `SearchSuggestionsResponse`, `SearchSuggestionsDetailedResponse`
- `SongResponse`, `StatsResponse`, `SuccessResponse`
- `WatchPlaylistResponse`, `WatchTrack`
- `YtdlpRequest`, `YtdlpResponse`, `YtdlpFormat`

## How to refresh

```bash
curl -sS http://localhost:8000/openapi.json -o openapi.json
```

Actualizá este Markdown si se agregan nuevos paths o schemas.
