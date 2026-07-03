# 🎵 YouTube Music API Service

<div align="center">

![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)
![Python](https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54)
![Docker](https://img.shields.io/badge/docker-%230db7ed.svg?style=for-the-badge&logo=docker&logoColor=white)
![Redis](https://img.shields.io/badge/redis-%23DD0031.svg?style=for-the-badge&logo=redis&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green?style=for-the-badge)

**Servicio de alto rendimiento para metadatos, búsqueda y streaming de YouTube Music.**
*Construido con FastAPI, ytmusicapi y yt-dlp.*

[Reportar Bug](https://github.com/lucadevv/music_services/issues) · [Solicitar Feature](https://github.com/lucadevv/music_services/issues)

</div>

---

## 🚀 ¿Qué hace este servicio?

Más que un wrapper: un ecosistema completo para ser el motor musical de aplicaciones modernas. Expone una interfaz estandarizada para buscar, navegar, gestionar playlists y — sobre todo — obtener **streams de audio directo** (m4a ~129 kbps) sin depender de la API oficial de YouTube.

### ✨ Características principales

- 🔍 **Búsqueda avanzada**: canciones, álbumes, artistas, playlists con paginación.
- 🎧 **Streaming audio-only**: URL directa m4a (`itag=140`) con cache de 5h y refetch automático en 403.
- 🌍 **Extracción genérica**: endpoint `ytdlp` para TikTok, Instagram, Twitter, Vimeo, etc.
- 🛡️ **Resiliencia**: Circuit Breaker, rate limiting distribuido en Redis, rotación de cuentas browser.
- ⚡ **Caché inteligente**: metadata en Redis (1–24h), stream URLs 5h con margen de 15min.
- 🔐 **Doble auth**: `Bearer` para usuarios, `X-Admin-Key` para admin — separación estricta.
- 📝 **Letras graceful**: 200 OK aún cuando la canción no tiene letras (con flag `available: false`).

---

## 🛠️ Stack técnico

| Componente | Tecnología | Rol |
| :--- | :--- | :--- |
| Framework | FastAPI | Core API & OpenAPI |
| Runtime | Python 3.11+ | |
| Streaming | yt-dlp (`ios_music` + `tv_embedded`) | Extracción audio-only m4a |
| Metadata | ytmusicapi | Interfaz con YouTube Music |
| Cache | Redis 7 | Stream URLs, metadata, rate-limit distribuido |
| DB | PostgreSQL | API keys |
| Deploy | Docker Compose | |

---

## 🔐 Seguridad y autenticación

Separación estricta por prefijo:

### 🎵 Music endpoints (`/api/v1/music/*`)
```
Authorization: Bearer <api_key>
```
Las API keys se gestionan desde `/api/v1/admin/api-keys/`.

### 🔐 Admin endpoints (`/api/v1/admin/*`)
```
X-Admin-Key: <ADMIN_SECRET_KEY>
```
Los endpoints admin **NO** aceptan Bearer. Los endpoints music **NO** aceptan `X-Admin-Key`.

---

## 📦 Instalación rápida (Docker)

```bash
git clone https://github.com/lucadevv/music_services.git
cd music_services
cp .env.example .env    # Editá con tus credenciales
docker compose up -d --build
```

Acceso:

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- OpenAPI JSON: http://localhost:8000/openapi.json

---

## 🗺️ Estructura de endpoints

### 🎵 Music (`/api/v1/music`)

| Grupo | Path | Qué hace |
|---|---|---|
| Search | `/search/`, `/search/suggestions` | Búsqueda global + autocomplete |
| Browse | `/browse/home`, `/browse/artist/{id}`, `/browse/album/{id}`, `/browse/song/{id}`, `/browse/lyrics/{browse_id}`, `/browse/lyrics-by-video/{video_id}` | Home, artistas, álbumes, canciones, letras |
| Explore | `/explore/`, `/explore/moods`, `/explore/moods/{params}`, `/explore/charts` | Charts, moods, géneros |
| Playlists | `/playlists/{playlist_id}` | Playlist completa con tracks |
| Watch | `/watch/` | Radio / shuffle / next tracks |
| Stream | `/stream/{video_id}`, `/stream/batch?ids=...`, `/stream/proxy/{video_id}` | Audio URL (m4a), batch, proxy |
| yt-dlp | `/ytdlp/extract` | Extracción genérica (TikTok, IG, etc.) |

### 🔐 Admin (`/api/v1/admin`)

| Grupo | Path | Qué hace |
|---|---|---|
| API Keys | `/api-keys/` (CRUD) | Crear, listar, actualizar, borrar keys |
| Auth | `/auth/browser/*`, `/auth/status`, `/auth/browser/test` | Gestión de cuentas browser |
| Stats | `/stats/stats`, `/stats/cache-manager` | Métricas del servicio |
| Cache | `/cache/stats`, `/cache/clear`, `/cache/info/{id}`, `/cache/{id}`, `/cache/status/{id}` | Gestión Redis |

> La referencia completa con schemas y ejemplos está en [`docs/API.md`](docs/API.md).

---

## 🎧 Notas sobre streaming

- El `streamUrl` devuelto es **audio-only m4a** (`itag=140`, `mime=audio/mp4`, ~129 kbps). **No** es video+audio combinado.
- YouTube firma la URL con expiración (~5h). El servicio cachea por 5h con margen de 15min y hace **refetch automático en 403**.
- Internamente yt-dlp usa los player clients `ios_music` y `tv_embedded` (no requieren PO Token).
- Para reproducir con headers correctos y evitar CORS, usá `/stream/proxy/{video_id}` (StreamingResponse en `audio/mpeg`).

Ejemplo:
```bash
curl -H "Authorization: Bearer sk_live_xxx" \
  "http://localhost:8000/api/v1/music/stream/rMbATaj7Il8"
```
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

---

## 🍪 Cuentas de navegador (browser accounts)

Permiten inyectar cookies de una sesión autenticada de YouTube Music. El servicio rota automáticamente entre las cuentas disponibles cuando una falla.

**Diferencia crítica entre las dos librerías que consumen esos headers:**

| Cliente | Headers usados |
|---|---|
| `ytmusicapi` (metadata, búsqueda, browse) | Todos los headers del JSON, incluyendo `Cookie` |
| `yt-dlp` (stream URLs) | Filtrados: `Authorization`, `User-Agent`, `X-Goog-AuthUser`, `x-origin`, `Accept-Language`. **NO** recibe `Cookie` — si YouTube ve cookies de sesión autenticada bloquea audio-only sin PO Token. |

**Estados de cuenta:**

- `available` — OK.
- `rate_limited_until` — cooldown automático de 5 min ante 429/403 transitorios; el pool rota.
- `invalid` — permanente, cuando las cookies están muertas (triggers: "sign in to confirm", "login required", "private video and you are not signed in", etc.).

**Reactivación después de refrescar cookies:**

```bash
curl -X POST \
  -H "X-Admin-Key: <admin_secret>" \
  http://localhost:8000/api/v1/admin/auth/browser/cuenta_1/reactivate
```

El endpoint limpia `invalid`, `invalid_reason`, `error_count` y el rate-limit interno. **Nunca expone** el contenido de los headers.

---

## 📄 Documentación

- [`docs/API.md`](docs/API.md) — referencia completa de endpoints con request/response schemas y errores.
- [`docs/SWAGGER_REFERENCE.md`](docs/SWAGGER_REFERENCE.md) — inventario de paths y schemas.
- `/docs` — Swagger UI interactiva.

---

<div align="center">
Desarrollado con ❤️ para la comunidad musical.
</div>
