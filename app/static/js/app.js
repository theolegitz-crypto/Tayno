window.MaxApp = (() => {
  const csrfToken = document.querySelector("meta[name='csrf-token']")?.getAttribute('content') || '';

  function fetchWithCsrf(url, options = {}) {
    const headers = options.headers || {};
    headers['X-CSRFToken'] = csrfToken;
    return fetch(url, { ...options, headers });
  }

  return {
    csrfToken,
    fetchWithCsrf,
    socket: typeof io !== 'undefined' ? io() : null,
  };
})();

function formatPlayerTime(value) {
  if (!Number.isFinite(value) || value < 0) return '0:00';
  const mins = Math.floor(value / 60);
  const secs = Math.floor(value % 60).toString().padStart(2, '0');
  return `${mins}:${secs}`;
}

function initTopPlayer() {
  const root = document.getElementById('top-player');
  const audio = document.getElementById('player-audio');
  const toggle = document.getElementById('player-toggle');
  const prev = document.getElementById('player-prev');
  const next = document.getElementById('player-next');
  const progress = document.getElementById('player-progress');
  const volume = document.getElementById('player-volume');
  const mute = document.getElementById('player-mute');
  const currentEl = document.getElementById('player-current');
  const durationEl = document.getElementById('player-duration');
  const trackEl = document.getElementById('player-track');
  const libraryToggle = document.getElementById('player-library-toggle');
  const libraryPanel = document.getElementById('player-library');
  const libraryClose = document.getElementById('player-library-close');
  const libraryList = document.getElementById('player-library-list');
  const libraryCount = document.getElementById('player-library-count');
  const playlistList = document.getElementById('player-playlist-list');
  const playlistCount = document.getElementById('player-playlist-count');
  const playlistNameInput = document.getElementById('player-playlist-name');
  const playlistCreateBtn = document.getElementById('player-playlist-create');
  const shareModal = document.getElementById('track-share-modal');
  const shareList = document.getElementById('track-share-list');
  const shareTrackName = document.getElementById('track-share-track-name');
  const shareClose = document.getElementById('track-share-close');
  const shareCancel = document.getElementById('track-share-cancel');
  const shareSend = document.getElementById('track-share-send');

  if (
    !root || !audio || !toggle || !prev || !next || !progress || !volume || !mute ||
    !currentEl || !durationEl || !trackEl || !libraryToggle || !libraryPanel || !libraryList ||
    !libraryCount || !playlistList || !playlistCount || !playlistNameInput || !playlistCreateBtn || !libraryClose ||
    !shareModal || !shareList || !shareTrackName || !shareClose || !shareCancel || !shareSend
  ) return;
  if (root.dataset.playerInitialized === '1') return;
  root.dataset.playerInitialized = '1';

  let sourcePlaylist = [];
  try {
    sourcePlaylist = JSON.parse(root.dataset.playlist || '[]');
  } catch (e) {
    sourcePlaylist = [];
  }

  const TRACK_META_KEY = 'max_track_meta';
  const USER_PLAYLISTS_KEY = 'max_user_playlists';
  const PLAYER_STATE_KEY = 'max_player_state';
  const durationCache = JSON.parse(window.localStorage.getItem(TRACK_META_KEY) || '{}');

  const readPlaylistFromRoot = () => {
    try {
      const parsed = JSON.parse(root.dataset.playlist || '[]');
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  };

  const normalizeTrack = (track, trackIndex) => ({
    id: String(track.id || track.src || `track-${trackIndex}`),
    title: track.title || `Трек ${trackIndex + 1}`,
    artist: track.artist || '',
    src: track.src,
    duration: Number(durationCache[track.src] || 0),
    durationLabel: track.duration || '',
    cover: track.cover || '',
    kind: track.kind || track.artist || track.source_label || '',
    provider: track.provider || '',
    externalId: track.external_id || track.externalId || '',
    pageUrl: track.page_url || track.pageUrl || track.src || '',
  });

  let allTracks = sourcePlaylist
    .filter((track) => track && track.src)
    .map((track, trackIndex) => normalizeTrack(track, trackIndex));

  let userPlaylists = [];
  try {
    userPlaylists = JSON.parse(window.localStorage.getItem(USER_PLAYLISTS_KEY) || '[]');
    if (!Array.isArray(userPlaylists)) userPlaylists = [];
  } catch (e) {
    userPlaylists = [];
  }

  let currentQueue = [...allTracks];
  let queueType = 'all';
  let activePlaylistId = null;
  let index = 0;
  let isSeeking = false;
  let restoredTime = 0;
  let shouldResumePlayback = false;
  const selectedTrackIds = new Set();
  let shareTargets = null;
  let shareTrack = null;
  let activePlaybackProvider = 'html5';
  let appleMusicPlaying = false;
  let appleMusicSyncTimer = null;
  let currentAppleTrack = null;
  let appleQueueReady = false;

  const appleMusicConfig = window.TaynoAppleMusic || {};
  const isAppleMusicTrack = (track) => track?.provider === 'applemusic' && Boolean(appleMusicConfig.enabled) && Boolean(track?.pageUrl);

  const storedVolume = Number(window.localStorage.getItem('max_player_volume'));
  const initialVolume = Number.isFinite(storedVolume) ? Math.min(1, Math.max(0, storedVolume)) : 0.8;
  audio.volume = initialVolume;
  volume.value = String(Math.round(initialVolume * 100));

  const escapeHtml = (value) => String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');

  const setVolumeIcon = () => {
    const icon = mute.querySelector('i');
    if (!icon) return;
    if (audio.muted || audio.volume === 0) {
      icon.className = 'fa-solid fa-volume-xmark';
      mute.setAttribute('aria-label', 'Включить звук');
      return;
    }
    if (audio.volume < 0.5) {
      icon.className = 'fa-solid fa-volume-low';
    } else {
      icon.className = 'fa-solid fa-volume-high';
    }
    mute.setAttribute('aria-label', 'Выключить звук');
  };

  const setPlayIcon = (isPlaying) => {
    const icon = toggle.querySelector('i');
    if (!icon) return;
    icon.className = isPlaying ? 'fa-solid fa-pause' : 'fa-solid fa-play';
    toggle.setAttribute('aria-label', isPlaying ? 'Пауза' : 'Воспроизвести');
  };

  const savePlayerState = () => {
    const currentTime = activePlaybackProvider === 'applemusic'
      ? 0
      : (Number.isFinite(audio.currentTime) ? audio.currentTime : 0);
    const state = {
      queueType,
      activePlaylistId,
      index,
      currentTime,
      isPlaying: activePlaybackProvider === 'applemusic' ? appleMusicPlaying : !audio.paused,
      provider: activePlaybackProvider,
      ts: Date.now(),
    };
    window.localStorage.setItem(PLAYER_STATE_KEY, JSON.stringify(state));
  };

  const saveUserPlaylists = () => {
    window.localStorage.setItem(USER_PLAYLISTS_KEY, JSON.stringify(userPlaylists));
  };

  const getDurationLabel = (src) => {
    const duration = Number(durationCache[src] || 0);
    if (duration > 0) return formatPlayerTime(duration);
    const track = allTracks.find((row) => row.src === src);
    return track?.durationLabel || '--:--';
  };

  const cssEscape = (value) => {
    if (window.CSS && typeof window.CSS.escape === 'function') {
      return window.CSS.escape(value);
    }
    return String(value).replace(/["\\]/g, '\\$&');
  };

  const setTrackDuration = (trackSrc, seconds) => {
    if (!Number.isFinite(seconds) || seconds <= 0) return;
    durationCache[trackSrc] = Math.round(seconds);
    window.localStorage.setItem(TRACK_META_KEY, JSON.stringify(durationCache));
    const row = libraryList.querySelector(`[data-track-src="${cssEscape(trackSrc)}"] .player-duration`);
    if (row) row.textContent = formatPlayerTime(seconds);
  };

  const scanTrackDuration = (track) => {
    if (isAppleMusicTrack(track)) return;
    if (!track?.src || durationCache[track.src]) return;
    const probe = new Audio();
    probe.preload = 'metadata';
    probe.src = track.src;
    probe.addEventListener('loadedmetadata', () => {
      setTrackDuration(track.src, probe.duration);
    }, { once: true });
  };

  const buildQueueFromPlaylist = (playlistId) => {
    const selected = userPlaylists.find((row) => row.id === playlistId);
    if (!selected) return [];
    return selected.trackIds
      .map((trackId) => allTracks.find((track) => track.id === trackId))
      .filter(Boolean);
  };

  const findTrackIndexBySrc = (src) => allTracks.findIndex((track) => track.src === src);

  const stopAppleMusicSync = () => {
    if (appleMusicSyncTimer) {
      window.clearInterval(appleMusicSyncTimer);
      appleMusicSyncTimer = null;
    }
  };

  const configureAppleMusic = () => {
    if (!appleMusicConfig.enabled || typeof window.MusicKit === 'undefined') {
      throw new Error('Apple Music не настроен');
    }
    if (!window.__taynoAppleMusicConfigured) {
      window.MusicKit.configure({
        developerToken: appleMusicConfig.developerToken,
        storefrontId: appleMusicConfig.storefront || 'us',
        app: {
          name: appleMusicConfig.appName || 'Tayno',
          build: appleMusicConfig.appBuild || '1.0',
        },
      });
      window.__taynoAppleMusicConfigured = true;
    }
    return window.MusicKit.getInstance();
  };

  const readApplePlayerObject = (music) => music?.player || music;

  const applyVolumeToAppleMusic = (music) => {
    const player = readApplePlayerObject(music);
    if (player && 'volume' in player) {
      player.volume = audio.muted ? 0 : audio.volume;
    }
  };

  const syncAppleMusicUi = (music) => {
    if (activePlaybackProvider !== 'applemusic') return;
    const player = readApplePlayerObject(music);
    const durationSeconds = Number(player?.currentPlaybackDuration || player?.currentMediaItem?.durationInMillis / 1000 || 0);
    const currentSeconds = Number(player?.currentPlaybackTime || 0);
    currentEl.textContent = formatPlayerTime(currentSeconds);
    durationEl.textContent = durationSeconds > 0 ? formatPlayerTime(durationSeconds) : durationEl.textContent;
    if (!isSeeking && durationSeconds > 0) {
      progress.value = String(Math.max(0, Math.min(100, Math.round((currentSeconds / durationSeconds) * 100))));
    }
  };

  const startAppleMusicSync = (music) => {
    stopAppleMusicSync();
    syncAppleMusicUi(music);
    appleMusicSyncTimer = window.setInterval(() => syncAppleMusicUi(music), 500);
  };

  const pauseAppleMusicIfNeeded = () => {
    if (activePlaybackProvider !== 'applemusic') return;
    try {
      const music = configureAppleMusic();
      if (typeof music.pause === 'function') {
        music.pause();
      }
    } catch (e) {
      // ignore
    }
    appleMusicPlaying = false;
    stopAppleMusicSync();
    currentAppleTrack = null;
    appleQueueReady = false;
  };

  const playAppleMusicTrack = async (track, autoplay = false) => {
    activePlaybackProvider = 'applemusic';
    currentAppleTrack = track;
    appleMusicPlaying = false;
    audio.pause();
    audio.removeAttribute('src');
    trackEl.textContent = track.title;
    currentEl.textContent = '0:00';
    durationEl.textContent = track.durationLabel || '0:00';
    progress.value = '0';
    if (!autoplay) {
      appleQueueReady = false;
      stopAppleMusicSync();
      setPlayIcon(false);
      savePlayerState();
      return;
    }

    const music = configureAppleMusic();
    if (typeof music.authorize === 'function' && !music.isAuthorized) {
      await music.authorize();
    }
    const descriptorUrl = track.pageUrl || track.src;
    if (!descriptorUrl) {
      throw new Error('Не найден URL трека Apple Music');
    }
    if (typeof music.setQueue === 'function') {
      await music.setQueue({ url: descriptorUrl });
    }
    appleQueueReady = true;
    applyVolumeToAppleMusic(music);
    startAppleMusicSync(music);
    if (typeof music.play === 'function') {
      await music.play();
    }
    appleMusicPlaying = true;
    setPlayIcon(true);
    savePlayerState();
  };

  const ensureTrack = (track) => {
    if (!track?.src) return null;
    const existingIndex = findTrackIndexBySrc(track.src);
    if (existingIndex >= 0) return allTracks[existingIndex];
    const nextTrack = normalizeTrack(track, allTracks.length);
    allTracks = [...allTracks, nextTrack];
    if (queueType === 'all') {
      setQueue([...allTracks], 'all', null);
    }
    renderLibrary();
    return nextTrack;
  };

  const refreshSourcePlaylist = () => {
    const parsed = readPlaylistFromRoot();
    allTracks = parsed
      .filter((track) => track && track.src)
      .map((track, trackIndex) => normalizeTrack(track, trackIndex));
    if (queueType === 'all') {
      setQueue([...allTracks], 'all', null);
    } else if (activePlaylistId) {
      setQueue(buildQueueFromPlaylist(activePlaylistId), 'playlist', activePlaylistId);
    }
    renderLibrary();
    renderPlaylists();
  };

  const setQueue = (nextQueue, nextQueueType = 'all', nextPlaylistId = null) => {
    currentQueue = Array.isArray(nextQueue) ? nextQueue.filter((row) => row?.src) : [];
    queueType = nextQueueType;
    activePlaylistId = nextPlaylistId;
  };

  const loadTrack = (trackIndex, autoplay = false) => {
    if (!currentQueue.length) {
      trackEl.textContent = 'Музыка пока недоступна';
      currentEl.textContent = '0:00';
      durationEl.textContent = '0:00';
      progress.value = '0';
      setPlayIcon(false);
      return;
    }

    index = (trackIndex + currentQueue.length) % currentQueue.length;
    const track = currentQueue[index];
    if (isAppleMusicTrack(track)) {
      playAppleMusicTrack(track, autoplay).catch((error) => {
        activePlaybackProvider = 'html5';
        appleMusicPlaying = false;
        stopAppleMusicSync();
        setPlayIcon(false);
        if (typeof window.showGlassToast === 'function') {
          window.showGlassToast(error?.message || 'Не удалось запустить Apple Music');
        }
      });
      return;
    }
    pauseAppleMusicIfNeeded();
    activePlaybackProvider = 'html5';
    audio.src = track.src;
    audio.load();
    trackEl.textContent = track.title;
    currentEl.textContent = '0:00';
    durationEl.textContent = '0:00';
    progress.value = '0';

    if (autoplay) {
      audio.play()
        .then(() => setPlayIcon(true))
        .catch((error) => {
          setPlayIcon(false);
          if (typeof window.showGlassToast === 'function') {
            const message = error?.name === 'NotSupportedError'
              ? 'Этот источник не поддерживается браузером'
              : 'Не удалось начать воспроизведение';
            window.showGlassToast(message);
          }
        });
    } else {
      setPlayIcon(false);
    }
    savePlayerState();
  };

  const renderLibrary = () => {
    libraryCount.textContent = String(allTracks.length);
    libraryList.innerHTML = '';
    allTracks.forEach((track, trackIndex) => {
      const item = document.createElement('div');
      item.className = 'player-library-item';
      item.dataset.trackSrc = track.src;
      const isSelected = selectedTrackIds.has(track.id);
      const coverText = escapeHtml((track.title || 'T').slice(0, 1).toUpperCase());
      const coverHtml = track.cover
        ? `<img class="player-cover-img" src="${escapeHtml(track.cover)}" alt="cover">`
        : `<div class="player-cover">${coverText}</div>`;
      item.innerHTML = `
        <div class="player-library-item-row">
          ${coverHtml}
          <div class="player-library-meta">
            <div class="player-library-title">${escapeHtml(track.title)}</div>
            <div class="player-library-sub">${escapeHtml(track.kind || 'Трек Tayno')}</div>
          </div>
          <span class="player-duration">${getDurationLabel(track.src)}</span>
          <button type="button" class="tiny-btn" data-action="play-track" data-track-index="${trackIndex}">Play</button>
          <button type="button" class="tiny-btn" data-action="share-track" data-track-index="${trackIndex}" aria-label="Переслать">
            <i class="fa-solid fa-share"></i>
          </button>
        </div>
        <label class="checkbox">
          <input class="player-track-check" type="checkbox" data-action="pick-track" data-track-id="${escapeHtml(track.id)}" ${isSelected ? 'checked' : ''}>
          Выбрать для плейлиста
        </label>
      `;
      libraryList.appendChild(item);
      scanTrackDuration(track);
    });
  };

  const renderPlaylists = () => {
    playlistCount.textContent = String(userPlaylists.length);
    playlistList.innerHTML = '';
    if (!userPlaylists.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-note';
      empty.textContent = 'Пока нет пользовательских плейлистов.';
      playlistList.appendChild(empty);
      return;
    }

    userPlaylists.forEach((row) => {
      const item = document.createElement('div');
      item.className = 'player-playlist-item';
      item.innerHTML = `
        <div>
          <div class="player-playlist-name">${escapeHtml(row.name)}</div>
          <div class="player-playlist-size">${row.trackIds.length} трек(ов)</div>
        </div>
        <div class="row-actions">
          <button type="button" class="tiny-btn" data-action="play-playlist" data-playlist-id="${escapeHtml(row.id)}">Играть</button>
          <button type="button" class="tiny-btn danger" data-action="delete-playlist" data-playlist-id="${escapeHtml(row.id)}">Удалить</button>
        </div>
      `;
      playlistList.appendChild(item);
    });
  };

  const closeShareModal = () => {
    shareModal.setAttribute('hidden', '');
    shareTrack = null;
    shareList.innerHTML = '';
  };

  const renderShareTargets = () => {
    if (!Array.isArray(shareTargets) || shareTargets.length === 0) {
      shareList.innerHTML = '<div class="empty-note">Нет доступных диалогов для отправки.</div>';
      return;
    }

    shareList.innerHTML = '';
    shareTargets.forEach((target) => {
      const item = document.createElement('div');
      item.className = 'track-share-item';
      const kind = target.is_group ? 'Группа' : 'Личный чат';
      item.innerHTML = `
        <div class="track-share-meta">
          <div class="track-share-name">${escapeHtml(target.title || 'Без названия')}</div>
          <div class="track-share-kind">${kind}</div>
        </div>
        <label class="checkbox">
          <input type="checkbox" class="track-share-check" value="${target.id}">
          Выбрать
        </label>
      `;
      shareList.appendChild(item);
    });
  };

  const openShareModal = async (track) => {
    shareTrack = track;
    shareTrackName.textContent = track?.title || 'Трек не выбран';
    shareModal.removeAttribute('hidden');
    shareList.innerHTML = '<div class="empty-note">Загрузка диалогов...</div>';

    if (!Array.isArray(shareTargets)) {
      const response = await fetch('/chats/share/targets');
      if (!response.ok) {
        shareList.innerHTML = '<div class="empty-note">Не удалось загрузить диалоги.</div>';
        return;
      }
      shareTargets = await response.json();
    }
    renderShareTargets();
  };

  const openLibrary = () => {
    renderLibrary();
    renderPlaylists();
    libraryPanel.removeAttribute('hidden');
    root.classList.add('library-open');
  };

  const closeLibrary = () => {
    libraryPanel.setAttribute('hidden', '');
    root.classList.remove('library-open');
  };

  toggle.addEventListener('click', () => {
    if (!currentQueue.length) return;
    if (activePlaybackProvider === 'applemusic') {
      try {
        const music = configureAppleMusic();
        if (appleMusicPlaying) {
          if (typeof music.pause === 'function') music.pause();
          appleMusicPlaying = false;
          setPlayIcon(false);
        } else {
          const resume = async () => {
            if (typeof music.authorize === 'function' && !music.isAuthorized) await music.authorize();
            if (!appleQueueReady && currentAppleTrack && typeof music.setQueue === 'function') {
              await music.setQueue({ url: currentAppleTrack.pageUrl || currentAppleTrack.src });
              appleQueueReady = true;
            }
            if (typeof music.play === 'function') await music.play();
            appleMusicPlaying = true;
            setPlayIcon(true);
            startAppleMusicSync(music);
          };
          resume().catch(() => {
            appleMusicPlaying = false;
            setPlayIcon(false);
            window.showGlassToast?.('Не удалось начать воспроизведение Apple Music');
          });
        }
        savePlayerState();
      } catch (e) {
        window.showGlassToast?.('Apple Music не настроен');
      }
      return;
    }
    if (!audio.src) loadTrack(index, false);
    if (audio.paused) {
      audio.play().then(() => setPlayIcon(true)).catch(() => setPlayIcon(false));
    } else {
      audio.pause();
      setPlayIcon(false);
    }
  });

  prev.addEventListener('click', () => {
    if (!currentQueue.length) return;
    loadTrack(index - 1, true);
  });
  next.addEventListener('click', () => {
    if (!currentQueue.length) return;
    loadTrack(index + 1, true);
  });

  libraryToggle.addEventListener('click', () => {
    const hidden = libraryPanel.hasAttribute('hidden');
    if (hidden) openLibrary();
    else closeLibrary();
  });

  libraryClose.addEventListener('click', closeLibrary);
  shareClose.addEventListener('click', closeShareModal);
  shareCancel.addEventListener('click', closeShareModal);

  document.addEventListener('click', (event) => {
    if (libraryPanel.hasAttribute('hidden')) return;
    if (root.contains(event.target)) return;
    closeLibrary();
  });

  shareModal.addEventListener('click', (event) => {
    if (event.target === shareModal) {
      closeShareModal();
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (!libraryPanel.hasAttribute('hidden')) closeLibrary();
    if (!shareModal.hasAttribute('hidden')) closeShareModal();
  });

  libraryList.addEventListener('click', (event) => {
    const playBtn = event.target.closest('[data-action="play-track"]');
    if (playBtn) {
      const trackIndex = Number(playBtn.dataset.trackIndex);
      setQueue([...allTracks], 'all', null);
      loadTrack(trackIndex, true);
      return;
    }

    const shareBtn = event.target.closest('[data-action="share-track"]');
    if (shareBtn) {
      const trackIndex = Number(shareBtn.dataset.trackIndex);
      const track = allTracks[trackIndex];
      if (track) {
        openShareModal(track);
      }
    }
  });

  libraryList.addEventListener('change', (event) => {
    const pick = event.target.closest('[data-action="pick-track"]');
    if (!pick) return;
    const trackId = pick.dataset.trackId;
    if (pick.checked) {
      selectedTrackIds.add(trackId);
    } else {
      selectedTrackIds.delete(trackId);
    }
  });

  playlistCreateBtn.addEventListener('click', () => {
    const name = playlistNameInput.value.trim();
    if (!name) return;
    const trackIds = allTracks.filter((row) => selectedTrackIds.has(row.id)).map((row) => row.id);
    if (!trackIds.length) return;
    userPlaylists.unshift({
      id: `pl-${Date.now()}`,
      name,
      trackIds,
    });
    saveUserPlaylists();
    renderPlaylists();
    playlistNameInput.value = '';
    selectedTrackIds.clear();
    renderLibrary();
  });

  playlistList.addEventListener('click', (event) => {
    const playBtn = event.target.closest('[data-action="play-playlist"]');
    if (playBtn) {
      const playlistId = playBtn.dataset.playlistId;
      const queue = buildQueueFromPlaylist(playlistId);
      if (queue.length) {
        setQueue(queue, 'custom', playlistId);
        loadTrack(0, true);
      }
      return;
    }

    const deleteBtn = event.target.closest('[data-action="delete-playlist"]');
    if (!deleteBtn) return;
    const playlistId = deleteBtn.dataset.playlistId;
    userPlaylists = userPlaylists.filter((row) => row.id !== playlistId);
    if (activePlaylistId === playlistId) {
      setQueue([...allTracks], 'all', null);
      loadTrack(0, false);
    }
    saveUserPlaylists();
    renderPlaylists();
  });

  shareSend.addEventListener('click', async () => {
    if (!shareTrack) return;
    const checked = Array.from(shareList.querySelectorAll('.track-share-check:checked'));
    const chatIds = checked.map((node) => Number(node.value)).filter((value) => Number.isInteger(value) && value > 0);
    if (!chatIds.length) {
      showGlassToast('Выберите хотя бы один диалог');
      return;
    }

    const durationLabel = getDurationLabel(shareTrack.src);
    const response = await window.MaxApp.fetchWithCsrf('/chats/share-track', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        chat_ids: chatIds,
        title: shareTrack.title,
        src: shareTrack.src,
        cover: shareTrack.cover || '',
        duration: durationLabel === '--:--' ? '' : durationLabel,
        kind: shareTrack.kind || '',
        artist: shareTrack.artist || '',
        provider: shareTrack.provider || '',
        external_id: shareTrack.externalId || '',
      }),
    });

    if (!response.ok) {
      showGlassToast('Не удалось переслать трек');
      return;
    }

    showGlassToast('Трек отправлен');
    closeShareModal();
    closeLibrary();
  });

  audio.addEventListener('loadedmetadata', () => {
    durationEl.textContent = formatPlayerTime(audio.duration);
  });

  audio.addEventListener('timeupdate', () => {
    if (isSeeking) return;
    const duration = audio.duration || 0;
    const current = audio.currentTime || 0;
    currentEl.textContent = formatPlayerTime(current);

    if (duration > 0) {
      progress.value = String(Math.round((current / duration) * 100));
    }
  });

  progress.addEventListener('input', () => {
    isSeeking = true;
  });

  progress.addEventListener('change', () => {
    if (activePlaybackProvider === 'applemusic') {
      isSeeking = false;
      return;
    }
    const duration = audio.duration || 0;
    if (duration > 0) {
      const targetTime = (Number(progress.value) / 100) * duration;
      audio.currentTime = targetTime;
    }
    isSeeking = false;
  });

  audio.addEventListener('ended', () => loadTrack(index + 1, true));
  audio.addEventListener('play', () => setPlayIcon(true));
  audio.addEventListener('pause', () => setPlayIcon(false));
  audio.addEventListener('volumechange', setVolumeIcon);
  audio.addEventListener('timeupdate', () => {
    if (!isSeeking && !audio.paused) savePlayerState();
  });
  audio.addEventListener('play', savePlayerState);
  audio.addEventListener('pause', savePlayerState);
  audio.addEventListener('error', () => {
    trackEl.textContent = 'Ошибка воспроизведения';
    setPlayIcon(false);
  });

  volume.addEventListener('input', () => {
    const nextVolume = Math.min(1, Math.max(0, Number(volume.value) / 100));
    audio.volume = nextVolume;
    audio.muted = nextVolume === 0;
    if (activePlaybackProvider === 'applemusic') {
      try {
        applyVolumeToAppleMusic(configureAppleMusic());
      } catch (e) {
        // ignore
      }
    }
    window.localStorage.setItem('max_player_volume', String(nextVolume));
    setVolumeIcon();
  });

  mute.addEventListener('click', () => {
    audio.muted = !audio.muted;
    if (activePlaybackProvider === 'applemusic') {
      try {
        applyVolumeToAppleMusic(configureAppleMusic());
      } catch (e) {
        // ignore
      }
    }
    setVolumeIcon();
  });

  try {
    const rawState = window.localStorage.getItem(PLAYER_STATE_KEY);
    if (rawState) {
      const state = JSON.parse(rawState);
      if (state?.queueType === 'custom' && state?.activePlaylistId) {
        const customQueue = buildQueueFromPlaylist(state.activePlaylistId);
        if (customQueue.length) {
          setQueue(customQueue, 'custom', state.activePlaylistId);
        }
      }
      if (state && Number.isInteger(state.index) && state.index >= 0) {
        index = state.index % Math.max(1, currentQueue.length);
      }
      shouldResumePlayback = state?.provider === 'applemusic' ? false : Boolean(state?.isPlaying);
      if (Number.isFinite(state?.currentTime) && state.currentTime >= 0) {
        restoredTime = Math.max(0, state.currentTime);
        audio.addEventListener(
          'loadedmetadata',
          () => {
            const duration = Number.isFinite(audio.duration) ? audio.duration : 0;
            audio.currentTime = duration > 0 ? Math.min(restoredTime, duration - 0.2) : restoredTime;
            currentEl.textContent = formatPlayerTime(audio.currentTime);
            if (shouldResumePlayback) {
              audio.play().then(() => setPlayIcon(true)).catch(() => setPlayIcon(false));
            }
          },
          { once: true }
        );
      }
    }
  } catch (e) {
    shouldResumePlayback = false;
  }

  closeLibrary();
  closeShareModal();
  setVolumeIcon();
  loadTrack(index, false);
  if (shouldResumePlayback && restoredTime === 0) {
    audio.play().then(() => setPlayIcon(true)).catch(() => setPlayIcon(false));
  }

  window.MaxApp.player = {
    refreshPlaylist() {
      refreshSourcePlaylist();
      return allTracks.length;
    },
    playTrack(track, autoplay = true) {
      const ensuredTrack = ensureTrack(track);
      if (!ensuredTrack) return false;
      const trackIndex = findTrackIndexBySrc(ensuredTrack.src);
      if (trackIndex < 0) return false;
      setQueue([...allTracks], 'all', null);
      loadTrack(trackIndex, autoplay);
      return true;
    },
    playTrackBySrc(src, autoplay = true) {
      const trackIndex = findTrackIndexBySrc(src);
      if (trackIndex < 0) return false;
      setQueue([...allTracks], 'all', null);
      loadTrack(trackIndex, autoplay);
      return true;
    },
    shareTrack(track) {
      const ensuredTrack = ensureTrack(track);
      if (!ensuredTrack) return false;
      openShareModal(ensuredTrack);
      return true;
    },
    shareTrackBySrc(src) {
      const trackIndex = findTrackIndexBySrc(src);
      if (trackIndex < 0) return false;
      openShareModal(allTracks[trackIndex]);
      return true;
    },
  };

  window.addEventListener('beforeunload', savePlayerState);
  window.addEventListener('pagehide', stopAppleMusicSync);
}

function initPageEnhancements() {
  initTopPlayer();
  initFeedActionScrollPreserve();
  initCommentReplyForms();
  initExpandablePostBodies();
  initEmojiInputs();
  initTopSearchSuggest();

  const fileInputs = document.querySelectorAll("input[type='file']");
  fileInputs.forEach((input, index) => {
    if (input.dataset.noEnhance === '1' || input.hasAttribute('hidden')) return;
    if (input.dataset.enhanced === '1') return;
    input.dataset.enhanced = '1';

    const id = input.id || `file-input-${index + 1}`;
    input.id = id;

    const wrap = document.createElement('div');
    wrap.className = 'file-input-wrap';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);

    const trigger = document.createElement('button');
    trigger.className = 'file-trigger';
    trigger.type = 'button';
    trigger.textContent = 'Выбрать файл';
    trigger.addEventListener('click', () => input.click());
    wrap.appendChild(trigger);

    const fileName = document.createElement('span');
    fileName.className = 'file-name';
    fileName.textContent = 'Файл не выбран';
    wrap.appendChild(fileName);

    input.addEventListener('change', () => {
      const selected = input.files && input.files[0] ? input.files[0].name : 'Файл не выбран';
      fileName.textContent = selected;
    });
  });
}

function initEmojiInputs() {
  const emojiState = window.__taynoEmojiState || (window.__taynoEmojiState = { activePicker: null });
  const selector = [
    "textarea[name='body']",
    "input[name='body'][type='text']",
    "textarea[name='bio']",
    "input[name='status'][type='text']",
    "input[name='full_name'][type='text']",
    "input[name='caption'][type='text']",
    "textarea[name='description']",
    "input[name='title'][type='text']",
    '#story-reply-input',
  ].join(', ');

  const emojiList = [
    '😀', '😁', '😂', '🤣', '😊', '😍', '🥰', '😘', '😎', '🤩',
    '🤔', '😴', '😢', '😭', '😡', '🤯', '🥳', '😇', '🤝', '🙏',
    '👍', '👎', '👏', '🙌', '💪', '🔥', '✨', '⭐', '💯', '❤️',
    '🖤', '💙', '💚', '💛', '💜', '💥', '🎉', '🎵', '🎧', '📸',
    '🎬', '💬', '📌', '🚀', '🌚', '🌸', '🍀', '☕', '🍕', '🎮',
  ];

  const targets = document.querySelectorAll(selector);

  const closeActivePicker = () => {
    if (!emojiState.activePicker) return;
    emojiState.activePicker.setAttribute('hidden', '');
    emojiState.activePicker = null;
  };

  const insertEmoji = (input, emoji) => {
    const start = Number.isInteger(input.selectionStart) ? input.selectionStart : input.value.length;
    const end = Number.isInteger(input.selectionEnd) ? input.selectionEnd : input.value.length;
    const before = input.value.slice(0, start);
    const after = input.value.slice(end);
    input.value = `${before}${emoji}${after}`;
    const nextPos = start + emoji.length;
    if (typeof input.setSelectionRange === 'function') {
      input.setSelectionRange(nextPos, nextPos);
    }
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    input.focus();
  };

  targets.forEach((input) => {
    if (!input || input.dataset.emojiInit === '1') return;
    if (input.closest('.emoji-field')) {
      input.dataset.emojiInit = '1';
      return;
    }

    input.dataset.emojiInit = '1';
    const isTextarea = input.tagName === 'TEXTAREA';

    const wrapper = document.createElement('div');
    wrapper.className = `emoji-field${isTextarea ? ' is-textarea' : ''}`;
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'emoji-trigger';
    trigger.setAttribute('aria-label', 'Добавить эмодзи');
    trigger.innerHTML = '<span aria-hidden="true">🙂</span>';
    wrapper.appendChild(trigger);

    const picker = document.createElement('div');
    picker.className = 'emoji-picker glass';
    picker.setAttribute('hidden', '');
    picker.innerHTML = emojiList.map((emoji) => (
      `<button type="button" class="emoji-option" data-emoji="${emoji}" aria-label="${emoji}">${emoji}</button>`
    )).join('');
    wrapper.appendChild(picker);

    trigger.addEventListener('click', (event) => {
      event.preventDefault();
      const isOpen = !picker.hasAttribute('hidden');
      closeActivePicker();
      if (isOpen) return;
      picker.removeAttribute('hidden');
      emojiState.activePicker = picker;
      input.focus();
    });

    picker.addEventListener('click', (event) => {
      const option = event.target.closest('[data-emoji]');
      if (!option) return;
      insertEmoji(input, option.dataset.emoji || '');
      closeActivePicker();
    });
  });

  if (document.body.dataset.emojiGlobalInit === '1') return;
  document.body.dataset.emojiGlobalInit = '1';

  document.addEventListener('click', (event) => {
    if (!emojiState.activePicker) return;
    const field = emojiState.activePicker.closest('.emoji-field');
    if (field?.contains(event.target)) return;
    closeActivePicker();
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      closeActivePicker();
    }
  });
}

function initTopSearchSuggest() {
  const form = document.getElementById('top-search-form');
  const input = document.getElementById('top-search-input');
  const panel = document.getElementById('top-search-suggest');
  const usersBox = document.getElementById('top-search-users');
  const groupsBox = document.getElementById('top-search-groups');

  if (!form || !input || !panel || !usersBox || !groupsBox) return;
  if (form.dataset.suggestInit === '1') return;
  form.dataset.suggestInit = '1';

  if (!input.value && window.location.pathname === '/search') {
    const params = new URLSearchParams(window.location.search);
    const q = params.get('q');
    if (q) input.value = q;
  }

  let debounceTimer = null;
  let requestToken = 0;

  const escapeHtml = (value) => String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');

  const hidePanel = () => {
    panel.setAttribute('hidden', '');
  };

  const renderUsers = (users) => {
    if (!Array.isArray(users) || users.length === 0) {
      usersBox.innerHTML = '';
      return;
    }
    usersBox.innerHTML = `
      <div class="top-search-section-title">Люди</div>
      ${users.map((user) => `
        <a class="top-search-item" href="${escapeHtml(user.profile_url)}">
          <img src="${escapeHtml(user.avatar)}" alt="avatar">
          <div class="top-search-item-meta">
            <div class="top-search-item-name">${escapeHtml(user.name)}</div>
            <div class="top-search-item-sub">${escapeHtml(user.subtitle || '')}</div>
          </div>
          <i class="fa-solid fa-user-plus"></i>
        </a>
      `).join('')}
    `;
  };

  const renderGroups = (groups, query) => {
    if (!Array.isArray(groups) || groups.length === 0) {
      groupsBox.innerHTML = '';
      return;
    }
    groupsBox.innerHTML = `
      <div class="top-search-section-title">Сообщества</div>
      ${groups.map((group) => `
        <a class="top-search-item" href="${escapeHtml(group.profile_url || (`/search?q=${encodeURIComponent(query)}&type=groups`))}">
          <img src="${escapeHtml(group.avatar)}" alt="avatar">
          <div class="top-search-item-meta">
            <div class="top-search-item-name">${escapeHtml(group.title)}</div>
            <div class="top-search-item-sub">Участников: ${Number(group.members_count || 0)}</div>
          </div>
          <i class="fa-solid fa-plus"></i>
        </a>
      `).join('')}
    `;
  };

  const fetchSuggest = async (query, token) => {
    const response = await fetch(`/search/suggest?q=${encodeURIComponent(query)}`, {
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
      credentials: 'same-origin',
    });
    if (!response.ok || token !== requestToken) return;
    const data = await response.json();
    if (token !== requestToken) return;
    renderUsers(data.users || []);
    renderGroups(data.groups || [], query);
    if ((data.users || []).length || (data.groups || []).length) {
      panel.removeAttribute('hidden');
    } else {
      hidePanel();
    }
  };

  input.addEventListener('input', () => {
    const query = input.value.trim();
    if (debounceTimer) clearTimeout(debounceTimer);
    if (query.length < 2) {
      hidePanel();
      return;
    }

    debounceTimer = setTimeout(() => {
      requestToken += 1;
      fetchSuggest(query, requestToken).catch(() => hidePanel());
    }, 220);
  });

  input.addEventListener('focus', () => {
    if (input.value.trim().length >= 2 && (usersBox.innerHTML || groupsBox.innerHTML)) {
      panel.removeAttribute('hidden');
    }
  });

  document.addEventListener('click', (event) => {
    if (!form.contains(event.target)) hidePanel();
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') hidePanel();
  });

  form.addEventListener('submit', () => {
    hidePanel();
  });
}

const MAX_SCROLL_RESTORE_KEY = 'max_scroll_restore_y';

function saveCurrentScrollForReload() {
  try {
    const y = window.scrollY || window.pageYOffset || 0;
    window.sessionStorage.setItem(MAX_SCROLL_RESTORE_KEY, String(y));
  } catch (e) {
    // ignore
  }
}

function restoreSavedScrollAfterReload() {
  let raw = null;
  try {
    raw = window.sessionStorage.getItem(MAX_SCROLL_RESTORE_KEY);
    window.sessionStorage.removeItem(MAX_SCROLL_RESTORE_KEY);
  } catch (e) {
    raw = null;
  }
  if (raw === null) return;

  const y = Number(raw);
  if (!Number.isFinite(y) || y < 0) return;

  const restore = () => window.scrollTo(0, y);
  requestAnimationFrame(restore);
  setTimeout(restore, 70);
}

function initFeedActionScrollPreserve() {
  const forms = document.querySelectorAll(
    [
      "form[action*='/feed/like/']",
      "form[action*='/feed/repost/']",
      "form[action*='/feed/comment/']",
      "form[action*='/feed/comment/like/']",
      "form[action*='/feed/edit/']",
      "form[action*='/feed/delete/']",
      "form[action*='/profile/post']",
      "form[action*='/profile/cover']"
    ].join(', ')
  );

  forms.forEach((form) => {
    if (form.dataset.scrollPreserveInit === '1') return;
    form.dataset.scrollPreserveInit = '1';
    form.addEventListener('submit', saveCurrentScrollForReload);
  });
}

function initCommentReplyForms() {
  const buttons = document.querySelectorAll("[data-action='toggle-reply-form']");
  const allReplyForms = Array.from(document.querySelectorAll('.profile-reply-form'));
  buttons.forEach((btn) => {
    if (btn.dataset.replyInit === '1') return;
    btn.dataset.replyInit = '1';

    btn.addEventListener('click', () => {
      const targetId = btn.getAttribute('data-target-id');
      if (!targetId) return;
      const form = document.getElementById(targetId);
      if (!form) return;

      const isHidden = form.hasAttribute('hidden');
      if (isHidden) {
        allReplyForms.forEach((row) => {
          if (row !== form) row.setAttribute('hidden', '');
        });
        form.removeAttribute('hidden');
        const input = form.querySelector("input[name='body']");
        if (input) input.focus();
        return;
      }
      form.setAttribute('hidden', '');
    });
  });
}

function initExpandablePostBodies() {
  const wraps = document.querySelectorAll('[data-post-body-wrap]');
  wraps.forEach((wrap) => {
    if (wrap.dataset.expandInit === '1') return;
    wrap.dataset.expandInit = '1';

    const body = wrap.querySelector('[data-post-body]');
    const button = wrap.querySelector("[data-action='toggle-post-body']");
    if (!body || !button) return;

    const lineHeight = Number.parseFloat(window.getComputedStyle(body).lineHeight);
    const collapsedHeight = Number.isFinite(lineHeight) ? lineHeight * 8 : 180;
    if (body.scrollHeight <= collapsedHeight + 6) {
      button.setAttribute('hidden', '');
      return;
    }

    body.classList.add('is-collapsed');
    button.removeAttribute('hidden');
    button.textContent = 'Показать полностью';

    button.addEventListener('click', () => {
      body.classList.toggle('is-collapsed');
      button.textContent = body.classList.contains('is-collapsed') ? 'Показать полностью' : 'Свернуть';
    });
  });
}

function parseHtmlDocument(htmlText) {
  return new window.DOMParser().parseFromString(htmlText, 'text/html');
}

function applyFetchedPage(documentNode) {
  const nextMain = documentNode.querySelector('main.container');
  const currentMain = document.querySelector('main.container');
  if (nextMain && currentMain) {
    currentMain.innerHTML = nextMain.innerHTML;
  }

  const nextFooter = documentNode.querySelector('footer.page-footer');
  const currentFooter = document.querySelector('footer.page-footer');
  if (nextFooter && currentFooter) {
    currentFooter.innerHTML = nextFooter.innerHTML;
  }

  const nextTitle = documentNode.querySelector('title');
  if (nextTitle) {
    document.title = nextTitle.textContent || document.title;
  }

  const nextBrand = documentNode.querySelector('header.topbar .brand');
  const currentBrand = document.querySelector('header.topbar .brand');
  if (nextBrand && currentBrand) {
    currentBrand.innerHTML = nextBrand.innerHTML;
    currentBrand.setAttribute('href', nextBrand.getAttribute('href') || '/');
    const ariaLabel = nextBrand.getAttribute('aria-label');
    if (ariaLabel) {
      currentBrand.setAttribute('aria-label', ariaLabel);
    } else {
      currentBrand.removeAttribute('aria-label');
    }
  }

  const nextTopPlayer = documentNode.querySelector('#top-player');
  const currentTopPlayer = document.querySelector('#top-player');
  if (nextTopPlayer && currentTopPlayer) {
    currentTopPlayer.dataset.playlist = nextTopPlayer.dataset.playlist || '[]';
    if (window.MaxApp?.player?.refreshPlaylist) {
      window.MaxApp.player.refreshPlaylist();
    }
  }

  const nextHtmlTheme = documentNode.documentElement?.getAttribute('data-theme');
  if (nextHtmlTheme) {
    document.documentElement.setAttribute('data-theme', nextHtmlTheme);
  }

  const nextBodyUserId = documentNode.body?.getAttribute('data-user-id');
  if (typeof nextBodyUserId === 'string') {
    document.body.setAttribute('data-user-id', nextBodyUserId);
  }
}

function replacePageScripts(documentNode) {
  document.querySelectorAll("script[data-spa-dynamic='1']").forEach((node) => node.remove());

  const scripts = Array.from(documentNode.querySelectorAll('script'));
  scripts.forEach((oldScript) => {
    const src = oldScript.getAttribute('src');
    if (src) {
      if (
        src.includes('/static/js/app.js') ||
        src.includes('socket.io') ||
        src.includes('react.production.min.js') ||
        src.includes('react-dom.production.min.js')
      ) {
        return;
      }
      const script = document.createElement('script');
      script.src = src;
      script.async = false;
      script.dataset.spaDynamic = '1';
      document.body.appendChild(script);
      return;
    }

    const code = oldScript.textContent || '';
    if (!code.trim()) return;
    const script = document.createElement('script');
    script.textContent = code;
    script.dataset.spaDynamic = '1';
    document.body.appendChild(script);
  });
}

function initReactSpaNavigation() {
  if (window.__taynoSpaRouterInit === true) return;
  if (!window.React || !window.ReactDOM) return;

  const rootEl = document.getElementById('react-spa-root');
  if (!rootEl) return;

  window.__taynoSpaRouterInit = true;
  const { useEffect, useRef } = window.React;

  function SpaRouter() {
    const navigatingRef = useRef(false);

    useEffect(() => {
      const shouldHandleLink = (link) => {
        if (!link) return false;
        if (link.dataset.noSpa === '1') return false;
        if (link.dataset.turbo === 'false') return false;
        if (link.hasAttribute('download')) return false;
        if (link.target && link.target !== '_self') return false;

        const href = link.getAttribute('href') || '';
        if (!href || href.startsWith('#') || href.startsWith('javascript:')) return false;

        const url = new URL(href, window.location.origin);
        if (url.origin !== window.location.origin) return false;
        if (url.pathname === '/logout') return false;
        if (url.hash && url.pathname === window.location.pathname && url.search === window.location.search) return false;

        return true;
      };

      const navigate = async (url, pushState) => {
        if (navigatingRef.current) return;
        navigatingRef.current = true;
        document.documentElement.classList.add('spa-loading');

        try {
          const response = await fetch(url.toString(), {
            credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest' },
          });

          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const html = await response.text();
          const nextDocument = parseHtmlDocument(html);
          applyFetchedPage(nextDocument);
          replacePageScripts(nextDocument);
          initPageEnhancements();

          if (pushState) {
            window.history.pushState({}, '', url.toString());
          }
        } catch (error) {
          window.location.assign(url.toString());
        } finally {
          requestAnimationFrame(() => {
            document.documentElement.classList.remove('spa-loading');
          });
          navigatingRef.current = false;
        }
      };

      const onClick = (event) => {
        if (event.defaultPrevented) return;
        if (event.button !== 0) return;
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

        const link = event.target.closest('a[href]');
        if (!shouldHandleLink(link)) return;
        event.preventDefault();
        navigate(new URL(link.getAttribute('href'), window.location.origin), true);
      };

      const onPopState = () => {
        navigate(new URL(window.location.href), false);
      };

      document.addEventListener('click', onClick);
      window.addEventListener('popstate', onPopState);
      return () => {
        document.removeEventListener('click', onClick);
        window.removeEventListener('popstate', onPopState);
      };
    }, []);

    return null;
  }

  window.ReactDOM.createRoot(rootEl).render(window.React.createElement(SpaRouter));
}

function bootstrapTaynoClient() {
  restoreSavedScrollAfterReload();
  initPageEnhancements();
  initReactSpaNavigation();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bootstrapTaynoClient, { once: true });
} else {
  bootstrapTaynoClient();
}

(() => {
  if (window.__taynoToastInit === true) return;
  window.__taynoToastInit = true;

  const style = document.createElement('style');
  style.innerHTML = `
    .glass-toast-container {
      position: fixed;
      bottom: 20px;
      right: 20px;
      z-index: 9999;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .glass-toast {
      background: rgba(255, 255, 255, 0.25);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border: 1px solid rgba(255, 255, 255, 0.3);
      box-shadow: 0 4px 30px rgba(0, 0, 0, 0.1);
      color: #fff;
      padding: 12px 20px;
      border-radius: 12px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      font-size: 14px;
      opacity: 0;
      transform: translateY(20px);
      transition: all 0.3s ease;
      max-width: 300px;
    }
    .glass-toast.show {
      opacity: 1;
      transform: translateY(0);
      color: #000;
    }
  `;
  document.head.appendChild(style);

  const container = document.createElement('div');
  container.className = 'glass-toast-container';
  document.body.appendChild(container);

  window.showGlassToast = (message) => {
    const toast = document.createElement('div');
    toast.className = 'glass-toast';
    toast.textContent = message;
    container.appendChild(toast);

    void toast.offsetWidth;
    toast.classList.add('show');

    setTimeout(() => {
      toast.classList.remove('show');
      setTimeout(() => toast.remove(), 300);
    }, 4000);
  };

  if (MaxApp.socket) {
    MaxApp.socket.on('new_notification', (data) => {
      if (data.message) {
        showGlassToast(data.message);
      } else if (data.type === 'new_message') {
        showGlassToast('Новое сообщение');
      }
    });
  }
})();
