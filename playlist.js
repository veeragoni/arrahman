/* Player and playlists, shared by the discography and explore pages.
 *
 * Songs play inside the page through the providers' own embedded players:
 * Spotify and YouTube (which say when a song ends, so a list plays through)
 * and Apple Music (one song at a time). YouTube Music's songs are YouTube
 * videos, so they play in the YouTube player. Playlists are kept in this browser's storage
 * only; a share link or an exported file carries one somewhere else.
 *
 * "Play all" on an album, singer or language fills one "Now playing" list,
 * replaced each time; "Keep" turns it into a saved playlist. "+" adds to the
 * open saved playlist.
 *
 * A song is a small plain object:
 *   { k: 's:<spotify id>' or 'a:<apple id>', t: title, al: album, lg: language,
 *     y: year, s: spotify track id, a: apple track id, au: apple album url,
 *     v: youtube video id,
 *     n: the song's id on the explore graph, when known }
 * The pages build these (arrPlayer.entriesFromVersion does it from the
 * discography data) and hand them to window.arrPlayer.
 *
 * Pop-out: the player can move into its own small window (listen.html),
 * which then does the playing; the site's pages turn into remote controls
 * talking to it over a BroadcastChannel. Reloading or leaving a page then
 * no longer stops the music. */
(function () {
  'use strict';

  // ---------- A page shown under the player ----------
  // With a song loaded, a move to another of the site's pages opens it in
  // a frame under this window's player rather than leaving, so the music
  // carries on (see "Moving between pages" below). The page in the frame
  // has no player of its own: it uses this window's.
  const host = (() => {
    try {
      const parent = window.parent;
      return parent !== window && parent.arrPlayerShell && parent.arrPlayerShell.attach(window) ? parent : null;
    } catch (error) { return null; }
  })();
  if (host) {
    window.arrPlayer = host.arrPlayer;
    document.documentElement.classList.add('arr-framed');
    return;
  }

  const STORE_KEY = 'explore-playlists';
  const PROVIDER_KEY = 'explore-player-provider';
  // Set when Spotify's embed turned out to play only 30-second previews in
  // this browser (phones mostly: the embed is another site inside this one,
  // and the browser keeps the Spotify sign-in away from it). Songs then
  // play whole from YouTube until Spotify is picked again.
  const PREVIEW_KEY = 'arr-spotify-preview-only';
  // Spotify's player has played a whole song on this phone, so it is not
  // assumed to get previews. Only a phone's own play counts: a desktop
  // play says nothing about the phone view of the same browser.
  const SPOTIFY_FULL_KEY = 'arr-spotify-full-phone';
  // Spotify picked by hand in this tab: give its player a try even on a phone.
  const SPOTIFY_TRY_KEY = 'arr-spotify-try';
  const PREVIEW_FOR_MS = 3 * 24 * 60 * 60 * 1000;
  // Spotify's previews are 30 seconds long; whole songs are longer.
  const PREVIEW_MAX_MS = 31000;
  const SPOTIFY_API = 'https://open.spotify.com/embed/iframe-api/v1';
  const YOUTUBE_API = 'https://www.youtube.com/iframe_api';
  const PROVIDER_LABELS = { spotify: 'Spotify', appleMusic: 'Apple Music', youtube: 'YouTube' };
  const SHARE_PREFIX = '#playlist=';
  const NOW_ID = 'now';
  // What was playing, and where in it, so a reload or a move to the other
  // page carries on from there.
  const RESUME_KEY = 'explore-player-resume';
  const RESUME_FOR_MS = 12 * 60 * 60 * 1000;
  // Per tab (sessionStorage survives a reload, not a new tab): only the
  // tab that was playing carries on, so opening another tab does not
  // start a second copy.
  const TAB_KEY = 'arr-player-tab-playing';
  // This window is the pop-out player (listen.html sets the flag).
  const POPOUT = window.ARR_PLAYER_POPOUT === true;
  const POPOUT_NAME = 'arr-player';
  const channel = 'BroadcastChannel' in window ? new window.BroadcastChannel('arr-player') : null;

  // Lower case without accents, for matching typed words.
  function fold(value) {
    return String(value == null ? '' : value).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // ---------- Markup ----------
  const player = document.createElement('section');
  player.className = 'player';
  player.id = 'player';
  player.hidden = true;
  player.setAttribute('aria-label', 'Player and playlists');
  player.innerHTML = `
  <p class="player-toast" id="player-toast" role="status" hidden></p>
  <div class="player-head">
    <button type="button" class="player-toggle" id="player-toggle" aria-expanded="true" aria-controls="player-body">−</button>
    <div class="player-now" id="player-now"></div>
    <div class="player-controls">
      <button type="button" id="player-prev" aria-label="Previous song" title="Previous song">&#9198;&#xFE0E;</button>
      <button type="button" id="player-play" aria-label="Play the playlist" title="Play the playlist">&#9654;&#xFE0E;</button>
      <button type="button" id="player-next" aria-label="Next song" title="Next song">&#9197;&#xFE0E;</button>
      <button type="button" class="player-list" id="player-list" aria-expanded="false" aria-controls="player-queue">List</button>
      <button type="button" class="player-size" id="player-size"></button>
      <button type="button" class="player-popout" id="player-popout" hidden>&#8599;&#xFE0E;</button>
    </div>
  </div>
  <div class="player-body" id="player-body">
    <div class="player-embed empty" id="player-embed">
      <div id="player-spotify"></div>
      <div id="player-apple" hidden></div>
      <div id="player-youtube" hidden></div>
    </div>
    <div class="player-with">
      <span>Play with</span>
      <span class="seg" role="group" aria-label="Play with">
        <button type="button" data-provider-choice="spotify" aria-pressed="true">Spotify</button>
        <button type="button" data-provider-choice="appleMusic" aria-pressed="false">Apple Music</button>
        <button type="button" data-provider-choice="youtube" aria-pressed="false">YouTube</button>
      </span>
      <button type="button" class="player-cast-open" id="player-cast-open" aria-expanded="false" aria-controls="player-cast">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 16.5a5.5 5.5 0 0 1 5.5 5.5M2 12.5a9.5 9.5 0 0 1 9.5 9.5M2 20.5a1.5 1.5 0 0 1 1.5 1.5M5 6V5a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>Cast
      </button>
    </div>
    <div class="player-cast" id="player-cast" hidden></div>
    <div class="player-queue" id="player-queue" hidden>
      <div class="playlist-head">
        <select id="playlist-select" aria-label="Switch playlist"></select>
        <label class="playlist-name" id="playlist-name-box" hidden><span class="visually-hidden">Playlist name</span>
          <input type="text" id="playlist-name" maxlength="80" placeholder="Name this playlist" spellcheck="false" /></label>
        <button type="button" class="playlist-rename" id="playlist-rename">✎</button>
        <button type="button" class="strong" id="playlist-keep" hidden>Save</button>
        <button type="button" id="playlist-new">New</button>
        <button type="button" id="playlist-delete">Delete</button>
      </div>
      <label class="queue-search">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
        <span class="visually-hidden">Search this playlist</span>
        <input type="search" id="queue-search" placeholder="Search this playlist" autocomplete="off" spellcheck="false" />
      </label>
      <ol class="queue" id="queue"></ol>
      <div class="playlist-tools">
        <button type="button" id="playlist-share">Copy share link</button>
        <button type="button" id="playlist-spotify">Copy Spotify links</button>
        <button type="button" id="playlist-export">Export</button>
        <label class="import">Import<input type="file" id="playlist-import" accept="application/json,.json" hidden /></label>
      </div>
      <p class="note">Playlists are saved in this browser only. Drag songs to reorder. Spotify and Apple Music play 30-second previews unless you are logged in to them in this browser; on phones they usually can’t see that sign-in, so a Spotify preview carries on from YouTube.</p>
    </div>
  </div>`;
  document.body.appendChild(player);

  const $ = id => document.getElementById(id);
  const nowBox = $('player-now');
  const toggleButton = $('player-toggle');
  const sizeButton = $('player-size');
  const head = player.querySelector('.player-head');
  const playButton = $('player-play');
  const prevButton = $('player-prev');
  const nextButton = $('player-next');
  const listButton = $('player-list');
  const embed = $('player-embed');
  const spotifyHost = $('player-spotify');
  const appleHost = $('player-apple');
  const youtubeHost = $('player-youtube');
  const queueBox = $('player-queue');
  const queue = $('queue');
  const queueSearch = $('queue-search');
  const select = $('playlist-select');
  const nameInput = $('playlist-name');
  const nameBox = $('playlist-name-box');
  const renameButton = $('playlist-rename');
  // The playlist's name shows in the switcher; ✎ swaps it for a field.
  let renaming = false;
  const keepButton = $('playlist-keep');
  const toast = $('player-toast');
  const importInput = $('playlist-import');
  const popoutButton = $('player-popout');
  const castOpen = $('player-cast-open');
  const castBox = $('player-cast');

  // ---------- Stored playlists ----------
  function validItem(item) {
    return Boolean(item && typeof item.k === 'string' && typeof item.t === 'string' && (item.s || (item.a && item.au) || item.v));
  }

  function load() {
    let data = null;
    try { data = JSON.parse(window.localStorage.getItem(STORE_KEY) || 'null'); } catch (error) { data = null; }
    if (!data || !Array.isArray(data.lists)) data = { current: '', lists: [] };
    data.lists = data.lists.filter(list => list && list.id && Array.isArray(list.items)).map(list => ({
      id: String(list.id), name: String(list.name || 'Playlist'), items: list.items.filter(validItem),
      at: Number(list.at) || 0, temp: list.id === NOW_ID,
    }));
    if (!data.lists.some(list => list.id === data.current)) data.current = data.lists.length ? data.lists[0].id : '';
    return data;
  }

  const store = load();
  function save() {
    try { window.localStorage.setItem(STORE_KEY, JSON.stringify(store)); } catch (error) { flash('This browser is not letting the site save playlists.'); }
  }

  let provider = 'spotify';
  try {
    const chosen = window.localStorage.getItem(PROVIDER_KEY);
    if (PROVIDER_LABELS[chosen]) provider = chosen;
  } catch (error) { /* storage can be blocked */ }

  function current() { return store.lists.find(list => list.id === store.current) || null; }
  function saved() { return store.lists.filter(list => !list.temp); }

  function uniqueName(name, except) {
    const taken = new Set(store.lists.filter(list => list !== except && !list.temp).map(list => list.name));
    if (!taken.has(name)) return name;
    let n = 2;
    while (taken.has(`${name} ${n}`)) n += 1;
    return `${name} ${n}`;
  }

  function newId() { return 'pl' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6); }

  function newList(name, items, open) {
    const list = { id: newId(), name: uniqueName(name || 'My playlist'), items: dedupe(items || []), at: 0, temp: false };
    store.lists.push(list);
    if (open !== false) store.current = list.id;
    save();
    return list;
  }

  function dedupe(items) {
    const seen = new Set();
    return items.filter(item => validItem(item) && !seen.has(item.k) && seen.add(item.k));
  }

  // Where "+" puts songs: the open playlist, or, while "Now playing" is
  // open, the saved playlist used last (a new one if there is none).
  let lastSaved = '';
  function addTarget() {
    const open = current();
    if (open && !open.temp) return open;
    return saved().find(list => list.id === lastSaved) || saved()[saved().length - 1] || newList('New playlist', [], !open);
  }

  // ---------- What is playing ----------
  // `playing` is the key of the song loaded into an embed, '' when none is.
  let playing = '';
  let playingWith = '';
  // How the player sits: minimized to its bar or not, compact or large,
  // and where it was dragged to (null: its home corner).
  const LAYOUT_KEY = 'explore-player-layout';
  const layout = { size: 'compact', min: window.matchMedia('(max-width: 760px)').matches, x: null, y: null, edge: 'bottom' };
  try { Object.assign(layout, JSON.parse(window.localStorage.getItem(LAYOUT_KEY) || '{}')); } catch (error) { /* keep the defaults */ }
  if (layout.edge !== 'top') layout.edge = 'bottom';
  if (layout.size !== 'large') layout.size = 'compact';
  let minimized = Boolean(layout.min) && !POPOUT;
  // Another of the site's pages shown under the player ("Moving between
  // pages"), and what this page had set before it.
  let frame = null;
  let frameWin = null;
  let ownTitle = '';
  let ownOpenSong = null;
  function saveLayout() {
    if (POPOUT) return;
    layout.min = minimized;
    try { window.localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout)); } catch (error) { /* storage can be blocked */ }
  }

  function canPlay(item, which) {
    return which === 'spotify' ? Boolean(item.s) : which === 'appleMusic' ? Boolean(item.a && item.au) : Boolean(item.v);
  }
  // Phones and tablets: Spotify's player there gives a 30-second preview
  // (and a "Preview" badge) even to a signed-in listener, so songs go to
  // YouTube from the start rather than after the preview shows up.
  function phone() {
    const nav = window.navigator;
    if (nav.userAgentData && typeof nav.userAgentData.mobile === 'boolean' && nav.userAgentData.mobile) return true;
    return /iPhone|iPad|iPod|Android/i.test(nav.userAgent) || (nav.platform === 'MacIntel' && nav.maxTouchPoints > 1);
  }
  function spotifyPreviewOnly() {
    try {
      if (Date.now() - (Number(window.localStorage.getItem(PREVIEW_KEY)) || 0) < PREVIEW_FOR_MS) return true;
      return phone() && !window.localStorage.getItem(SPOTIFY_FULL_KEY) && !window.sessionStorage.getItem(SPOTIFY_TRY_KEY);
    } catch (error) { return phone(); }
  }
  function noteSpotifyPreviewOnly(yes) {
    try {
      if (yes) {
        window.localStorage.setItem(PREVIEW_KEY, String(Date.now()));
      } else {
        window.localStorage.removeItem(PREVIEW_KEY);
      }
    } catch (error) { /* storage can be blocked */ }
  }
  function withWhich(item) {
    if (provider === 'spotify' && spotifyPreviewOnly() && canPlay(item, 'youtube')) return 'youtube';
    if (canPlay(item, provider)) return provider;
    return ['spotify', 'youtube', 'appleMusic'].find(which => canPlay(item, which)) || '';
  }

  // `options.startAt` (seconds) and `options.autoplay` (default true) are
  // for carrying on after a reload; `options.resume` keeps the player's
  // folded or open state as it was.
  function playIndex(index, options) {
    options = options || {};
    const list = current();
    if (!list || !list.items.length) return;
    list.at = Math.max(0, Math.min(index, list.items.length - 1));
    save();
    const item = list.items[list.at];
    if (isRemote()) {
      playing = item.k;
      remote.playing = item.k;
      remote.paused = false;
      send({ type: 'play', list: { id: list.id, name: list.name, items: list.items, at: list.at, temp: list.temp }, index: list.at });
      render();
      return;
    }
    const autoplay = options.autoplay !== false;
    playing = item.k;
    playingWith = withWhich(item);
    if (provider === 'spotify' && playingWith === 'youtube' && canPlay(item, 'spotify') && !spotify.previewNoted) {
      spotify.previewNoted = true;
      flash('Spotify’s player here only gives 30-second previews (on phones even when you’re signed in), so whole songs play from YouTube. Tap Spotify under “Play with” to try it anyway.', 9000);
    }
    if (playingWith === 'spotify') playSpotify(item.s, options.startAt || 0, autoplay);
    else if (playingWith === 'youtube') playYouTube(item.v, options.startAt || 0, autoplay);
    else playApple(item);
    if (!options.resume) minimized = false;
    noteResume(options.startAt || 0, !autoplay, true);
    render();
  }

  // ---------- Carrying on after a reload ----------
  let resumeWritten = 0;
  function noteResume(position, paused, now) {
    if (isRemote()) return;
    try {
      if (!playing) {
        window.localStorage.removeItem(RESUME_KEY);
        window.sessionStorage.removeItem(TAB_KEY);
        return;
      }
      if (!now && Date.now() - resumeWritten < 2000) return;
      window.sessionStorage.setItem(TAB_KEY, '1');
      resumeWritten = Date.now();
      window.localStorage.setItem(RESUME_KEY, JSON.stringify({
        k: playing, list: store.current, pos: Math.max(0, Math.round(position || 0)), paused: Boolean(paused), t: Date.now(),
      }));
    } catch (error) { /* storage can be blocked */ }
  }

  function position() {
    if (playingWith === 'spotify') return spotify.seekTo || spotify.last / 1000;
    if (playingWith === 'youtube' && youtube.ready) { try { return youtube.player.getCurrentTime(); } catch (error) { return 0; } }
    return 0;
  }
  // Paused by the listener; a song that has not started yet counts as
  // playing if it was meant to.
  function isPaused() {
    if (playingWith === 'spotify') return spotify.started ? spotify.paused : !spotify.autoplay;
    if (playingWith === 'youtube') return youtube.started ? youtube.paused : !youtube.autoplay;
    return false;
  }
  // Leaving or reloading the page: remember exactly where it was.
  window.addEventListener('pagehide', () => {
    if (playing && !isRemote()) noteResume(position(), isPaused(), true);
    if (POPOUT) send({ type: 'bye' });
  });
  setInterval(() => { if (playing && playingWith === 'youtube') noteResume(position(), isPaused()); }, 2000);

  // `force`: carry on even if this tab was not the one playing (the music
  // handed back from the pop-out, or the pop-out itself starting).
  function resume(force) {
    let tabWasPlaying = false;
    try { tabWasPlaying = window.sessionStorage.getItem(TAB_KEY) === '1'; } catch (error) { tabWasPlaying = false; }
    if (!force && !tabWasPlaying) return;
    let saved = null;
    try { saved = JSON.parse(window.localStorage.getItem(RESUME_KEY) || 'null'); } catch (error) { saved = null; }
    if (!saved || !saved.k || Date.now() - (Number(saved.t) || 0) > RESUME_FOR_MS) return;
    const list = store.lists.find(each => each.id === saved.list) || store.lists.find(each => each.items.some(item => item.k === saved.k));
    const index = list ? list.items.findIndex(item => item.k === saved.k) : -1;
    if (index < 0) return;
    store.current = list.id;
    const autoplay = !saved.paused;
    playIndex(index, { startAt: Number(saved.pos) || 0, autoplay, resume: true });
    // Browsers may hold back sound until the page is touched.
    if (autoplay) {
      setTimeout(() => {
        const held = playingWith === 'spotify' ? spotify.paused : playingWith === 'youtube' ? youtube.paused : false;
        if (playing === saved.k && held) flash('Your browser paused the music on reload. Tap ▶ to carry on where you were.');
      }, 4500);
    }
  }

  function step(direction, automatic) {
    const list = current();
    if (!list || !list.items.length) return;
    const at = list.items.findIndex(item => item.k === playing);
    const to = (at >= 0 ? at : list.at) + direction;
    if (to < 0 || to >= list.items.length) {
      if (automatic) { playing = ''; noteResume(); render(); flash(`End of “${list.name}”.`); }
      return;
    }
    playIndex(to);
  }

  // ---------- Spotify ----------
  const spotify = { loading: null, controller: null, creating: false, pending: '', started: false, last: 0, paused: true, seekTo: 0, autoplay: true };

  function loadSpotifyApi() {
    if (spotify.loading) return spotify.loading;
    spotify.loading = new Promise((resolve, reject) => {
      window.onSpotifyIframeApiReady = api => resolve(api);
      const script = document.createElement('script');
      script.src = SPOTIFY_API;
      script.async = true;
      script.onerror = () => { spotify.loading = null; reject(new Error('Spotify player did not load')); };
      document.head.appendChild(script);
    });
    return spotify.loading;
  }

  function playSpotify(id, startAt, autoplay) {
    const uri = 'spotify:track:' + id;
    stopApple();
    stopYouTube();
    spotifyHost.hidden = false;
    spotify.pending = uri;
    spotify.started = false;
    spotify.last = 0;
    // Spotify starts a song from the top; it is moved on once it plays.
    spotify.seekTo = startAt > 3 ? startAt : 0;
    spotify.autoplay = autoplay !== false;
    spotify.paused = true;
    if (spotify.controller) {
      spotify.controller.loadUri(uri);
      if (spotify.autoplay) spotify.controller.play();
      return;
    }
    loadSpotifyApi().then(api => {
      if (spotify.controller || spotify.creating) return;
      spotify.creating = true;
      const element = document.createElement('div');
      spotifyHost.appendChild(element);
      api.createController(element, { uri: spotify.pending, width: '100%', height: 80 }, controller => {
        spotify.controller = controller;
        controller.addListener('ready', () => { if (playingWith === 'spotify' && spotify.autoplay) controller.play(); });
        controller.addListener('playback_update', onSpotifyUpdate);
        if (spotify.pending !== uri) { controller.loadUri(spotify.pending); if (spotify.autoplay) controller.play(); }
      });
    }).catch(() => flash('The Spotify player could not load. Check your connection or any content blocker.'));
  }

  // Spotify's embed reports where it is every half second or so; a song
  // has ended when it stops at (or jumps back to the start from) its end.
  function onSpotifyUpdate(event) {
    const data = (event && event.data) || {};
    if (playingWith !== 'spotify' || data.isBuffering) return;
    const duration = Number(data.duration) || 0;
    const position = Number(data.position) || 0;
    if (Boolean(data.isPaused) !== spotify.paused) { spotify.paused = Boolean(data.isPaused); render(); }
    if (spotify.seekTo && !data.isPaused) {
      const to = spotify.seekTo;
      spotify.seekTo = 0;
      if (position < to * 1000 - 3000 && spotify.controller) { spotify.controller.seek(to); return; }
    }
    if (!spotify.seekTo) noteResume(position / 1000, data.isPaused);
    if (!data.isPaused && position > 0) spotify.started = true;
    if (duration > PREVIEW_MAX_MS) {
      noteSpotifyPreviewOnly(false);
      if (phone()) { try { window.localStorage.setItem(SPOTIFY_FULL_KEY, '1'); } catch (error) { /* storage can be blocked */ } }
    }
    else if (duration >= 29000 && !data.isPaused && onSpotifyPreview(position)) return;
    const ended = spotify.started && data.isPaused && duration > 0
      && (position >= duration - 1500 || (position === 0 && spotify.last >= duration - 2500));
    spotify.last = position;
    if (ended) { spotify.started = false; step(1, true); }
  }

  // Only a preview is playing: carry on with the whole song from YouTube,
  // from the same spot, and use YouTube for the songs after it.
  function onSpotifyPreview(position) {
    noteSpotifyPreviewOnly(true);
    const list = current();
    const item = list && list.items.find(each => each.k === playing);
    if (!item) return false;
    if (!canPlay(item, 'youtube')) {
      if (!spotify.previewNoted) flash('Spotify is only playing a 30-second preview: on phones its player inside this site can’t use your Spotify sign-in. Pick YouTube under “Play with” for whole songs.', 9000);
      spotify.previewNoted = true;
      return false;
    }
    playingWith = 'youtube';
    playYouTube(item.v, position / 1000, true);
    render();
    flash('Spotify only gives this site 30-second previews here (on phones its player can’t use your Spotify sign-in), so whole songs now play from YouTube. Tap Spotify under “Play with” to try it again.', 9000);
    // A phone may not start sound that no tap asked for.
    setTimeout(() => {
      if (playing === item.k && playingWith === 'youtube' && !youtube.started) flash('Tap ▶ to play the whole song from YouTube.');
    }, 4000);
    return true;
  }

  function pauseSpotify() {
    if (spotify.controller) { try { spotify.controller.pause(); } catch (error) { /* not loaded yet */ } }
  }

  // ---------- Apple Music ----------
  // Apple's embed plays one song and does not say when it ends, so the
  // next one is a tap on "next".
  function appleEmbedUrl(item) {
    return item.au.split('?')[0].replace('https://music.apple.com/', 'https://embed.music.apple.com/') + '?i=' + encodeURIComponent(item.a);
  }

  function playApple(item) {
    pauseSpotify();
    stopYouTube();
    spotifyHost.hidden = true;
    appleHost.hidden = false;
    appleHost.innerHTML = `<iframe title="${escapeHtml(item.t)} on Apple Music" allow="autoplay *; encrypted-media *; clipboard-write" `
      + 'sandbox="allow-forms allow-popups allow-same-origin allow-scripts allow-storage-access-by-user-activation allow-top-navigation-by-user-activation" '
      + `src="${escapeHtml(appleEmbedUrl(item))}"></iframe>`;
  }

  function stopApple() {
    appleHost.innerHTML = '';
    appleHost.hidden = true;
  }

  // ---------- YouTube ----------
  // Full songs for anyone, no account needed; the player says when a song
  // ends. Played from youtube-nocookie.com, which sets no cookies until
  // something is played.
  const youtube = { loading: null, player: null, ready: false, pending: '', paused: true, startAt: 0, autoplay: true };

  function loadYouTubeApi() {
    if (youtube.loading) return youtube.loading;
    youtube.loading = new Promise((resolve, reject) => {
      const previous = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { if (typeof previous === 'function') previous(); resolve(window.YT); };
      const script = document.createElement('script');
      script.src = YOUTUBE_API;
      script.async = true;
      script.onerror = () => { youtube.loading = null; reject(new Error('YouTube player did not load')); };
      document.head.appendChild(script);
    });
    return youtube.loading;
  }

  function playYouTube(id, startAt, autoplay) {
    pauseSpotify();
    stopApple();
    spotifyHost.hidden = true;
    youtubeHost.hidden = false;
    youtube.pending = id;
    youtube.startAt = Math.floor(startAt || 0);
    youtube.autoplay = autoplay !== false;
    youtube.paused = true;
    youtube.started = false;
    const video = { videoId: id, startSeconds: youtube.startAt };
    if (youtube.player && youtube.ready) {
      if (youtube.autoplay) youtube.player.loadVideoById(video); else youtube.player.cueVideoById(video);
      return;
    }
    loadYouTubeApi().then(YT => {
      if (youtube.player) return;
      const element = document.createElement('div');
      youtubeHost.appendChild(element);
      youtube.player = new YT.Player(element, {
        host: 'https://www.youtube-nocookie.com',
        videoId: youtube.pending,
        width: '100%',
        height: '100%',
        playerVars: { autoplay: youtube.autoplay ? 1 : 0, start: youtube.startAt, playsinline: 1, rel: 0, modestbranding: 1 },
        events: {
          onReady: event => {
            youtube.ready = true;
            if (playingWith !== 'youtube') return;
            const video = { videoId: youtube.pending, startSeconds: youtube.startAt };
            if (event.target.getVideoData().video_id !== youtube.pending) {
              if (youtube.autoplay) event.target.loadVideoById(video); else event.target.cueVideoById(video);
            } else if (youtube.autoplay) event.target.playVideo();
          },
          onStateChange: event => {
            if (playingWith !== 'youtube') return;
            if (event.data === YT.PlayerState.ENDED) { step(1, true); return; }
            if (event.data === YT.PlayerState.PLAYING) youtube.started = true;
            const paused = event.data !== YT.PlayerState.PLAYING && event.data !== YT.PlayerState.BUFFERING;
            if (paused !== youtube.paused) { youtube.paused = paused; render(); }
          },
          onError: () => { if (playingWith === 'youtube') { flash('YouTube cannot play this one here; skipping it.'); step(1, true); } },
        },
      });
    }).catch(() => flash('The YouTube player could not load. Check your connection or any content blocker.'));
  }

  function stopYouTube() {
    youtubeHost.hidden = true;
    if (youtube.player && youtube.ready) { try { youtube.player.pauseVideo(); } catch (error) { /* not loaded yet */ } }
  }

  // ---------- Lock screen and Dynamic Island ----------
  // The sound comes from Spotify's or Apple's own player inside the page,
  // and the phone shows that player's "now playing". Where the browser
  // lets the page speak for it, it names the song and wires next/previous
  // to this playlist.
  function updateMediaSession(item) {
    const session = navigator.mediaSession;
    if (!session || typeof window.MediaMetadata !== 'function') return;
    try {
      session.metadata = item ? new window.MediaMetadata({ title: item.t, artist: 'A. R. Rahman', album: [item.al, item.lg].filter(Boolean).join(' · ') }) : null;
    } catch (error) { /* not supported here */ }
  }
  if (navigator.mediaSession) {
    const handle = (action, fn) => { try { navigator.mediaSession.setActionHandler(action, fn); } catch (error) { /* not supported */ } };
    handle('nexttrack', () => step(1));
    handle('previoustrack', () => step(-1));
    handle('play', () => {
      if (spotify.controller && playingWith === 'spotify') spotify.controller.resume();
      if (youtube.ready && playingWith === 'youtube') youtube.player.playVideo();
    });
    handle('pause', () => {
      if (spotify.controller && playingWith === 'spotify') spotify.controller.pause();
      if (youtube.ready && playingWith === 'youtube') youtube.player.pauseVideo();
    });
  }

  // ---------- Showing it ----------
  let toastTimer = 0;
  function flash(text, ms) {
    toast.textContent = text;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; }, ms || 4500);
  }

  let openSong = null;

  function listLabel(list) {
    return (list.temp ? 'Now playing: ' : '') + list.name + ` (${list.items.length})`;
  }

  function render() {
    document.dispatchEvent(new CustomEvent('arr-player-change'));
    if (frameWin) { try { frameWin.document.dispatchEvent(new frameWin.CustomEvent('arr-player-change')); } catch (error) { /* between pages */ } }
    const list = current();
    const hasSongs = store.lists.some(each => each.items.length);
    player.hidden = !hasSongs && !playing;
    document.body.classList.toggle('has-player', !player.hidden);
    player.classList.toggle('min', minimized);
    player.classList.toggle('large', layout.size === 'large');
    toggleButton.setAttribute('aria-expanded', String(!minimized));
    // − folds the player to its bar, + opens it again.
    toggleButton.textContent = minimized ? '+' : '−';
    toggleButton.title = minimized ? 'Open the player' : 'Minimize the player';
    toggleButton.setAttribute('aria-label', toggleButton.title);
    const large = layout.size === 'large';
    sizeButton.innerHTML = large ? '&#10529;&#xFE0E;' : '&#10530;&#xFE0E;';
    sizeButton.title = large ? 'Smaller player' : 'Larger player';
    sizeButton.setAttribute('aria-label', sizeButton.title);
    saveLayout();
    place();

    const items = list ? list.items : [];
    const nowItem = items.find(item => item.k === playing) || null;
    const shown = nowItem || items[list ? list.at : 0] || null;
    const title = shown && shown.n && openSong
      ? `<button type="button" class="now-title" data-open-song="${escapeHtml(shown.n)}" title="Show this song on the graph">${escapeHtml(shown.t)}</button>`
      : `<span class="now-title">${escapeHtml(shown ? shown.t : (list ? list.name : 'Playlist'))}</span>`;
    nowBox.innerHTML = title + `<span class="now-meta">${shown
      ? escapeHtml([shown.al, shown.lg].filter(Boolean).join(' · ')) + (nowItem ? '' : ' · up next')
      : 'Empty: add songs with +'}</span>`;
    const at = nowItem ? items.indexOf(nowItem) : -1;
    prevButton.disabled = at <= 0;
    nextButton.disabled = !items.length || at >= items.length - 1;
    // Spotify can be paused from here; Apple's embed has no such control.
    const remoteNow = isRemote();
    const paused = remoteNow ? !playing || remote.paused
      : !playing || (playingWith === 'spotify' && spotify.paused) || (playingWith === 'youtube' && youtube.paused);
    playButton.hidden = Boolean(playing) && playingWith === 'appleMusic';
    playButton.disabled = !items.length;
    playButton.innerHTML = paused ? '&#9654;&#xFE0E;' : '&#10073;&#10073;';
    playButton.title = !playing ? 'Play the playlist' : paused ? 'Play' : 'Pause';
    playButton.setAttribute('aria-label', playButton.title);
    updateMediaSession(nowItem);
    listButton.textContent = `List · ${items.length}`;
    listButton.setAttribute('aria-expanded', String(!queueBox.hidden));
    embed.classList.toggle('empty', !playing || remoteNow);
    popoutButton.hidden = POPOUT || !channel;
    popoutButton.title = remoteNow ? 'Show the pop-out player' : 'Pop out: keep playing while you refresh or browse';
    popoutButton.setAttribute('aria-label', popoutButton.title);
    if (POPOUT) {
      player.hidden = false;
      document.title = nowItem ? `♪ ${nowItem.t} · A. R. Rahman` : 'Player · A. R. Rahman';
      broadcast();
    }
    const using = !remoteNow && playing && playingWith ? playingWith : provider;
    player.querySelectorAll('[data-provider-choice]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.getAttribute('data-provider-choice') === using));
    });

    keepButton.hidden = !(list && list.temp);
    // The name is edited in place; leave it alone while it is being typed.
    if (document.activeElement !== nameInput) nameInput.value = list ? list.name : '';
    nameInput.disabled = !list;
    select.hidden = renaming && Boolean(list);
    nameBox.hidden = !select.hidden;
    renameButton.hidden = !list || renaming;
    renameButton.title = list && list.temp ? 'Name it to save it as a playlist' : 'Rename this playlist';
    renameButton.setAttribute('aria-label', renameButton.title);
    select.innerHTML = store.lists.map(each => (
      `<option value="${escapeHtml(each.id)}"${each.id === store.current ? ' selected' : ''}>${escapeHtml(listLabel(each))}</option>`
    )).join('');
    // "Search this playlist": only the songs matching every typed word
    // show; each keeps its place (data-index) in the list.
    const words = fold(queueSearch.value).split(/\s+/).filter(Boolean);
    const shows = item => !words.length || words.every(word => fold([item.t, item.al, item.lg, item.y].join(' ')).includes(word));
    const matches = words.length ? items.filter(shows).length : items.length;
    queue.innerHTML = items.length ? items.map((item, index) => (
      `<li class="${item.k === playing ? 'now' : ''}" draggable="true" data-index="${index}"${shows(item) ? '' : ' hidden'}>`
      + `<button type="button" class="q-play" data-q-play="${index}" title="Play this">`
      + `<span class="q-title">${escapeHtml(item.t)}</span><span class="q-meta">${escapeHtml([item.al, item.lg, item.y].filter(Boolean).join(' · '))}</span></button>`
      + `<button type="button" class="q-remove" data-q-remove="${index}" aria-label="Remove ${escapeHtml(item.t)}" title="Remove">&times;</button></li>`
    )).join('') : '<li class="q-empty">No songs yet. Use + next to a song or album, or “Add all” on a singer, year or language.</li>';
    if (items.length && !matches) queue.insertAdjacentHTML('beforeend', `<li class="q-empty">No song in this playlist matches “${escapeHtml(queueSearch.value.trim())}”.</li>`);
  }

  // Leave room for the player under everything else on the page.
  // A player moved away from its corner floats over the page, which then
  // has no need to keep room for it.
  // A player along the bottom edge gets room kept for it (--player-h);
  // anywhere else it floats over the page. Its messages open below it when
  // it is high on the screen.
  function noteHeight() {
    const box = player.getBoundingClientRect();
    const atBottom = !player.hidden && box.bottom > window.innerHeight - 60 && !player.classList.contains('dragging');
    document.documentElement.style.setProperty('--player-h', atBottom ? Math.round(box.height) + 'px' : '0px');
    player.classList.toggle('at-top', box.top < window.innerHeight / 2);
  }

  // ---------- Moving it ----------
  const narrow = () => window.matchMedia('(max-width: 760px)').matches;
  // Split: on a wide screen, a page that asks for it (data-player-split on
  // its body) gives the open player a full-height column on the right and
  // narrows itself to make room, so nothing is hidden under it. Minimized,
  // it goes back to its small bar.
  const SPLIT_PAGE = !POPOUT && document.body.hasAttribute('data-player-split');
  const splitWide = window.matchMedia('(min-width: 1100px)');
  function place() {
    const split = (SPLIT_PAGE || Boolean(frame)) && !minimized && !player.hidden && splitWide.matches;
    player.classList.toggle('split', split);
    // The column always shows the list.
    if (split) queueBox.hidden = false;
    document.body.classList.toggle('player-split', split);
    if (POPOUT || split) {
      player.classList.remove('floating', 'edge-top');
      player.style.left = '';
      player.style.top = '';
      document.documentElement.style.setProperty('--player-h', '0px');
      return;
    }
    const floating = layout.x !== null && layout.y !== null && !narrow();
    player.classList.toggle('floating', floating);
    // On a phone it docks to the top or the bottom edge.
    player.classList.toggle('edge-top', narrow() && layout.edge === 'top');
    if (!floating) {
      if (!player.classList.contains('dragging')) { player.style.left = ''; player.style.top = ''; }
      noteHeight();
      return;
    }
    // Kept fully on screen, whatever the window or the player's size.
    const width = player.offsetWidth || 360;
    const height = player.offsetHeight || 100;
    const x = Math.max(8, Math.min(layout.x, window.innerWidth - width - 8));
    const y = Math.max(8, Math.min(layout.y, window.innerHeight - height - 8));
    player.style.left = x + 'px';
    player.style.top = y + 'px';
    noteHeight();
  }
  window.addEventListener('resize', place);

  let drag = null;
  head.addEventListener('pointerdown', event => {
    if (POPOUT || player.classList.contains('split') || event.button !== 0 || event.target.closest('.player-controls, .player-toggle')) return;
    const box = player.getBoundingClientRect();
    drag = { dx: event.clientX - box.left, dy: event.clientY - box.top, startX: event.clientX, startY: event.clientY, moved: false, pointer: event.pointerId };
  });
  window.addEventListener('pointermove', event => {
    if (!drag || event.pointerId !== drag.pointer) return;
    const x = event.clientX - drag.dx;
    const y = event.clientY - drag.dy;
    if (!drag.moved && Math.abs(event.clientX - drag.startX) + Math.abs(event.clientY - drag.startY) < 4) return;
    if (!drag.moved) { try { head.setPointerCapture(drag.pointer); } catch (error) { /* pointer already gone */ } }
    drag.moved = true;
    player.classList.add('dragging');
    if (narrow()) {
      player.style.top = Math.max(8, Math.min(y, window.innerHeight - player.offsetHeight - 8)) + 'px';
      return;
    }
    layout.x = x;
    layout.y = y;
    place();
  });
  // A drag that started on the song's name is not a click on it.
  let justDragged = false;
  const endDrag = () => {
    if (!drag) return;
    justDragged = drag.moved;
    if (drag.moved && narrow()) {
      const box = player.getBoundingClientRect();
      layout.edge = box.top + box.height / 2 < window.innerHeight / 2 ? 'top' : 'bottom';
      player.style.top = '';
    }
    if (drag.moved) saveLayout();
    drag = null;
    player.classList.remove('dragging');
    place();
  };
  window.addEventListener('pointerup', endDrag);
  window.addEventListener('pointercancel', endDrag);
  // Double-click the bar to send the player back to its corner.
  head.addEventListener('dblclick', event => {
    if (event.target.closest('.player-controls, .player-toggle')) return;
    layout.x = null;
    layout.y = null;
    layout.edge = 'bottom';
    saveLayout();
    place();
  });
  // place() is defined below; it keeps a moved player on screen as it grows.
  if (window.ResizeObserver) new ResizeObserver(() => place()).observe(player);

  // ---------- Controls ----------
  toggleButton.addEventListener('click', () => { minimized = !minimized; render(); });
  sizeButton.addEventListener('click', () => {
    layout.size = layout.size === 'large' ? 'compact' : 'large';
    minimized = false;
    if (layout.size === 'large') queueBox.hidden = false;
    render();
  });
  playButton.addEventListener('click', () => {
    if (isRemote() && playing) { send({ type: 'toggle' }); remote.paused = !remote.paused; render(); return; }
    togglePlay();
  });
  function togglePlay() {
    if (playing && playingWith === 'spotify' && spotify.controller) { spotify.controller.togglePlay(); return; }
    if (playing && playingWith === 'youtube' && youtube.ready) {
      if (youtube.paused) youtube.player.playVideo(); else youtube.player.pauseVideo();
      return;
    }
    const list = current();
    if (list) playIndex(list.at);
  }
  prevButton.addEventListener('click', () => step(-1));
  nextButton.addEventListener('click', () => step(1));
  listButton.addEventListener('click', () => { queueBox.hidden = !queueBox.hidden; minimized = false; render(); });

  player.addEventListener('click', event => {
    const choice = event.target.closest('[data-provider-choice]');
    if (choice) {
      const next = choice.getAttribute('data-provider-choice');
      if (next === provider && (!playing || isRemote() || playingWith === next)) return;
      setProvider(next);
      return;
    }
    if (justDragged) { justDragged = false; if (event.target.closest('.player-head')) return; }
    const song = event.target.closest('[data-open-song]');
    if (song && openSong) { openSong(song.getAttribute('data-open-song')); return; }
    const play = event.target.closest('[data-q-play]');
    if (play) { playIndex(Number(play.getAttribute('data-q-play'))); return; }
    const remove = event.target.closest('[data-q-remove]');
    if (remove) removeAt(Number(remove.getAttribute('data-q-remove')));
  });

  function setProvider(next) {
    provider = next;
    // Picking Spotify again tries it again (signed in since, or on a
    // browser that lets its player see the sign-in).
    if (next === 'spotify') {
      noteSpotifyPreviewOnly(false);
      try { window.sessionStorage.setItem(SPOTIFY_TRY_KEY, '1'); } catch (error) { /* storage can be blocked */ }
    }
    try { window.localStorage.setItem(PROVIDER_KEY, provider); } catch (error) { /* storage can be blocked */ }
    if (isRemote()) { send({ type: 'provider', provider }); render(); return; }
    const list = current();
    const item = list && list.items.find(each => each.k === playing);
    if (item && withWhich(item) !== playingWith) playIndex(list.items.indexOf(item));
    else render();
    if (item && withWhich(item) !== provider) flash(`This song is not on ${PROVIDER_LABELS[provider]} here yet, so it stays on ${PROVIDER_LABELS[withWhich(item)]}.`);
  }

  function removeAt(index) {
    const list = current();
    if (!list || !list.items[index]) return;
    list.items.splice(index, 1);
    if (list.at > index || list.at >= list.items.length) list.at = Math.max(0, list.at - 1);
    save();
    render();
  }

  // Drag a song up or down the list to reorder it.
  let dragFrom = -1;
  queueSearch.addEventListener('input', () => render());
  queueSearch.addEventListener('keydown', event => {
    if (event.key === 'Enter') {
      const first = queue.querySelector('li[data-index]:not([hidden])');
      if (first) { event.preventDefault(); playIndex(Number(first.getAttribute('data-index'))); }
    } else if (event.key === 'Escape' && queueSearch.value) {
      event.preventDefault();
      event.stopPropagation();
      queueSearch.value = '';
      render();
    }
  });

  queue.addEventListener('dragstart', event => {
    const row = event.target.closest('li[data-index]');
    if (!row) return;
    dragFrom = Number(row.getAttribute('data-index'));
    event.dataTransfer.effectAllowed = 'move';
    try { event.dataTransfer.setData('text/plain', String(dragFrom)); } catch (error) { /* old browsers */ }
  });
  queue.addEventListener('dragover', event => { if (dragFrom >= 0) event.preventDefault(); });
  queue.addEventListener('drop', event => {
    event.preventDefault();
    const row = event.target.closest('li[data-index]');
    const list = current();
    if (!row || !list || dragFrom < 0) return;
    const to = Number(row.getAttribute('data-index'));
    const [moved] = list.items.splice(dragFrom, 1);
    list.items.splice(to, 0, moved);
    dragFrom = -1;
    save();
    render();
  });
  queue.addEventListener('dragend', () => { dragFrom = -1; });

  function open(list) {
    store.current = list.id;
    if (!list.temp) lastSaved = list.id;
    save();
  }

  select.addEventListener('change', () => {
    const list = store.lists.find(each => each.id === select.value);
    if (list) open(list);
    render();
  });

  // "Now playing" becomes a saved playlist under its own name.
  function keep(name) {
    const list = current();
    if (!list || !list.temp) return list;
    list.temp = false;
    list.id = newId();
    list.name = uniqueName(name || list.name, list);
    open(list);
    return list;
  }
  // Naming "Now playing" saves it; naming a saved playlist renames it.
  function commitName(force) {
    const list = current();
    const name = nameInput.value.trim();
    if (!list) return;
    if (!name) { nameInput.value = list.name; return; }
    if (list.temp) {
      if (!force && name === list.name) return;
      keep(name);
      flash(`Saved as “${current().name}”.`);
    } else if (name !== list.name) {
      list.name = uniqueName(name, list);
      save();
      flash(`Renamed to “${list.name}”.`);
    }
    render();
  }
  function editName() {
    queueBox.hidden = false;
    minimized = false;
    renaming = true;
    render();
    nameInput.focus();
    nameInput.select();
  }
  keepButton.addEventListener('click', () => commitName(true));
  nameInput.addEventListener('keydown', event => {
    event.stopPropagation();
    if (event.key === 'Enter') { event.preventDefault(); commitName(true); nameInput.blur(); }
    else if (event.key === 'Escape') { event.preventDefault(); const list = current(); nameInput.value = list ? list.name : ''; nameInput.blur(); }
  });
  nameInput.addEventListener('blur', () => { commitName(false); renaming = false; render(); });
  renameButton.addEventListener('click', editName);

  $('playlist-new').addEventListener('click', () => {
    const list = newList('New playlist');
    lastSaved = list.id;
    editName();
  });

  // Deleting asks once more on the button itself rather than in a dialog.
  const deleteButton = $('playlist-delete');
  let deleteArmed = 0;
  deleteButton.addEventListener('click', () => {
    const list = current();
    if (!list) return;
    if (!deleteArmed) {
      deleteButton.textContent = 'Sure?';
      deleteArmed = setTimeout(() => { deleteArmed = 0; deleteButton.textContent = 'Delete'; }, 3000);
      return;
    }
    clearTimeout(deleteArmed);
    deleteArmed = 0;
    deleteButton.textContent = 'Delete';
    store.lists = store.lists.filter(each => each !== list);
    store.current = store.lists.length ? store.lists[0].id : '';
    if (list.items.some(item => item.k === playing)) {
      if (isRemote()) send({ type: 'stop' });
      else { stopLocal(); playing = ''; noteResume(); }
    }
    save();
    render();
    flash(`Deleted “${list.name}”.`);
  });

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (error) { return false; }
  }

  // A share link names each song by its Spotify or Apple Music id and
  // opens on the explore page, which knows every song.
  $('playlist-share').addEventListener('click', async () => {
    const list = current();
    if (!list || !list.items.length) { flash('Add some songs first.'); return; }
    const keys = list.items.map(item => item.k.replace(':', '')).join('.');
    const url = new URL('explore.html?view=player', location.href).href + SHARE_PREFIX + encodeURIComponent(list.name) + '~' + keys;
    flash(await copy(url) ? `Link to “${list.name}” copied. Anyone who opens it gets a copy of this playlist.` : 'Could not copy the link.');
  });

  // The Spotify desktop app takes pasted song links straight into a playlist.
  $('playlist-spotify').addEventListener('click', async () => {
    const list = current();
    const links = list ? list.items.filter(item => item.s).map(item => 'https://open.spotify.com/track/' + item.s) : [];
    if (!links.length) { flash('None of these songs has a Spotify link yet.'); return; }
    const missing = list.items.length - links.length;
    flash(await copy(links.join('\n'))
      ? `Copied ${links.length} Spotify links${missing ? ` (${missing} not on Spotify)` : ''}. In the Spotify desktop app, open a playlist and paste.`
      : 'Could not copy the links.');
  });

  $('playlist-export').addEventListener('click', () => {
    const list = current();
    if (!list) return;
    const blob = new Blob([JSON.stringify({ name: list.name, items: list.items }, null, 2)], { type: 'application/json' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = (list.name.replace(/[^\w\- ]+/g, '').trim() || 'playlist') + '.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  importInput.addEventListener('change', async () => {
    const file = importInput.files && importInput.files[0];
    importInput.value = '';
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      const items = dedupe(Array.isArray(data.items) ? data.items : []);
      if (!items.length) throw new Error('no songs');
      const list = newList(String(data.name || file.name.replace(/\.json$/i, '')), items);
      lastSaved = list.id;
      queueBox.hidden = false;
      render();
      flash(`Imported “${list.name}”: ${items.length} songs.`);
    } catch (error) {
      flash('That file is not a playlist exported from here.');
    }
  });

  // A song's YouTube video: from the YouTube Music or YouTube ids the data
  // carries per song, or, for a one-song release, its watch link.
  function youtubeId(version, index, count) {
    const by = version.trackIdsBy || {};
    const id = (by.youtubeMusic || [])[index] || (by.youtube || [])[index];
    if (id) return id;
    if (count !== 1) return '';
    const links = version.links || {};
    for (const url of [links.youtubeMusic, links.youtube]) {
      const match = /[?&]v=([\w-]{11})/.exec(url || '') || /youtu\.be\/([\w-]{11})/.exec(url || '');
      if (match) return match[1];
    }
    return '';
  }

  // ---------- Cast and AirPlay ----------
  // The music plays inside Spotify's, Apple's or YouTube's own players, which
  // a site cannot cast. This says how to, for the device in hand.
  function device() {
    const ua = navigator.userAgent || '';
    const ios = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    const android = /Android/.test(ua);
    const chromium = Boolean(window.chrome) || /Chrome|CriOS|Edg\//.test(ua);
    const mac = /Macintosh|Mac OS X/.test(ua) && !ios;
    return { ios, android, chromium, mac };
  }
  function castSteps() {
    const { ios, android, chromium, mac } = device();
    const steps = [];
    if (ios) steps.push(['AirPlay', 'Open Control Center, press and hold the music card, tap the AirPlay icon and pick a speaker or TV.']);
    if (android) steps.push(['Cast', 'In Chrome, tap ⋮ → Cast… and pick your device; or use Quick Settings → Cast / Smart View.']);
    if (mac) steps.push(['AirPlay', 'Control Center (menu bar) → Sound → choose an AirPlay speaker or Apple TV. All of the Mac’s sound goes there.']);
    if (chromium && !ios && !android) steps.push(['Chromecast', 'Chrome menu ⋮ → Cast… → choose a device; under Sources pick Cast tab. This works with Spotify, Apple Music and YouTube.']);
    if (!steps.length) steps.push(['Cast or AirPlay', 'Use your device’s sound output or screen casting settings to send this tab’s sound to a speaker or TV.']);
    return steps;
  }
  function renderCast() {
    const onYouTube = provider === 'youtube';
    castBox.innerHTML = '<div class="cast-head"><strong>Play on a speaker or TV</strong>'
      + '<button type="button" class="cast-close" data-cast-close aria-label="Close">&times;</button></div>'
      + `<p class="cast-best">Best quality: play with YouTube, then use the Cast or AirPlay button in YouTube’s player.${onYouTube ? '' : ' <button type="button" data-cast-youtube>Switch to YouTube</button>'}</p>`
      + '<ul>' + castSteps().map(([name, text]) => `<li><b>${escapeHtml(name)}</b> ${escapeHtml(text)}</li>`).join('') + '</ul>'
      + '<p class="cast-note">Spotify casts from its own app only (Spotify Connect); here it goes by casting the tab or the device’s sound.</p>';
  }
  castOpen.addEventListener('click', () => {
    const show = castBox.hidden;
    if (show) renderCast();
    castBox.hidden = !show;
    castOpen.setAttribute('aria-expanded', String(show));
    if (show) { minimized = false; render(); }
  });
  castBox.addEventListener('click', event => {
    if (event.target.closest('[data-cast-close]')) { castBox.hidden = true; castOpen.setAttribute('aria-expanded', 'false'); return; }
    if (event.target.closest('[data-cast-youtube]')) { setProvider('youtube'); renderCast(); }
  });

  // ---------- Pop-out player ----------
  // `remote` is what a page knows of the pop-out playing for it; it lapses
  // when the pop-out stops answering (closed, or the browser killed it).
  let remote = null;
  // The pop-out holds this lock while it is open, so a page learns the
  // moment it closes. Without Web Locks, its regular state messages stand
  // in for it.
  const LOCK = 'arr-player-popout';
  const locks = navigator.locks && typeof navigator.locks.request === 'function' ? navigator.locks : null;
  function isRemote() { return !POPOUT && Boolean(remote) && (Boolean(locks) || Date.now() - remote.seen < 6000); }
  function send(message) { if (channel) { try { channel.postMessage(message); } catch (error) { /* closed */ } } }
  function stopLocal() { pauseSpotify(); stopApple(); stopYouTube(); }

  // The pop-out tells every page what it is playing.
  let lastBroadcast = '';
  function broadcast(force) {
    if (!POPOUT) return;
    const state = { type: 'state', playing, playingWith, paused: !playing || isPaused(), list: store.current, provider };
    const text = JSON.stringify(state);
    if (!force && text === lastBroadcast) return;
    lastBroadcast = text;
    send(state);
  }
  if (POPOUT) {
    setInterval(() => broadcast(true), 2000);
    if (locks) locks.request(LOCK, () => new Promise(() => {})).catch(() => {});
  }

  // A page controlling the pop-out waits for its lock: once it is free the
  // window has closed (or is reloading, in which case it says so at once).
  // One page then takes the music back and carries on with it.
  let watching = false;
  function watchPopout() {
    if (!locks || watching || POPOUT) return;
    watching = true;
    locks.request(LOCK, async () => {
      if (!remote) return;
      const seen = remote.seen;
      await new Promise(resolve => setTimeout(resolve, 1500));
      if (remote && remote.seen > seen) return 'reloaded';
      if (remote) takeBack();
      return 'closed';
    }).then(outcome => {
      watching = false;
      if (outcome === 'reloaded') watchPopout();
    }).catch(() => { watching = false; });
  }
  function takeBack() {
    remote = null;
    playing = '';
    send({ type: 'took-back' });
    render();
    resume(true);
  }

  function popOut() {
    if (isRemote()) {
      const existing = window.open('', POPOUT_NAME);
      if (existing) existing.focus();
      return;
    }
    // Where the song is goes along, so the pop-out carries on from there.
    if (playing) noteResume(position(), isPaused(), true);
    const win = window.open('listen.html', POPOUT_NAME, 'popup,width=440,height=720');
    if (!win) { flash('Your browser blocked the pop-out window. Allow pop-ups for this site and try again.'); return; }
    stopLocal();
    remote = { playing, playingWith, paused: false, seen: Date.now() };
    render();
  }
  popoutButton.addEventListener('click', popOut);

  if (channel) {
    channel.addEventListener('message', event => {
      const message = event.data || {};
      if (POPOUT) {
        if (message.type === 'ping') broadcast(true);
        else if (message.type === 'play' && message.list) {
          // The page's list goes with the request, ahead of storage events.
          const incoming = { ...message.list, items: dedupe(message.list.items || []) };
          const at = store.lists.findIndex(list => list.id === incoming.id);
          if (at >= 0) store.lists[at] = incoming; else store.lists.push(incoming);
          store.current = incoming.id;
          playIndex(message.index);
        } else if (message.type === 'toggle') togglePlay();
        else if (message.type === 'provider' && PROVIDER_LABELS[message.provider]) setProvider(message.provider);
        else if (message.type === 'stop') { stopLocal(); playing = ''; noteResume(); render(); }
        return;
      }
      if (message.type === 'state') {
        // A song playing here when the pop-out takes over stops here.
        if (!isRemote() && playing) stopLocal();
        remote = { playing: message.playing, playingWith: message.playingWith, paused: message.paused, seen: Date.now() };
        watchPopout();
        playing = message.playing || '';
        playingWith = message.playingWith || '';
        if (message.provider && PROVIDER_LABELS[message.provider]) provider = message.provider;
        if (message.list && store.lists.some(list => list.id === message.list)) store.current = message.list;
        render();
      } else if (message.type === 'took-back') {
        // Another page has the music now.
        remote = null;
        playing = '';
        render();
      } else if (message.type === 'bye' && !locks) {
        // Closed, or only reloading: give it a moment to say hello again.
        setTimeout(() => {
          if (remote && Date.now() - remote.seen > 1500) takeBack();
        }, 2500);
      }
    });
    // Without locks, a pop-out that stops answering is taken as closed.
    if (!locks) setInterval(() => { if (remote && !isRemote()) takeBack(); }, 2000);
  }

  // ---------- Used by the pages ----------
  window.arrPlayer = {
    // The playable songs of one album (one language version of a film) in
    // the discography data, in track order.
    youtubeId,
    // With `keepGaps`, a song that cannot be played stays as null.
    entriesFromVersion(version, album, year, keepGaps) {
      const links = version.links || {};
      const by = version.trackIdsBy || {};
      const ids = provider => by[provider] || (version.trackSource === provider ? version.trackIds || [] : []);
      const spotifyIds = links.spotify ? ids('spotify') : [];
      const appleIds = links.appleMusic ? ids('appleMusic') : [];
      const tracks = version.tracks || [];
      return (version.tracks || []).map((title, index) => {
        const s = spotifyIds[index] || '';
        const a = appleIds[index] || '';
        const v = youtubeId(version, index, tracks.length);
        if (!s && !a && !v) return null;
        return { k: s ? 's:' + s : a ? 'a:' + a : 'v:' + v, t: title, al: album || version.title || '', lg: version.language || '', y: year || '', s, a, au: a ? links.appleMusic : '', v, n: '' };
      }).filter(entry => keepGaps || entry);
    },
    // Bring saved songs' YouTube videos up to date with freshly loaded
    // discography data: a song kept from before a fix (two songs sharing a
    // title, say) would otherwise go on playing the wrong video.
    refreshSongs(data) {
      const videos = new Map();
      const walk = node => {
        if (Array.isArray(node)) { node.forEach(walk); return; }
        if (!node || typeof node !== 'object') return;
        if (Array.isArray(node.tracks) && node.links) {
          for (const entry of window.arrPlayer.entriesFromVersion(node)) if (!entry.k.startsWith('v:') && !videos.get(entry.k)) videos.set(entry.k, entry.v);
        }
        Object.values(node).forEach(value => { if (value && typeof value === 'object') walk(value); });
      };
      walk(data);
      let changed = false;
      for (const list of store.lists) {
        for (const item of list.items) {
          if (!videos.has(item.k) || videos.get(item.k) === (item.v || '')) continue;
          const next = Object.assign({}, item, { v: videos.get(item.k) });
          if (!validItem(next) || item.k === playing) continue;
          item.v = next.v;
          changed = true;
        }
      }
      if (changed) { save(); render(); }
    },
    // Play one song now: it goes into the open list after the current song.
    playNow(item) {
      if (!validItem(item)) return;
      const list = current() || newList('New playlist');
      let index = list.items.findIndex(each => each.k === item.k);
      if (index < 0) {
        const at = list.items.findIndex(each => each.k === playing);
        index = at >= 0 ? at + 1 : list.items.length;
        list.items.splice(index, 0, item);
      }
      playIndex(index);
    },
    // Add songs to the end of a saved playlist; returns how many were new.
    add(items) {
      const before = store.lists.length;
      const list = addTarget();
      const made = store.lists.length > before;
      lastSaved = list.id;
      const have = new Set(list.items.map(item => item.k));
      const fresh = dedupe(items).filter(item => !have.has(item.k));
      list.items.push(...fresh);
      save();
      render();
      const skipped = items.length - fresh.length;
      flash(fresh.length
        ? `Added ${fresh.length === 1 ? `“${fresh[0].t}”` : fresh.length + ' songs'} to “${list.name}”${skipped ? ` (${skipped} already there)` : ''}.${made ? ' Give it a name.' : ''}`
        : `Already in “${list.name}”.`);
      if (made && store.current === list.id) editName();
      return fresh.length;
    },
    // Play a whole list from the top in "Now playing", replacing what was
    // there. "Keep" saves it.
    playAll(name, items) {
      const songs = dedupe(items);
      if (!songs.length) return;
      let list = store.lists.find(each => each.temp);
      if (!list) { list = { id: NOW_ID, name, items: [], at: 0, temp: true }; store.lists.unshift(list); }
      list.name = name;
      list.items = songs;
      list.at = 0;
      store.current = list.id;
      playIndex(0);
    },
    // A shared link: `#playlist=<name>~s<id>.a<id>…`. `resolve` turns a key
    // into a song, so shared songs carry this site's current names.
    openShared(hash, resolve) {
      if (!hash.startsWith(SHARE_PREFIX)) return false;
      const [rawName, rawKeys] = hash.slice(SHARE_PREFIX.length).split('~');
      let name = 'Shared playlist';
      try { name = decodeURIComponent(rawName || '') || name; } catch (error) { /* keep the default */ }
      const items = (rawKeys || '').split('.').map(key => resolve(key.charAt(0) + ':' + key.slice(1))).filter(Boolean);
      if (!items.length) { flash('That shared playlist has no songs this site knows.'); return true; }
      const keys = dedupe(items).map(item => item.k).join(',');
      const same = saved().find(list => list.items.map(item => item.k).join(',') === keys);
      const list = same || newList(name, items);
      open(list);
      queueBox.hidden = false;
      minimized = false;
      render();
      flash(same ? `You already have this playlist: “${list.name}”.` : `Saved “${list.name}” (${list.items.length} songs) to your playlists. Press ▶ to play.`);
      return true;
    },
    onOpenSong(handler) { openSong = handler; render(); },
    // The key of the song loaded in the player, '' when none is.
    nowPlaying() { return playing; },
  };

  // ---------- Moving between pages ----------
  // A click on a link to another of the site's pages, with a song loaded,
  // opens that page in a frame filling the window under the player; links
  // inside it then move the frame along. The address bar follows the page
  // in the frame, and going back past its first page closes the frame
  // again. Nothing loaded: an ordinary link.
  const SITE_PAGE = /\/(index\.html|explore\.html|player\.html)?$/;

  function framedUrl(link) {
    if (!link || link.origin !== location.origin || (link.target && link.target !== '_self') || link.hasAttribute('download')) return '';
    if (!SITE_PAGE.test(link.pathname)) return '';
    // The same page (a #part of it) is not a move.
    if (link.pathname === location.pathname && link.search === location.search) return '';
    // player.html only forwards to the explore page's Player view.
    if (/\/player\.html$/.test(link.pathname)) return link.pathname.replace(/player\.html$/, 'explore.html') + '?view=player' + link.hash;
    return link.href;
  }

  function openFrame(url, push) {
    if (!frame) {
      ownTitle = document.title;
      ownOpenSong = openSong;
      openSong = null;
      frame = document.createElement('iframe');
      frame.className = 'player-frame';
      frame.title = 'Page';
      frame.src = url;
      frame.addEventListener('load', followFrame);
      document.body.appendChild(frame);
      document.documentElement.classList.add('player-shell');
    } else {
      frame.contentWindow.location.href = url;
    }
    if (push) { try { history.pushState({ arrFrame: url }, '', url); } catch (error) { /* file: pages */ } }
    render();
  }

  function closeFrame() {
    if (!frame) return;
    frame.remove();
    frame = null;
    frameWin = null;
    document.documentElement.classList.remove('player-shell');
    document.title = ownTitle;
    openSong = ownOpenSong;
    render();
  }

  // The address bar and the tab's title say which page is showing.
  function followFrame() {
    let win = null;
    try { win = frame && frame.contentWindow; if (win) void win.location.href; } catch (error) { win = null; }
    if (!win) return;
    try { history.replaceState({ arrFrame: win.location.href }, '', win.location.href); } catch (error) { /* file: pages */ }
    try { document.title = win.document.title || ownTitle; } catch (error) { /* not the site's page */ }
  }

  if (!POPOUT) {
    window.arrPlayerShell = {
      // Called by playlist.js in the page loaded into the frame.
      attach(win) {
        if (!frame || win !== frame.contentWindow) return false;
        frameWin = win;
        openSong = null;
        // Links that leave the site open in a new tab, so the music stays.
        win.document.addEventListener('click', event => {
          const link = event.target && event.target.closest ? event.target.closest('a[href]') : null;
          if (link && link.origin !== location.origin && !link.target) link.target = '_blank';
        }, true);
        // The page's own address changes (#filters) show in the address bar.
        ['pushState', 'replaceState'].forEach(name => {
          const original = win.history[name];
          win.history[name] = function () { const result = original.apply(this, arguments); followFrame(); return result; };
        });
        return true;
      },
    };

    document.addEventListener('click', event => {
      if (frame || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (!playing || isRemote()) return;
      const url = framedUrl(event.target.closest && event.target.closest('a[href]'));
      if (!url) return;
      event.preventDefault();
      openFrame(url, true);
    });

    window.addEventListener('popstate', event => {
      const url = event.state && event.state.arrFrame;
      if (frame && !url) closeFrame();
      else if (!frame && url) openFrame(url, false);
    });
  }

  // Another tab changed the playlists: pick up the change.
  window.addEventListener('storage', event => {
    if (event.key !== STORE_KEY) return;
    const fresh = load();
    store.lists = fresh.lists;
    if (!store.lists.some(list => list.id === store.current)) store.current = fresh.current;
    render();
  });

  if (POPOUT) {
    player.classList.add('popout');
    queueBox.hidden = false;
  }
  render();
  noteHeight();
  if (channel && !POPOUT) {
    send({ type: 'ping' });
    setTimeout(() => { if (!isRemote()) resume(); }, 500);
  } else {
    resume(POPOUT);
  }
})();
