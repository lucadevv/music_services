"""Service for streaming audio with Redis caching."""
import json
import time
import random
import re
from typing import Optional, Dict, Any, List
import asyncio
import yt_dlp

# SECURITY: never log full headers/cookies — anything loaded from a browser
# account JSON (User-Agent, Cookie, Authorization, X-Goog-AuthUser, x-origin)
# is considered sensitive and must only appear inside ydl_opts, never in logs.
_ACCOUNT_HEADER_ALLOWLIST = (
    "User-Agent",
    # NOTE: NO incluir "Cookie". Con cookies de sesión autenticada de YouTube,
    # los player_clients ios_music/tv_embedded NO devuelven audio-only formats
    # (caen a format 18 combinado o "Requested format is not available"). YouTube
    # parece tratar la sesión autenticada como Premium/web y exige PO Tokens.
    # `Authorization` (SAPISIDHASH) sí es seguro y mantiene el contexto de cuenta
    # para rate-limiting sin romper la extracción de formats. ytmusicapi (search/
    # browse) usa el JSON completo del account directamente y no se ve afectado.
    "Authorization",
    "X-Goog-AuthUser",
    "x-origin",
    "Accept-Language",
)


def _load_account_headers(account_path) -> Dict[str, str]:
    """Load headers from a browser account JSON, filtered to the allowlist.

    SECURITY: the returned dict contains sensitive values (cookies, auth
    tokens). Callers MUST NOT log it. Returns {} on any IO/parse error so
    the caller can fall back to the default UA without leaking file paths.
    """
    try:
        with open(account_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return {}
        return {k: v for k, v in raw.items() if k in _ACCOUNT_HEADER_ALLOWLIST and isinstance(v, str)}
    except Exception:
        return {}

from app.services.base_service import BaseService
from app.core.config import get_settings
from app.core.cache_redis import (
    get_cached_value,
    set_cached_value,
    get_cached_timestamp,
    has_cached_key,
    get_cached_values_batch_with_ttl,
)
from app.core.circuit_breaker import youtube_stream_circuit
from app.core.exceptions import (
    CircuitBreakerError,
    RateLimitError,
    ExternalServiceError,
    ValidationError,
)


class StreamService(BaseService):
    """Service for audio streaming with Redis caching."""
    
    # TTL para diferentes tipos de datos
    METADATA_TTL = 86400  # 24 horas - metadatos no cambian
    STREAM_URL_TTL = 18000  # 5 horas - optimizado para velocidad (YouTube URLs expiran ~6h)

    # Límite dinámico de concurrencia basado en cuentas
    _extraction_semaphore = None 
    _last_account_count = 0
    
    # Retry config
    MAX_RETRIES = 3
    BASE_DELAY = 2  # segundos
    
    # Singleton instance
    _instance: Optional['StreamService'] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        super().__init__()
        self.settings = get_settings()
        self._initialized = True
    
    def _get_metadata_cache_key(self, video_id: str) -> str:
        """Generate cache key for metadata."""
        return f"music:stream:metadata:{video_id}"
    
    def _get_stream_url_cache_key(self, video_id: str) -> str:
        """Generate cache key for stream URL."""
        return f"music:stream:url:{video_id}"
    
    async def _get_cached_metadata(self, video_id: str) -> Optional[Dict[str, Any]]:
        """Get cached metadata if available and not expired (async)."""
        if not self.settings.CACHE_ENABLED:
            return None
        
        cache_key = self._get_metadata_cache_key(video_id)
        
        try:
            # Check if key exists
            if not await has_cached_key(cache_key):
                return None
            
            # Get timestamp
            timestamp = await get_cached_timestamp(cache_key)
            if timestamp > 0 and (time.time() - timestamp) < self.METADATA_TTL:
                cached_data = await get_cached_value(cache_key)
                if cached_data:
                    self.logger.info(f"✅ Cache HIT for metadata: {video_id}")
                    return cached_data
        except Exception as e:
            self.logger.warning(f"Error getting cached metadata: {e}")
        
        return None
    
    async def _get_cached_stream_url(self, video_id: str) -> Optional[str]:
        """Get cached stream URL if available. Redis TTL handles expiry automatically."""
        if not self.settings.CACHE_ENABLED:
            return None
        
        cache_key = self._get_stream_url_cache_key(video_id)
        
        try:
            cached_url = await get_cached_value(cache_key)
            if cached_url:
                self.logger.info(f"✅ Cache HIT for stream URL: {video_id}")
                return cached_url
            else:
                self.logger.debug(f"Cache MISS for stream URL: {video_id}")
        except Exception as e:
            self.logger.warning(f"Error getting cached stream URL: {e}")
        
        return None
    
    async def _cache_metadata(self, video_id: str, metadata: Dict[str, Any]) -> None:
        """Cache metadata with long TTL (async)."""
        if not self.settings.CACHE_ENABLED:
            return
        
        cache_key = self._get_metadata_cache_key(video_id)
        try:
            await set_cached_value(cache_key, metadata, self.METADATA_TTL)
            self.logger.debug(f"Cached metadata for: {video_id} (TTL: {self.METADATA_TTL}s)")
        except Exception as e:
            self.logger.warning(f"Error caching metadata: {e}")
    
    async def _cache_stream_url(self, video_id: str, stream_url: str, ttl: Optional[int] = None) -> None:
        """Cache stream URL with TTL (async).
        
        Args:
            video_id: Video ID
            stream_url: Stream URL to cache
            ttl: Custom TTL in seconds. If None, uses default STREAM_URL_TTL.
        """
        if not self.settings.CACHE_ENABLED:
            return
        
        cache_key = self._get_stream_url_cache_key(video_id)
        effective_ttl = ttl if ttl is not None else self.STREAM_URL_TTL
        
        # No cache for more than 6 hours (YouTube URLs typically expire in 6-12 hours)
        effective_ttl = min(effective_ttl, 6 * 3600)
        
        try:
            await set_cached_value(cache_key, stream_url, effective_ttl)
            self.logger.info(f"💾 Cached stream URL for: {video_id} (TTL: {effective_ttl}s)")
        except Exception as e:
            self.logger.warning(f"Error caching stream URL: {e}")

    async def _get_extraction_semaphore(self):
        """Get or create semaphore based on available accounts."""
        from app.core.browser_client import get_browser_manager
        
        manager = get_browser_manager()
        accounts = manager.get_all_accounts()
        count = len(accounts) or 1
        
        # Si el número de cuentas cambió, recrear el semáforo
        if self._extraction_semaphore is None or count != self._last_account_count:
            # Regla: 5 hilos por cuenta para máxima velocidad segura
            limit = count * 5
            self._extraction_semaphore = asyncio.Semaphore(limit)
            self._last_account_count = count
            self.logger.info(f"🔄 Concurrency limit adjusted to {limit} (based on {count} accounts)")
            
        return self._extraction_semaphore

    async def get_stream_url(self, video_id: str, bypass_cache: bool = False) -> Dict[str, Any]:
        """
        Get audio stream URL with intelligent caching.
        
        Strategy:
        1. Check cached metadata (24 hours TTL)
        2. Check cached stream URL (5 hours TTL)
        3. If both cached and valid, return immediately (0 YouTube calls)
        4. If metadata cached but stream expired, refresh only stream URL
        5. If nothing cached, fetch everything from YouTube
        
        Args:
            video_id: Video ID.
            bypass_cache: If True, ignore cache and fetch fresh URL.
        
        Returns:
            Dictionary with stream URL and metadata.
        
        Raises:
            CircuitBreakerError: If circuit breaker is open.
            RateLimitError: If rate limited by YouTube.
            ExternalServiceError: If error fetching stream.
        """
        self._log_operation("get_stream_url", video_id=video_id)
        
        # Check circuit breaker first
        if youtube_stream_circuit.is_open():
            status = youtube_stream_circuit.get_status()
            raise CircuitBreakerError(
                message="Servicio temporalmente no disponible debido a sobrecarga.",
                details={
                    "retry_after": status['remaining_time_seconds'],
                    "state": status['state'],
                    "operation": "get_stream_url"
                }
            )
        
        # Try to get from cache first (unless bypass)
        if not bypass_cache:
            cached_metadata = await self._get_cached_metadata(video_id)
            cached_stream_url = await self._get_cached_stream_url(video_id)
            
            self.logger.info(f"🔍 Cache check for {video_id}: metadata={cached_metadata is not None}, url={cached_stream_url is not None}")
            
            if cached_metadata and cached_stream_url:
                self.logger.info(f"🎯 Fully cached response for: {video_id}")
                return {
                    "streamUrl": cached_stream_url,
                    "title": cached_metadata.get("title"),
                    "artist": cached_metadata.get("artist"),
                    "duration": cached_metadata.get("duration"),
                    "thumbnail": cached_metadata.get("thumbnail"),
                    "from_cache": True
                }
            elif cached_stream_url:
                self.logger.info(f"⚡ Stream URL cached for: {video_id}")
                return {"streamUrl": cached_stream_url, "from_cache": True}
        
        self.logger.info(f"🔄 Fetching fresh stream URL for: {video_id} (bypass_cache={bypass_cache})")
        
        try:
            video_url = f"https://www.youtube.com/watch?v={video_id}"
            
            # Configuración BASE de yt-dlp para OBTENER SOLO AUDIO (audio-only).
            # NOTE: http_headers se inyectan POR-ITERACIÓN del loop de rotación
            # con los headers de la cuenta elegida (ver abajo). Nunca mutar este
            # dict — cloná con dict(ydl_opts_base, http_headers=...) por cuenta.
            # Fallback UA (android) se usa solo si la cuenta no trae User-Agent.
            ydl_opts_base = {
                'quiet': True,
                'no_warnings': True,
                # Formato preferido: audio-only m4a/webm. El `/best` final es fallback
                # para casos raros donde solo hay combinado (formato 18).
                'format': 'bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best',
                'nocheckcertificate': True,
                'extractor_args': {
                    'youtube': {
                        # Player clients que devuelven audio-only (itag 140 m4a 129k)
                        # sin requerir PO Token ni JS runtime.
                        # IMPORTANTE: con browser cookies inyectadas como http_headers,
                        # `web_embedded` y `web` rompen con KeyError(INNERTUBE_CONTEXT).
                        # `ios_music` y `tv_embedded` son los únicos compatibles con
                        # cookies + audio-only sin PO Token (testeado 2026-04).
                        'player_client': ['ios_music', 'tv_embedded'],
                    }
                },
                'socket_timeout': 30,
                'retries': 2,
                'check_runtime': False,
                'no_color': True,
                # allow_unplayable_formats=False (default) evita aceptar formatos DRM
                # (ej: cliente `tv`) que después tirarían 403 al cliente final.
            }
            _fallback_ua = (
                'Mozilla/5.0 (X11; Linux x86_64; rv:115.0) Gecko/20100101 Firefox/115.0'
            )

            def extract_info_with_retry(opts: Dict[str, Any], attempt: int = 0) -> Dict[str, Any]:
                """Extract info with retry logic (same-account retries for transient errors).

                SECURITY: `opts` contains http_headers with cookies. Never log it.
                """
                try:
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        return ydl.extract_info(video_url, download=False)
                except Exception as e:
                    error_str = str(e).lower()

                    # Errores recuperables que merecen retry
                    recoverable = any(keyword in error_str for keyword in [
                        'timeout', 'connection', 'network', 'temporary failure',
                        'unable to extract', 'rate', '429'
                    ])

                    if recoverable and attempt < self.MAX_RETRIES:
                        delay = self.BASE_DELAY * (2 ** attempt) + random.uniform(0, 1)
                        self.logger.warning(f"Retry {attempt + 1}/{self.MAX_RETRIES} for {video_id} after {delay:.1f}s: {str(e)}")
                        time.sleep(delay)
                        return extract_info_with_retry(opts, attempt + 1)

                    self.logger.error(f"yt-dlp extraction error: {str(e)}")
                    raise

            # Use dynamic semaphore based on accounts
            semaphore = await self._get_extraction_semaphore()
            async with semaphore:
                # Rotate across browser accounts on 403/429 failures.
                # Each iteration picks a DIFFERENT best-available account;
                # failing accounts are marked rate-limited so get_best_account()
                # skips them on subsequent picks.
                from app.core.browser_client import get_browser_manager
                manager = get_browser_manager()

                MAX_ACCOUNT_ATTEMPTS = 3
                tried_accounts: set = set()
                info = None
                last_exc: Optional[Exception] = None

                for account_attempt in range(MAX_ACCOUNT_ATTEMPTS):
                    account = manager.get_best_account()

                    # If all accounts are rate-limited, stop — outer handler will
                    # surface a proper RateLimitError / 503.
                    if account is None:
                        self.logger.error(
                            f"No browser accounts available for {video_id} "
                            f"(tried {len(tried_accounts)} so far)"
                        )
                        break

                    # Avoid re-picking the same account in the same request.
                    if account.name in tried_accounts:
                        self.logger.warning(
                            f"get_best_account returned already-tried account "
                            f"{account.name}; aborting rotation for {video_id}"
                        )
                        break
                    tried_accounts.add(account.name)

                    if account_attempt > 0:
                        self.logger.info(
                            f"🔁 Rotating to account '{account.name}' "
                            f"(attempt {account_attempt + 1}/{MAX_ACCOUNT_ATTEMPTS}) for {video_id}"
                        )

                    account.total_requests += 1

                    # Build per-iteration ydl_opts with this account's headers.
                    # SECURITY: never log full headers/cookies — only account.name.
                    account_headers = await asyncio.to_thread(_load_account_headers, account.path)
                    http_headers = {'User-Agent': _fallback_ua}
                    http_headers.update(account_headers)
                    ydl_opts = dict(ydl_opts_base, http_headers=http_headers)

                    try:
                        info = await asyncio.to_thread(extract_info_with_retry, ydl_opts)
                        account.mark_success()
                        last_exc = None
                        break
                    except Exception as e:
                        last_exc = e
                        err_low = str(e).lower()

                        # 1) Invalid cookies / expired session — permanent mark.
                        is_auth_expired = any(k in err_low for k in [
                            'sign in to confirm',
                            'sign in to ',
                            'login required',
                            'requires login',
                            'private video and you are not signed in',
                            'this video is private',
                            'account cookies are no longer valid',
                        ])
                        # 2) Rate limit / auth rejected by YouTube (transient).
                        # Includes 401 from API page download — yt-dlp emits this
                        # when YouTube revokes the SAPISIDHASH/Authorization header
                        # (typically after too many requests or token age). Treating
                        # as rate-limit (5min cooldown) is correct because the cuenta
                        # se recupera sola con el tiempo, no es invalid permanente.
                        is_rl = any(k in err_low for k in [
                            '429', 'rate-limit', 'rate limit', 'rate-limited',
                            'too many requests', '403', 'forbidden',
                            'session has been rate-limited',
                            '401', 'unauthorized',
                        ])

                        if is_auth_expired:
                            # SECURITY: log only account name + short reason, never headers.
                            account.mark_invalid(reason="auth_expired")
                            self.logger.warning(
                                f"⛔ Account '{account.name}' marked INVALID "
                                f"(cookies/session expired) on {video_id}"
                            )
                            # Try next account.
                            continue
                        elif is_rl:
                            account.mark_rate_limited(duration=300)
                            self.logger.warning(
                                f"⚠️ Account '{account.name}' marked rate-limited "
                                f"(5 min) after 403/429 on {video_id}"
                            )
                            # Try next account.
                            continue
                        else:
                            # Non-auth / non-rate-limit error (network, video
                            # unavailable, etc.). Don't penalize the account —
                            # the problem isn't auth. Stop rotating.
                            self.logger.info(
                                f"Non-auth error on '{account.name}' for {video_id}: "
                                f"{type(e).__name__}"
                            )
                            break

                if info is None:
                    # Re-raise the last exception so outer handler classifies it
                    # (RateLimitError, ExternalServiceError, etc.).
                    if last_exc is not None:
                        raise last_exc
                    raise ExternalServiceError(
                        message="No hay cuentas disponibles para extraer el stream.",
                        details={"video_id": video_id, "operation": "get_stream_url"}
                    )
            
            # Buscar formato de audio
            audio_url = None
            
            self.logger.info(f"📋 Available formats: {len(info.get('formats', []))}, requested: {len(info.get('requested_formats', []))}")
            
            # Helper function to check if format is audio-only
            def is_audio_only(f):
                acodec = f.get('acodec')
                vcodec = f.get('vcodec')
                # Audio-only if: has audio codec AND no video codec
                has_audio = acodec is not None and acodec != 'none' and acodec != ''
                has_video = vcodec is not None and vcodec != 'none' and vcodec != ''
                return has_audio and not has_video
            
            # PRIMERO: Buscar en requested_formats (mejores formatos)
            requested_formats = info.get('requested_formats') or []
            for f in requested_formats:
                if is_audio_only(f):
                    audio_url = f['url']
                    self.logger.info(f"✅ Found audio in requested_formats: itag={f.get('format_id')}, ext={f.get('ext')}, acodec={f.get('acodec')}")
                    break
            
            # SEGUNDO: Si no hay en requested_formats, buscar en formats
            if not audio_url:
                formats = info.get('formats') or []
                for f in formats:
                    if is_audio_only(f):
                        audio_url = f['url']
                        self.logger.info(f"✅ Found audio in formats: itag={f.get('format_id')}, ext={f.get('ext')}")
                        break
            
            # TERCERO: Si no hay audio-only, buscar en adaptive formats
            if not audio_url:
                adaptive_formats = info.get('adaptive_formats') or []
                for f in adaptive_formats:
                    if is_audio_only(f):
                        audio_url = f['url']
                        self.logger.info(f"✅ Found audio in adaptive: itag={f.get('format_id')}, ext={f.get('ext')}")
                        break
            
            # Último recurso - usar URL directa si ninguna otra funciónó
            if not audio_url:
                if info.get('url'):
                    audio_url = info['url']
                    self.logger.warning(f"⚠️ No audio-only format found, using direct URL")
            
            if not audio_url:
                self.logger.warning(f"yt-dlp could not get stream for: {video_id}")
                raise ExternalServiceError(
                    message="No se pudo obtener el stream de audio. Verifica el ID del video.",
                    details={"video_id": video_id, "operation": "get_stream_url"}
                )
            
            youtube_stream_circuit.record_success()
            
            # thumbnail de máxima calidad: siempre usar maxresdefault.jpg
            high_res_thumbnail = f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"
            
            # Extraer el tiempo de expiración de la URL de YouTube
            # La URL contiene "expire=XXXXXXXX" - convertir a TTL
            url_expire = None
            calculated_ttl = self.STREAM_URL_TTL  # Default TTL
            if audio_url:
                expire_match = re.search(r'expire=(\d+)', audio_url)
                if expire_match:
                    url_expire = int(expire_match.group(1))
                    current_time = int(time.time())
                    calculated_ttl = max(0, url_expire - current_time)  # Ensure non-negative
                    self.logger.info(f"🔗 YouTube URL expira en {calculated_ttl} segundos (expire={url_expire}, now={current_time})")
            
            # Extraer metadatos
            metadata = {
                "title": info.get('title'),
                "artist": info.get('artist', info.get('uploader', 'Unknown Artist')),
                "duration": info.get('duration'),
                "thumbnail": high_res_thumbnail
            }
            
            # Cache both metadata and stream URL
            # Usar el TTL calculado de YouTube si está disponible (con margen de 15 min)
            await self._cache_metadata(video_id, metadata)
            # Cache URL por máximo 5 horas (o lo que falte para que expire la URL de YouTube)
            cache_ttl = min(calculated_ttl - 900, self.STREAM_URL_TTL) if url_expire else self.STREAM_URL_TTL
            # Asegurar que el TTL no sea negativo
            cache_ttl = max(60, cache_ttl)
            await self._cache_stream_url(video_id, audio_url, ttl=cache_ttl)
            
            self.logger.info(f"✅ Retrieved stream URL for: {video_id}")
            return {**metadata, "streamUrl": audio_url, "from_cache": False}
        
        except (CircuitBreakerError, RateLimitError, ExternalServiceError, ValidationError):
            raise
        
        except Exception as e:
            error_message = str(e)
            is_rate_limit = any(keyword in error_message.lower() for keyword in [
                'rate-limit', 'rate limit', 'rate-limited', 'too many requests',
                '429', 'resource_exhausted', 'session has been rate-limited'
            ])
            
            if is_rate_limit:
                youtube_stream_circuit.record_failure(error_message)
                status = youtube_stream_circuit.get_status()
                self.logger.error(f"Rate limit hit for stream: {video_id}")
                raise RateLimitError(
                    message="Límite de peticiones excedido. Intenta más tarde.",
                    details={
                        "operation": "get_stream_url",
                        "retry_after": status['remaining_time_seconds']
                    }
                )
            
            self.logger.error(f"Error getting stream for {video_id}: {error_message}")
            raise ExternalServiceError(
                message="Error obteniendo stream de audio. Intenta más tarde.",
                details={"operation": "get_stream_url", "video_id": video_id}
            )
    
    def _get_best_thumbnail(self, item: Dict[str, Any]) -> Optional[str]:
        """Extract best quality thumbnail from item."""
        thumbnails = item.get('thumbnails', [])
        video_id = item.get('videoId') or item.get('video_id')
        
        if thumbnails and isinstance(thumbnails, list):
            # Sort by resolution (width * height)
            sorted_thumbs = sorted(
                thumbnails,
                key=lambda x: (x.get('width', 0) or 0) * (x.get('height', 0) or 0),
                reverse=True
            )
            best_thumb = sorted_thumbs[0]
            
            if isinstance(best_thumb, dict) and best_thumb.get('url'):
                return self._enhance_thumbnail_url(best_thumb['url'], video_id)
            elif isinstance(best_thumb, str):
                return self._enhance_thumbnail_url(best_thumb, video_id)
        
        # Fallback: Generate thumbnail from YouTube video ID
        if video_id:
            return f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"
        
        return None
    
    def _enhance_thumbnail_url(self, url: str, video_id: Optional[str] = None) -> str:
        """Enhance thumbnail URL to get higher quality image."""
        if not url:
            return url
        
        # For Googleusercontent URLs (most common from ytmusicapi)
        if 'googleusercontent.com' in url:
            # Force high resolution for googleusercontent images
            enhanced = re.sub(r'=w\d+-h\d+', '=w800-h800', url)
            return enhanced
        
        # For i.ytimg.com URLs (YouTube video thumbnails)
        if 'i.ytimg.com' in url or 'ytimg.com' in url:
            if video_id:
                # Always force maxresdefault if we have the video ID
                return f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"
            
            # Use maxresdefault for highest quality if already a vi URL
            if '/vi/' in url:
                video_id_match = re.search(r'/vi/([^/]+)/', url)
                if video_id_match:
                    return f"https://i.ytimg.com/vi/{video_id_match.group(1)}/maxresdefault.jpg"
        
        return url
    
    async def _enrich_item_with_stream(
        self, 
        item: Dict[str, Any], 
        video_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Enrich a single item with stream_url and best thumbnail."""
        if not video_id:
            video_id = item.get('videoId') or item.get('video_id')
        
        enriched = item.copy()
        enriched['thumbnail'] = self._get_best_thumbnail(item)
        
        if video_id:
            try:
                stream_data = await self.get_stream_url(video_id)
                stream_url = stream_data.get('streamUrl')
                if stream_url:
                    enriched['stream_url'] = stream_url
                if stream_data.get('thumbnail'):
                    enriched['thumbnail'] = stream_data['thumbnail']
            except Exception:
                pass
        
        return enriched
    
    async def enrich_items_with_streams(
        self, 
        items: List[Dict[str, Any]], 
        include_stream_urls: bool = True,
        bypass_cache: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Enrich multiple items with stream URLs and best thumbnails.
        OPTIMIZED: Uses Redis MGET for batch cache checks.
        If bypass_cache=True, ignores cache and fetches fresh URLs from YouTube.
        """
        if not items:
            return []
        
        self.logger.debug(f"Enriching {len(items)} items with streams")
        
        items_with_thumbnails = [
            {**item, 'thumbnail': self._get_best_thumbnail(item)}
            for item in items
        ]
        
        if not include_stream_urls:
            return items_with_thumbnails
        
        video_ids = [
            item.get('videoId') or item.get('video_id')
            for item in items_with_thumbnails
            if item.get('videoId') or item.get('video_id')
        ]
        
        if not video_ids:
            return items_with_thumbnails
        
        # Build cache keys
        cache_keys = [self._get_stream_url_cache_key(vid) for vid in video_ids]
        self.logger.info(f"Checking cache for {len(video_ids)} video IDs")
        
        # Si bypass_cache=True, saltamos la verificación de cache
        if bypass_cache:
            uncached_video_ids = video_ids
            cached_urls = {}
            self.logger.info(f"bypass_cache=True: Fetching fresh URLs for {len(video_ids)} videos from YouTube")
        else:
            # FASE 1: Batch check cache with ONE Redis MGET call
            cached_values = await get_cached_values_batch_with_ttl(cache_keys, self.STREAM_URL_TTL)
            
            cached_urls = {}
            uncached_video_ids = []
            
            for vid, cache_key in zip(video_ids, cache_keys):
                cached_value = cached_values.get(cache_key)
                if cached_value:
                    cached_urls[vid] = cached_value
                    self.logger.debug(f"Cache HIT: {vid}")
                else:
                    uncached_video_ids.append(vid)
            
            self.logger.info(f"Cache stats: {len(cached_urls)} cached, {len(uncached_video_ids)} need fetch")
        
        # FASE 2: Fetch uncached URLs in parallel (Optimized for FULL response)
        if uncached_video_ids:
            semaphore = await self._get_extraction_semaphore()
            self.logger.info(f"🚀 Fetching {len(uncached_video_ids)} stream URLs in parallel (Concurrency: {self._last_account_count * 5})...")
            
            # Use a longer timeout for large batches to ensure we get ALL urls
            # but still safe for the client
            try:
                stream_tasks = [self._safe_get_stream_url(vid) for vid in uncached_video_ids]
                # wait for ALL tasks to complete or fail
                stream_results = await asyncio.gather(*stream_tasks, return_exceptions=True)
                
                for i, result in enumerate(stream_results):
                    vid = uncached_video_ids[i]
                    if isinstance(result, dict):
                        url = result.get('streamUrl') or result.get('stream_url')
                        if url:
                            cached_urls[vid] = url
            except Exception as e:
                self.logger.error(f"Error during parallel enrichment: {e}")
        
        # FASE 3: Combine results
        enriched_items = []
        for item in items_with_thumbnails:
            enriched_item = item.copy()
            video_id = enriched_item.get('videoId') or enriched_item.get('video_id')
            
            if video_id and video_id in cached_urls:
                enriched_item['stream_url'] = cached_urls[video_id]
                self.logger.info(f"Adding stream_url to {video_id}: {cached_urls[video_id][:50]}...")
            
            enriched_items.append(enriched_item)
        
        self.logger.info(f"Enriched {len(enriched_items)} items, {len(cached_urls)} with stream URLs")
        return enriched_items
    
    async def _safe_get_stream_url(self, video_id: str) -> Dict[str, Any]:
        """Safely get stream URL, returning empty dict on error."""
        try:
            return await self.get_stream_url(video_id)
        except Exception:
            return {}
    
    async def is_cached(self, video_id: str) -> bool:
        """
        Check if stream URL is cached for a video.
        
        Args:
            video_id: Video ID to check.
            
        Returns:
            True if cached, False otherwise.
        """
        cache_key = self._get_stream_url_cache_key(video_id)
        
        try:
            if await has_cached_key(cache_key):
                # Also check if not expired
                timestamp = await get_cached_timestamp(cache_key)
                if timestamp > 0:
                    elapsed = time.time() - timestamp
                    return elapsed < self.STREAM_URL_TTL
        except Exception:
            pass
        
        return False
    
    async def get_cache_ttl(self, video_id: str) -> int:
        """
        Get remaining TTL for cached stream URL.
        
        Args:
            video_id: Video ID to check.
            
        Returns:
            Seconds remaining in cache, or 0 if not cached.
        """
        cache_key = self._get_stream_url_cache_key(video_id)
        
        try:
            timestamp = await get_cached_timestamp(cache_key)
            if timestamp > 0:
                remaining = int(self.STREAM_URL_TTL - (time.time() - timestamp))
                return max(0, remaining)
        except Exception:
            pass
        
        return 0
