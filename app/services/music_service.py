import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import current_app

ITUNES_API_BASE = 'https://itunes.apple.com'
APPLE_MUSIC_TOP_RSS = 'https://rss.applemarketingtools.com/api/v2/us/music/most-played/{limit}/songs.json'
DEFAULT_TIMEOUT = 8
_CATALOG_CACHE = {}


class MusicProviderError(RuntimeError):
    pass


def _cache_key(provider, mode, query, page, limit):
    return f'{provider}:{mode}:{query}:{page}:{limit}'


def _http_get_json(url, timeout=DEFAULT_TIMEOUT):
    request = Request(
        url,
        headers={
            'User-Agent': 'Tayno/1.0',
            'Accept': 'application/json',
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode('utf-8'))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise MusicProviderError(str(exc)) from exc


def _build_local_audio_library(static_folder):
    audio_dir = os.path.join(static_folder, 'audio')
    covers_dir = os.path.join(audio_dir, 'covers')
    tracks = []
    if not os.path.isdir(audio_dir):
        return tracks

    for filename in sorted(os.listdir(audio_dir)):
        if not filename.lower().endswith('.mp3'):
            continue
        title = os.path.splitext(filename)[0].replace('_', ' ')
        base_name = os.path.splitext(filename)[0]
        cover_url = ''
        for ext in ('jpg', 'jpeg', 'png', 'webp'):
            candidate = f'{base_name}.{ext}'
            if os.path.isfile(os.path.join(covers_dir, candidate)):
                cover_url = f'/static/audio/covers/{candidate}'
                break
        tracks.append(
            {
                'id': f'local:{filename}',
                'title': title,
                'artist': 'Tayno Library',
                'src': f'/static/audio/{filename}',
                'cover': cover_url,
                'duration': '',
                'kind': 'Локальный трек Tayno',
                'provider': 'local',
                'external_id': filename,
                'source_label': 'Local library',
                'page_url': '',
            }
        )
    return tracks


def _format_duration_ms(milliseconds):
    try:
        milliseconds = int(milliseconds)
    except (TypeError, ValueError):
        return ''
    if milliseconds <= 0:
        return ''
    seconds = milliseconds // 1000
    minutes, rem = divmod(seconds, 60)
    return f'{minutes}:{rem:02d}'


def _itunes_request(path, params=None, timeout=DEFAULT_TIMEOUT):
    query = urlencode(params or {})
    url = f'{ITUNES_API_BASE}{path}'
    if query:
        url = f'{url}?{query}'
    return _http_get_json(url, timeout=timeout)


def _normalize_apple_music_track(track):
    track_id = track.get('trackId')
    page_url = (track.get('trackViewUrl') or '').strip()
    preview_url = (track.get('previewUrl') or '').strip()
    if not track_id or not (page_url or preview_url):
        return None

    artist = (track.get('artistName') or '').strip() or 'Unknown artist'
    title = (track.get('trackName') or track.get('collectionName') or '').strip() or 'Без названия'
    cover = (track.get('artworkUrl100') or track.get('artworkUrl60') or track.get('artworkUrl30') or '').strip()
    return {
        'id': f'applemusic:{track_id}',
        'title': title,
        'artist': artist,
        'src': preview_url or page_url,
        'cover': cover,
        'duration': _format_duration_ms(track.get('trackTimeMillis')),
        'kind': f'{artist} • Apple Music',
        'provider': 'applemusic',
        'external_id': str(track_id),
        'source_label': 'Apple Music',
        'page_url': page_url,
    }


def _get_cached_catalog(provider, mode, query, page, limit):
    key = _cache_key(provider, mode, query, page, limit)
    cached = _CATALOG_CACHE.get(key)
    if not cached:
        return None
    if (time.time() - cached['ts']) > current_app.config.get('MUSIC_CACHE_TTL_SECONDS', 180):
        _CATALOG_CACHE.pop(key, None)
        return None
    return cached['value']


def _set_cached_catalog(provider, mode, query, page, limit, value):
    key = _cache_key(provider, mode, query, page, limit)
    _CATALOG_CACHE[key] = {'ts': time.time(), 'value': value}
    return value


def _lookup_itunes_tracks(track_ids):
    if not track_ids:
        return []
    payload = _itunes_request('/lookup', {'id': ','.join(str(track_id) for track_id in track_ids)})
    return (payload or {}).get('results') or []


def _load_apple_music_catalog(query='', page=1, limit=24):
    mode = 'search' if query else 'top'
    cached = _get_cached_catalog('applemusic', mode, query, page, limit)
    if cached is not None:
        return cached

    if query:
        offset = max(page - 1, 0) * limit
        payload = _itunes_request(
            '/search',
            {
                'term': query,
                'entity': 'song',
                'limit': limit,
                'offset': offset,
                'country': current_app.config.get('APPLE_MUSIC_STOREFRONT', 'us').upper(),
            },
        )
        raw_tracks = (payload or {}).get('results') or []
        title = f'Поиск: {query}'
        description = 'Результаты поиска по каталогу Apple Music с preview-воспроизведением.'
    else:
        limit = min(max(limit, 1), 50)
        storefront = current_app.config.get('APPLE_MUSIC_STOREFRONT', 'us').lower()
        rss_payload = _http_get_json(
            APPLE_MUSIC_TOP_RSS.format(limit=limit).replace('/us/', f'/{storefront}/'),
            timeout=DEFAULT_TIMEOUT,
        )
        rss_results = (((rss_payload or {}).get('feed') or {}).get('results') or [])[:limit]
        track_ids = [row.get('id') for row in rss_results if row.get('id')]
        raw_tracks = _lookup_itunes_tracks(track_ids)
        title = 'Популярное сейчас'
        description = 'Популярные треки Apple Music с preview-воспроизведением прямо в Tayno.'

    tracks = []
    for row in raw_tracks:
        normalized = _normalize_apple_music_track(row or {})
        if normalized:
            tracks.append(normalized)

    value = {
        'status': 'ok',
        'provider': 'applemusic',
        'provider_label': 'Apple Music',
        'mode': mode,
        'title': title,
        'description': description,
        'query': query,
        'tracks': tracks,
        'message': '',
        'fallback': False,
    }
    return _set_cached_catalog('applemusic', mode, query, page, limit, value)


def get_music_catalog(query='', page=1, limit=24):
    provider = (current_app.config.get('MUSIC_PROVIDER') or 'applemusic').strip().lower()
    fallback_enabled = current_app.config.get('MUSIC_LOCAL_FALLBACK', True)

    if provider in {'auto', 'applemusic', 'apple', 'musickit'}:
        try:
            return _load_apple_music_catalog(query=query, page=page, limit=limit)
        except MusicProviderError as exc:
            if provider in {'applemusic', 'apple', 'musickit'} and not fallback_enabled:
                return {
                    'status': 'offline',
                    'provider': 'applemusic',
                    'provider_label': 'Apple Music',
                    'mode': 'search' if query else 'top',
                    'title': 'Музыка недоступна',
                    'description': 'Источник Apple Music сейчас не отвечает.',
                    'query': query,
                    'tracks': [],
                    'message': str(exc),
                    'fallback': False,
                }
            fallback_tracks = _build_local_audio_library(current_app.static_folder)[:limit]
            return {
                'status': 'fallback',
                'provider': 'local',
                'provider_label': 'Local library',
                'mode': 'search' if query else 'top',
                'title': 'Локальная медиатека',
                'description': 'Apple Music недоступен, поэтому показаны локальные треки Tayno.',
                'query': query,
                'tracks': fallback_tracks,
                'message': str(exc),
                'fallback': True,
            }

    local_tracks = _build_local_audio_library(current_app.static_folder)[:limit]
    return {
        'status': 'ok',
        'provider': 'local',
        'provider_label': 'Local library',
        'mode': 'search' if query else 'top',
        'title': 'Локальная медиатека',
        'description': 'Треки из локальной библиотеки Tayno.',
        'query': query,
        'tracks': local_tracks,
        'message': '',
        'fallback': False,
    }


def get_player_playlist(limit=18):
    return get_music_catalog(limit=limit).get('tracks', [])


def get_profile_music_fallback(limit=12):
    return get_music_catalog(limit=limit).get('tracks', [])


def resolve_music_stream(track_id):
    payload = _itunes_request('/lookup', {'id': track_id})
    results = (payload or {}).get('results') or []
    if not results:
        raise MusicProviderError('Apple Music track was not found')
    preview_url = (results[0].get('previewUrl') or '').strip()
    if not preview_url:
        raise MusicProviderError('Apple preview URL was not returned')
    return preview_url
