// ============================================================================
// A. R. Rahman Discography — App Logic
// ============================================================================

(function () {
  'use strict';

  const DATA_PATH = './dist/discography.json';
  const scriptEl = document.currentScript;

  function normalizeDiscography(data) {
    const categories = Array.isArray(data) ? data : data && data.categories;
    if (!Array.isArray(categories)) {
      throw new Error('Discography data must contain a categories array.');
    }
    return {
      categories,
      quality: data.quality || { missingLinks: [], missingSources: [] },
      generatedAt: (data && data.generatedAt) || '',
    };
  }

  async function loadDiscography() {
    const embedded = document.getElementById('discography-data');
    if (embedded) {
      return normalizeDiscography(JSON.parse(embedded.textContent || '{}'));
    }

    const text = await fetchDiscographyText();
    loadedSignature = textSignature(text);
    return normalizeDiscography(JSON.parse(text));
  }

  async function fetchDiscographyText(options) {
    const baseUrl = scriptEl && scriptEl.src ? scriptEl.src : window.location.href;
    // The host marks every file as fresh for ten minutes; always check with
    // the server so an edit shows on the next load, not ten minutes later.
    const response = await fetch(new URL(DATA_PATH, baseUrl), Object.assign({ cache: 'no-cache' }, options));
    if (!response.ok) {
      throw new Error(`Discography data request failed with HTTP ${response.status}.`);
    }
    return response.text();
  }

  // Cheap fingerprint of the data file, to tell whether a newer one is out.
  let loadedSignature = '';
  function textSignature(text) {
    let hash = 5381;
    for (let i = 0; i < text.length; i++) hash = ((hash << 5) + hash + text.charCodeAt(i)) | 0;
    return `${text.length}:${hash}`;
  }

  // ---------- Staying current without a reload button ----------
  // An installed app has no refresh control and can sit in the background
  // for days. Whenever it comes back to the foreground, check whether the
  // published data changed and, if so, reload — but never while the visitor
  // is in the middle of a search or has the filter sheet open; the check
  // simply runs again the next time the app is opened.
  const REFRESH_CHECK_INTERVAL_MS = 5 * 60 * 1000;
  let lastRefreshCheck = Date.now();

  function isBusy() {
    const search = document.getElementById('search');
    const sheet = document.getElementById('filter-sheet');
    return Boolean((search && search.value) || (sheet && sheet.open)
      || document.querySelector('.cat-pill.active:not([data-cat="all"]), .filter-menu.active'));
  }

  async function refreshIfStale() {
    if (!loadedSignature || document.visibilityState !== 'visible') return;
    if (Date.now() - lastRefreshCheck < REFRESH_CHECK_INTERVAL_MS) return;
    lastRefreshCheck = Date.now();
    try {
      const fresh = textSignature(await fetchDiscographyText({ cache: 'no-store' }));
      if (fresh !== loadedSignature && !isBusy()) window.location.reload();
    } catch (error) {
      // Offline or flaky network: keep showing what we have.
    }
  }

  document.addEventListener('visibilitychange', refreshIfStale);
  window.addEventListener('online', refreshIfStale);

  // On a slow connection the service worker shows its saved copy at once
  // and keeps downloading; it says so here when that download was newer.
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('message', (event) => {
      if (event.data && event.data.type === 'arr-updated' && !isBusy()) window.location.reload();
    });
  }

  function showDataError(error) {
    console.error('Unable to load discography data:', error);
    const empty = document.getElementById('empty');
    if (!empty) return;
    const title = empty.querySelector('.empty-title');
    const detail = title ? title.nextElementSibling : null;
    if (title) title.textContent = 'The archive could not load.';
    if (detail) {
      const reason = error && error.message ? ` (${error.message})` : '';
      detail.textContent = window.location.protocol === 'file:'
        ? 'Serve this folder with python3 -m http.server 8000, then open http://localhost:8000.'
        : `Check your connection and reload the page.${reason}`;
    }
    empty.classList.add('show');
  }

  // ---------- Helpers ----------
  const escapeHtml = (str) => {
    if (str == null) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  };

  const iconSpotify = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11.4" fill="#1DB954"/><path d="M17.82 9.98c-3.13-1.86-7.58-2.03-10.58-1.12-.5.15-1.03-.13-1.18-.63s.13-1.02.63-1.18c3.45-1.05 8.45-.84 12.09 1.32.45.27.6.85.33 1.3-.27.44-.85.58-1.29.31zm-.56 3.02c-.23.38-.72.5-1.1.27-2.61-1.6-6.58-2.07-9.66-1.13-.43.13-.87-.11-1-.53-.13-.42.11-.87.53-1 3.55-1.08 7.94-.56 10.96 1.29.38.23.5.72.27 1.1zm-1.31 2.83c-.18.3-.57.39-.87.21-2.28-1.39-5.16-1.7-8.55-.93-.34.08-.68-.13-.76-.47-.08-.34.13-.68.47-.76 3.73-.85 6.92-.49 9.51 1.09.3.18.39.57.2.86z" fill="#000000"/></svg>`;
  const iconYouTube = `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="1.5" y="5" width="21" height="14" rx="3.2" fill="#FF0000"/><path d="M10 8.65v6.7L15.8 12z" fill="#FFFFFF"/></svg>`;
  const iconYouTubeMusic = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11.4" fill="#ff0033"/><circle cx="12" cy="12" r="8.1" fill="#ff1744"/><circle cx="12" cy="12" r="5.45" fill="none" stroke="#ffffff" stroke-width="1.4"/><path d="M10.2 8.85v6.3L15.65 12z" fill="#ffffff"/></svg>`;
  const iconAppleMusic = `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="1" y="1" width="22" height="22" rx="5" fill="#fa2d55"/><path d="M16.8 5.1v9.8c0 1.55-1.31 2.72-3.02 2.72-1.43 0-2.48-.82-2.48-1.96 0-1.19 1.08-2.05 2.55-2.05.54 0 1.02.12 1.39.33V8.72l-5.35 1.05v6.13c0 1.55-1.31 2.72-3.02 2.72-1.43 0-2.48-.82-2.48-1.96 0-1.19 1.08-2.05 2.55-2.05.54 0 1.02.12 1.39.33V7.95l8.47-1.68z" fill="#ffffff"/></svg>`;
  const iconWeb = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 0 20"/><path d="M12 2a15.3 15.3 0 0 0 0 20"/></svg>`;

  const providers = {
    spotify: {
      label: 'Spotify',
      className: 'spotify',
      icon: iconSpotify,
      search: (q) => 'https://open.spotify.com/search/' + encodeURIComponent('A R Rahman ' + q),
    },
    youtubeMusic: {
      label: 'YouTube Music',
      className: 'ytmusic',
      icon: iconYouTubeMusic,
      search: (q) => 'https://music.youtube.com/search?q=' + encodeURIComponent('A R Rahman ' + q),
    },
    youtube: {
      label: 'YouTube',
      className: 'youtube',
      icon: iconYouTube,
      search: (q) => 'https://www.youtube.com/results?search_query=' + encodeURIComponent('A R Rahman ' + q),
    },
    appleMusic: {
      label: 'Apple Music',
      className: 'apple',
      icon: iconAppleMusic,
      search: (q) => 'https://music.apple.com/us/search?term=' + encodeURIComponent('A R Rahman ' + q),
    },
    web: {
      label: 'Web',
      className: 'web',
      icon: iconWeb,
      search: (q) => 'https://www.google.com/search?q=' + encodeURIComponent('A R Rahman ' + q + ' official article'),
    },
  };

  const providerOrder = ['spotify', 'youtubeMusic', 'appleMusic', 'youtube'];

  // A film still to come has no album to search for: a search for its bare
  // title only finds other people's songs, so it shows its own links or none.
  const PENDING_SUBSECTION_IDS = new Set(['forthcoming', 'announced', 'no-updates']);

  function renderProviderLinks(query, links = {}, providerIds = providerOrder, directOnly = false) {
    return providerIds.map((providerId) => {
      const provider = providers[providerId];
      if (!provider) return '';
      const directUrl = links && links[providerId];
      if (!directUrl && (directOnly || !provider.search)) return '';
      const href = directUrl || provider.search(query);
      const mode = directUrl ? 'Open' : 'Search';
      return `<a class="provider-link ${provider.className} ${directUrl ? '' : 'generated'}" href="${escapeHtml(href)}" target="_blank" rel="noopener" title="${mode} ${provider.label}: ${escapeHtml(query)}" aria-label="${mode} ${provider.label}: ${escapeHtml(query)}">
        ${provider.icon}
      </a>`;
    }).join('');
  }

  // ---------- Highlight matches ----------
  let currentQuery = '';
  const highlight = (text) => {
    if (!currentQuery) return escapeHtml(text);
    const esc = escapeHtml(text);
    try {
      const re = new RegExp('(' + currentQuery.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'gi');
      return esc.replace(re, '<mark>$1</mark>');
    } catch (e) {
      return esc;
    }
  };

  // ---------- Render film entries (multi-language) ----------
  const langLabels = { t: 'Tamil', te: 'Telugu', h: 'Hindi', m: 'Malayalam', o: 'Other' };

  function legacyVersions(film) {
    return ['t','te','h','m','o'].reduce((versions, key) => {
      if (!film[key]) return versions;
      const parts = film[key].split('•');
      versions.push({
        language: langLabels[key],
        title: (parts[0] || film[key]).trim(),
        date: (parts[1] || '').trim(),
      });
      return versions;
    }, []);
  }

  function languageKey(language) {
    const value = (language || 'Version').toString().trim().toLowerCase();
    if (!value) return 'version';
    if (value.includes('tamil')) return 'tamil';
    if (value.includes('telugu')) return 'telugu';
    if (value.includes('hindi')) return 'hindi';
    if (value.includes('malayalam')) return 'malayalam';
    if (value.includes('kannada')) return 'kannada';
    if (value.includes('other')) return 'other';
    return value.replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'version';
  }

  function languageLabel(key) {
    const labels = {
      tamil: 'Tamil',
      telugu: 'Telugu',
      hindi: 'Hindi',
      malayalam: 'Malayalam',
      kannada: 'Kannada',
      other: 'Other',
      version: 'Version',
    };
    return labels[key] || key.split('-').map(part => part.charAt(0).toUpperCase() + part.slice(1)).join(' ');
  }

  function langClass(language) {
    return 'lang-' + languageKey(language);
  }

  function collectLanguages(sections) {
    const labels = new Map();
    sections.forEach(section => {
      (section.subsections || []).forEach(subsection => {
        (subsection.items || []).forEach(item => {
          if (item.type === 'film' || subsection.type === 'films') {
            const versions = Array.isArray(item.versions) ? item.versions : legacyVersions(item);
            versions.forEach(version => {
              if (!version.language && isLanguageless(version.title)) return;
              const key = languageKey(version.language || 'Version');
              if (!labels.has(key)) labels.set(key, languageLabel(key));
            });
          }
          (item.singles || []).forEach(single => {
            if (!single.language) return;
            const key = languageKey(single.language);
            if (!labels.has(key)) labels.set(key, languageLabel(key));
          });
        });
      });
    });

    const priority = ['tamil', 'telugu', 'hindi', 'malayalam', 'kannada', 'other', 'version'];
    const priorityLanguages = priority
      .filter(key => labels.has(key))
      .map(key => ({ id: key, label: labels.get(key) }));
    const remainingLanguages = Array.from(labels.entries())
      .filter(([key]) => !priority.includes(key))
      .map(([id, label]) => ({ id, label }));
    return priorityLanguages.concat(remainingLanguages);
  }

  const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

  function ordinal(day) {
    if (day % 100 >= 11 && day % 100 <= 13) return `${day}th`;
    const suffix = { 1: 'st', 2: 'nd', 3: 'rd' }[day % 10] || 'th';
    return `${day}${suffix}`;
  }

  // Source dates are dd-mm-yyyy; display them as "May 1st 2026".
  function formatDisplayDate(date) {
    const match = /^(\d{2})-(\d{2})-(\d{4})$/.exec((date || '').toString().trim());
    if (!match) return date || '';
    const day = parseInt(match[1], 10);
    const month = parseInt(match[2], 10);
    if (!day || day > 31 || !month || month > 12) return date;
    return `${MONTH_NAMES[month - 1]} ${ordinal(day)} ${match[3]}`;
  }

  function releaseYear(date, fallback) {
    const match = /(19|20)\d{2}/.exec((date || '').toString());
    if (match) return match[0];
    return (fallback || '').toString().trim();
  }

  function collectYears(sections) {
    const years = new Set();
    sections.forEach(section => {
      (section.subsections || []).forEach(subsection => {
        (subsection.items || []).forEach(item => {
          if (item.type === 'film' || subsection.type === 'films') {
            const versions = Array.isArray(item.versions) ? item.versions : legacyVersions(item);
            versions.forEach(version => {
              const year = releaseYear(version.date, item.year || item.y);
              if (year) years.add(year);
            });
          } else {
            const year = releaseYear(item.date, item.year || item.y);
            if (year) years.add(year);
          }
          (item.singles || []).forEach(single => {
            const year = releaseYear(single.date, item.year || item.y);
            if (year) years.add(year);
          });
        });
      });
    });
    return Array.from(years).sort().reverse();
  }

  // ---------- Extras rows ----------
  // Besides its soundtrack albums a film's tile can list a background score,
  // an instrumental album or a dialogues album. Such a row is marked by a
  // suffix on its title: "Padaiyappa (Background Score)". Keep in step with
  // version_kind() in scripts/build.py.
  const EXTRA_TITLE_PATTERN = /\s*[\(\[]\s*(background score|original score|score|bgm|instrumentals?|dialogues?)\s*[\)\]]\s*$/i;
  const EXTRA_KINDS = {
    score: { label: 'BGM', name: 'Background score', search: 'background score' },
    instrumental: { label: 'Instrumental', name: 'Instrumental album', search: 'instrumental' },
    dialogues: { label: 'Dialogues', name: 'Dialogues album', search: 'dialogues' },
  };

  // A background score or instrumental album has no words, so no language.
  function isLanguageless(title) {
    const kind = versionKind(title);
    return kind === 'score' || kind === 'instrumental';
  }

  function versionKind(title) {
    const match = EXTRA_TITLE_PATTERN.exec(title || '');
    if (!match) return '';
    const word = match[1].toLowerCase();
    if (word.indexOf('instrumental') === 0) return 'instrumental';
    if (word.indexOf('dialogue') === 0) return 'dialogues';
    return 'score';
  }

  function baseTitle(title) {
    return (title || '').replace(EXTRA_TITLE_PATTERN, '').trim();
  }

  function filmProviderQuery(title, language) {
    const usefulLanguage = language && language !== 'Other' && language !== 'Version' ? language : '';
    const kind = versionKind(title);
    return [baseTitle(title), usefulLanguage, kind ? EXTRA_KINDS[kind].search : ''].filter(Boolean).join(' ');
  }

  // ---------- Credits (performers, songs, director) ----------
  const CREDITS_SHOWN = 4;
  const creditsStore = [];

  function creditText(target) {
    return [].concat(target.artists || [], target.tracks || [], target.lyricists || []).join(' ');
  }

  // The address of one song on the album a track list came from.
  function trackUrl(target, index) {
    const id = (target.trackIds || [])[index];
    const links = target.links || {};
    if (!id) return '';
    if (target.trackSource === 'spotify') return 'https://open.spotify.com/track/' + encodeURIComponent(id);
    if (target.trackSource === 'appleMusic' && links.appleMusic) {
      return links.appleMusic.split('?')[0] + '?i=' + encodeURIComponent(id);
    }
    return '';
  }

  // Performers and songs across all of an entry's albums, de-duplicated.
  // "sources" remembers, per song, each album it is on (a film's language
  // version) and the song's own link there, so a search hit can say which
  // language a song belongs to and open it directly.
  // A film's singles join the songs of its albums, each once per language.
  function mergeCredits(targets, singles) {
    const merged = { artists: [], tracks: [], lyricists: [], sources: {} };
    ['artists', 'tracks', 'lyricists'].forEach(key => {
      const seen = new Set();
      targets.forEach(target => (target[key] || []).forEach((value, index) => {
        const entry = key === 'tracks' ? playable(target)[index] : null;
        const id = value.toLowerCase();
        if (!seen.has(id)) { seen.add(id); merged[key].push(value); }
        if (key === 'tracks') {
          (merged.sources[id] = merged.sources[id] || []).push({
            label: target.language || '',
            provider: target.trackSource || '',
            url: trackUrl(target, index),
            play: entry ? rememberPlay([entry]) : -1,
          });
        }
      }));
    });
    const add = (list, value) => {
      if (!list.some(each => each.toLowerCase() === value.toLowerCase())) list.push(value);
    };
    (singles || []).forEach(single => {
      (single.artists || []).forEach(name => add(merged.artists, name));
      (single.tracks || []).forEach((track, index) => {
        const name = singleTitle(track);
        const known = merged.tracks.find(each => singleTitle(each).toLowerCase() === name.toLowerCase());
        if (!known) merged.tracks.push(name);
        const id = (known || name).toLowerCase();
        const sources = merged.sources[id] = merged.sources[id] || [];
        const url = trackUrl(single, index);
        const same = sources.find(source => url && source.url === url);
        if (same) { same.label = same.label || single.language || ''; return; }
        if (sources.some(source => (!single.language || source.label === single.language) && (source.url || source.play >= 0))) return;
        const entry = playable(single)[index];
        sources.push({ label: single.language || '', provider: single.trackSource || '', url, play: entry ? rememberPlay([entry]) : -1 });
      });
    });
    return merged;
  }

  // ---------- Playing here ----------
  // Songs the in-page player (playlist.js) can play, kept out of the DOM;
  // buttons point at a list of them by index.
  const playStore = [];
  function rememberPlay(entries) {
    playStore.push(entries);
    return playStore.length - 1;
  }

  // Each album's songs as the player wants them, by track position (a
  // song the player cannot play is an empty place).
  const playableCache = new WeakMap();
  function playable(target, album, year) {
    if (!playableCache.has(target)) {
      playableCache.set(target, window.arrPlayer
        ? window.arrPlayer.entriesFromVersion(target, album || target.title, year || target.year || releaseYear(target.date, ''), true)
        : []);
    }
    return playableCache.get(target);
  }

  // ▶ and + for a whole album, before its provider links.
  function renderPlayButtons(target, label, year) {
    const entries = playable(target, label, year).filter(Boolean);
    if (!entries.length) return '';
    const index = rememberPlay(entries);
    const what = escapeHtml(`${label} (${entries.length} ${entries.length === 1 ? 'song' : 'songs'})`);
    return `<button type="button" class="play-here" data-play-list="${index}" data-play-name="${escapeHtml(label)}" title="Play ${what} here" aria-label="Play ${what} here">▶</button>`
      + `<button type="button" class="play-add" data-add-list="${index}" title="Add ${what} to your playlist" aria-label="Add ${what} to your playlist">+</button>`;
  }

  // Song lists are kept out of the DOM; entries point at them by index.
  function registerCredits(credits) {
    creditsStore.push(credits);
    return creditsStore.length - 1;
  }

  function renderCredits(director, credits) {
    const parts = [];
    if (director) parts.push(`Dir. ${escapeHtml(director)}`);
    if (credits.artists.length) {
      const shown = credits.artists.slice(0, CREDITS_SHOWN).map(escapeHtml).join(', ');
      const more = credits.artists.length - CREDITS_SHOWN;
      parts.push(shown + (more > 0 ? ` +${more}` : ''));
    }
    const line = parts.length ? `<div class="entry-credits">${parts.join(' · ')}</div>` : '';
    // Filled in while searching: the songs and performers the query matched.
    return line + '<div class="entry-match" hidden></div>';
  }

  // The badge that starts a film row: its language, or for an extras row
  // what it is ("BGM"), with the language added only when it is ambiguous.
  function renderVersionBadge(title, language, kindCounts) {
    const kind = versionKind(title);
    if (!kind) return `<span class="lang ${escapeHtml(langClass(language))}">${escapeHtml(language)}</span>`;
    const info = EXTRA_KINDS[kind];
    const text = kindCounts[kind] > 1 && language ? `${language} · ${info.label}` : info.label;
    return `<span class="lang lang-extra" title="${escapeHtml(language ? info.name + ' · ' + language : info.name)}">${escapeHtml(text)}</span>`;
  }

  // ---------- Singles ----------
  // Songs a label puts out on their own ("Jee Ley (From \"Moonwalk\")") are
  // linked to their film instead of standing alone in the archive. The card
  // carries one row for all of them; the row opens a sheet that lists each
  // single with its links.
  const singlesStore = [];

  function singleTitle(title) {
    return (title || '')
      // The quoted film name may hold brackets of its own:
      // [From "Inji Vellam (Hindi)"].
      .replace(/\s*[(\[]\s*from\s*["“][^"”]*["”]\s*[)\]]/ig, '')
      .replace(/\s*[(\[]\s*from\s+[^)\]]*[)\]]/ig, '')
      .replace(/\s+-\s+from\s+["“].*$/i, '')
      .replace(/\s*\[[^\]]*\]/g, '')
      .trim() || title || '';
  }

  function renderSinglesRow(filmTitle, singles, providerIds) {
    if (!Array.isArray(singles) || !singles.length) return '';
    const languages = Array.from(new Set(singles.map(single => single.language).filter(Boolean)));
    // Rendered now, while the card's section is the render context.
    singlesStore.push({ filmTitle, html: singles.map(single => renderSingleRow(single, providerIds)).join('') });
    const count = `${singles.length} ${singles.length === 1 ? 'single' : 'singles'}`;
    const keys = Array.from(new Set(singles.filter(single => single.language).map(single => languageKey(single.language))));
    const years = Array.from(new Set(singles.map(single => releaseYear(single.date || '', '')).filter(Boolean)));
    const search = singles.map(single => [single.language, single.title, single.date, formatDisplayDate(single.date || ''), creditText(single)].join(' ')).join(' ').toLowerCase();
    return `<button class="entry-version singles-row" type="button" data-singles="${singlesStore.length - 1}" data-single-languages="${escapeHtml(keys.join(' '))}" data-single-years="${escapeHtml(years.join(' '))}" data-search="${escapeHtml(search)}" aria-haspopup="dialog" aria-label="${escapeHtml(`${count} from ${filmTitle}`)}">
      <span class="lang lang-extra">Singles</span>
      <span class="version-title singles-summary">${escapeHtml(count)}${languages.length ? `<span class="singles-langs"> · ${escapeHtml(languages.join(', '))}</span>` : ''}</span>
      <span class="singles-open" aria-hidden="true">›</span>
    </button>`;
  }

  // Saved songs are listed under their film, so the player is told its name
  // before anything else asks for a single's songs.
  function nameSingles(film, filmTitle) {
    (film.singles || []).forEach(single => playable(single, filmTitle, releaseYear(single.date, film.year)));
  }

  function renderSingleRow(single, providerIds) {
    const title = singleTitle(single.title);
    const language = single.language || '';
    const date = single.date ? formatDisplayDate(single.date) : '';
    return `<li class="single-item">
      <div class="single-main">
        <span class="single-title">${escapeHtml(title)}</span>
        <span class="single-meta">${language ? `<span class="lang ${escapeHtml(langClass(language))}">${escapeHtml(language)}</span>` : ''}${date ? `<span class="single-date">${escapeHtml(date)}</span>` : ''}</span>
      </div>
      <div class="single-actions">${renderPlayButtons(single, `${title}${language ? ' · ' + language : ''}`, '')}${renderProviderLinks(filmProviderQuery(title, language), single.links, single.providers || providerIds)}${renderSuggestEdit(single.title || title, language, single)}</div>
    </li>`;
  }

  function renderFilmEntry(film, idx, subsectionProviders) {
    const versions = Array.isArray(film.versions) ? film.versions : legacyVersions(film);
    if (!versions.length) return '';

    // The tile is named after the film, even when its first row is an extra.
    const primaryVersion = versions.find(version => !versionKind(version.title)) || versions[0];
    const primaryTitle = baseTitle(primaryVersion.title);
    // How many languages each kind of extra comes in: a lone score needs no
    // language on its badge, three instrumental albums do.
    const kindCounts = {};
    versions.forEach(version => {
      const kind = versionKind(version.title);
      if (kind) kindCounts[kind] = (kindCounts[kind] || 0) + 1;
    });
    const languageKeys = versions.filter(version => version.language || !isLanguageless(version.title))
      .map(version => languageKey(version.language || 'Version'))
      .concat((film.singles || []).filter(single => single.language).map(single => languageKey(single.language)));
    const uniqueLanguageKeys = Array.from(new Set(languageKeys));

    // searchable text (used for filter): titles, languages, dates, notes,
    // the director, and every performer and song on each language's album.
    const director = film.director || '';
    const searchText = (
      versions.map(v => [v.language, v.title, v.date, formatDisplayDate(v.date), creditText(v)].join(' ')).join(' ')
      + ' ' + (film.singles || []).map(single => [single.language, single.title, creditText(single)].join(' ')).join(' ')
      + ' ' + (film.note || '') + ' ' + (film.year || film.y || '') + ' ' + director
    ).toLowerCase();
    const entryMeta = ((film.note || '') + ' ' + (film.year || film.y || '') + ' ' + director).toLowerCase();
    nameSingles(film, primaryTitle);
    const credits = mergeCredits(versions, film.singles);

    const yearStr = film.year || film.y || '';
    const noteHtml = film.note ? `<div class="entry-note">${highlight(film.note)}</div>` : '';

    const versionsHtml = versions.map((version) => {
      const title = version.title || '';
      const date = version.date || '';
      const versionLanguage = version.language || 'Version';
      const rowLanguage = !version.language && isLanguageless(title) ? '' : languageKey(versionLanguage);
      const versionSearch = [versionLanguage, title, date, formatDisplayDate(date), creditText(version)].join(' ').toLowerCase();
      const versionYear = releaseYear(date, film.year || film.y);
      return `<div class="entry-version" data-language="${escapeHtml(rowLanguage)}" data-year="${escapeHtml(versionYear)}" data-search="${escapeHtml(versionSearch)}">
        ${renderVersionBadge(title, rowLanguage === '' ? '' : versionLanguage, kindCounts)}
        <span class="version-title${baseTitle(title) === primaryTitle ? ' same-title' : ''}">${highlight(title)}</span>
        <span class="version-actions">${renderPlayButtons(version, title + (version.language ? ' · ' + version.language : ''), versionYear)}${renderProviderLinks(filmProviderQuery(title, version.language), version.links, version.providers || film.providers || subsectionProviders)}${renderSuggestEdit(title, version.language || '', version)}</span>
      </div>`;
    }).join('');

    const art = versions.map(version => version.art || '').find(Boolean) || film.art || '';
    return `<div class="entry" data-credits="${registerCredits(credits)}" data-search="${escapeHtml(searchText)}" data-entry-meta="${escapeHtml(entryMeta)}" data-languages="${escapeHtml(uniqueLanguageKeys.join(' '))}">
      ${art ? `<img class="entry-art" loading="lazy" alt="" src="${escapeHtml(art)}">` : ''}
      <div class="entry-body">
        <div class="entry-top">
          <div class="entry-title">${highlight(primaryTitle)}</div>
          <div class="entry-year">${yearStr}</div>
        </div>
        <div class="entry-versions">
          ${versionsHtml}
          ${renderSinglesRow(primaryTitle, film.singles, film.providers || subsectionProviders)}
        </div>
        ${renderCredits(director, credits)}
        ${noteHtml}
      </div>
    </div>`;
  }

  // ---------- Render compact list items (everything except films) ----------
  function renderListItem(item, subsectionProviders, forthcoming, pending = forthcoming) {
    const title = item.title || '';
    const date = item.date || '';
    const year = item.year || item.y || '';
    const note = item.note || '';
    const meta = year || releaseYear(date, '') || '—';
    const director = item.director || '';
    nameSingles(item, title);
    const credits = mergeCredits([item], item.singles);
    const singlesText = (item.singles || []).map(single => [single.language, single.title, creditText(single)].join(' ')).join(' ');
    const searchText = [title, date, formatDisplayDate(date), year, note, director, creditText(item), singlesText].join(' ').toLowerCase();
    const singlesRow = renderSinglesRow(title, item.singles, item.providers || subsectionProviders);
    const noteHtml = note ? `<div class="entry-note">${highlight(note)}</div>` : '';
    const q = title;
    const entryYear = releaseYear(date, year);
    const art = item.art || '';
    return `<div class="entry" data-credits="${registerCredits(credits)}" data-year="${escapeHtml(entryYear)}" data-search="${escapeHtml(searchText)}">
      ${art ? `<img class="entry-art" loading="lazy" alt="" src="${escapeHtml(art)}">` : ''}
      <div class="entry-body">
        <div class="entry-top">
          <div class="entry-title">${highlight(title)}</div>
          <div class="entry-year">${forthcoming ? `<span class="lang lang-forthcoming">Forthcoming${year ? ' · ' + escapeHtml(String(year)) : ''}</span>` : meta}</div>
          ${suggestable(item.providers || subsectionProviders) ? renderSuggestEdit(title, '', item) : ''}
        </div>
        ${singlesRow ? `<div class="entry-versions">${singlesRow}</div>` : ''}
        ${renderCredits(director, credits)}
        ${noteHtml}
        <div class="entry-actions">
          ${renderPlayButtons(item, title, entryYear)}
          ${renderProviderLinks(q, item.links, item.providers || subsectionProviders, pending)}
        </div>
      </div>
    </div>`;
  }

  // ---------- Render whole sections ----------
  const FULL_DATE_PATTERN = /^(\d{2})-(\d{2})-(\d{4})$/;

  function entrySortKey(item, isFilm) {
    // Comparable release key: yyyymmdd when a full date exists, yyyy0000
    // otherwise. Films sort by their displayed year (the original release),
    // refined by the original release day when a version provides one.
    if (isFilm) {
      const versions = Array.isArray(item.versions) ? item.versions : legacyVersions(item);
      let baseYear = parseInt(item.year || item.y, 10) || 0;
      if (!baseYear) {
        versions.forEach(version => {
          baseYear = Math.max(baseYear, parseInt(releaseYear(version.date, 0), 10) || 0);
        });
      }
      let monthDay = 0;
      versions.forEach(version => {
        const full = FULL_DATE_PATTERN.exec((version.date || '').toString().trim());
        if (full && +full[3] === baseYear) {
          monthDay = Math.max(monthDay, (+full[2]) * 100 + (+full[1]));
        }
      });
      return baseYear * 10000 + monthDay;
    }
    const full = FULL_DATE_PATTERN.exec((item.date || '').toString().trim());
    if (full) return (+full[3]) * 10000 + (+full[2]) * 100 + (+full[1]);
    return (parseInt(releaseYear(item.date, item.year || item.y), 10) || 0) * 10000;
  }

  // Forthcoming work is kept in its own subsection in the data (discovery
  // moves an entry out once it releases), but it is shown at the top of its
  // section's first list, newest first, so it reads as the head of that list.
  // Only forthcoming work with released audio (a single, or a linked album)
  // is shown; the rest has nothing to play yet and stays out of the page.
  const FORTHCOMING_SUBSECTION_IDS = new Set(['forthcoming']);

  const hasLinks = (target) => Object.values((target && target.links) || {}).some(Boolean);

  function hasReleasedAudio(item) {
    return hasLinks(item) || (item.singles || []).length > 0
      || (item.versions || []).some(hasLinks);
  }

  function shownItems(sub) {
    const items = sub.items || [];
    return FORTHCOMING_SUBSECTION_IDS.has(sub.id) ? items.filter(hasReleasedAudio) : items;
  }

  function sortByRelease(items, isFilm) {
    return items.slice().sort((a, b) => entrySortKey(b, isFilm(b)) - entrySortKey(a, isFilm(a)));
  }

  function renderSubsection(sub, forthcoming) {
    const upcoming = forthcoming && forthcoming.items ? forthcoming.items : [];
    if ((!sub.items || sub.items.length === 0) && upcoming.length === 0) return '';
    const isFilm = (item) => item.type === 'film' || sub.type === 'films';
    renderContext.subsection = sub.title || '';
    const sortedItems = sortByRelease(sub.items || [], isFilm);
    let entriesHtml = '';
    if (upcoming.length) {
      renderContext.subsection = forthcoming.title || renderContext.subsection;
      entriesHtml += sortByRelease(upcoming, item => item.type === 'film')
        .map(item => item.type === 'film'
          ? renderFilmEntry(item, null, forthcoming.providers || sub.providers)
          : renderListItem(item, forthcoming.providers || sub.providers, true))
        .join('');
      renderContext.subsection = sub.title || '';
    }
    if (sub.type === 'films') {
      entriesHtml += sortedItems.map(item => renderFilmEntry(item, null, sub.providers)).join('');
    } else {
      entriesHtml += sortedItems.map(item => renderListItem(item, sub.providers, false, PENDING_SUBSECTION_IDS.has(sub.id))).join('');
    }
    const count = (sub.items || []).length + upcoming.length;
    const countText = upcoming.length ? `${count} entries · ${upcoming.length} forthcoming` : `${count} entries`;
    return `<div class="subsection" data-sub-id="${sub.id}">
      <div class="sub-head">
        <span class="sub-title">${escapeHtml(sub.title)}</span>
        <span class="sub-count">${countText}</span>
      </div>
      <div class="grid">
        ${entriesHtml}
      </div>
    </div>`;
  }

  function renderSection(section) {
    // count
    let total = 0;
    section.subsections.forEach(s => total += shownItems(s).length);
    renderContext.category = section.title || '';
    const forthcoming = section.subsections.filter(sub => FORTHCOMING_SUBSECTION_IDS.has(sub.id));
    const lists = section.subsections.filter(sub => !FORTHCOMING_SUBSECTION_IDS.has(sub.id));
    const upcoming = forthcoming.length ? {
      title: forthcoming[0].title,
      providers: forthcoming[0].providers,
      items: forthcoming.flatMap(shownItems),
    } : null;
    const subsHtml = lists.map((sub, i) => renderSubsection(sub, i === 0 ? upcoming : null)).join('');
    return `<section class="section" id="section-${section.id}" data-section-id="${section.id}">
      <div class="section-head">
        <h2 class="section-title">${escapeHtml(section.title)}</h2>
        <div class="section-count">${total} entries</div>
      </div>
      ${section.blurb ? `<p style="color:var(--ink-dim);font-size:14px;max-width:60ch;margin-bottom:20px;line-height:1.6;">${escapeHtml(section.blurb)}</p>` : ''}
      ${subsHtml}
    </section>`;
  }

  function providerIcons(providerIds) {
    return providerIds.map((providerId) => {
      const provider = providers[providerId];
      if (!provider) return '';
      return `<span class="missing-provider ${provider.className}" title="${provider.label}" aria-label="${provider.label}">${provider.icon}</span>`;
    }).join('');
  }

  // ---------- Crowdsourcing ----------
  // Each gap links to a GitHub issue form with the entry already filled in,
  // so adding a link takes a paste and a click, not a JSON edit.
  const REPO_URL = 'https://github.com/veeragoni/arrahman';

  // The four link fields of the suggestion form: form field id, key in the
  // source data, display name, and the hosts whose links belong there.
  const SUGGEST_PROVIDERS = [
    { field: 'spotify', key: 'spotify', name: 'Spotify', hosts: ['open.spotify.com'] },
    { field: 'apple-music', key: 'appleMusic', name: 'Apple Music', hosts: ['music.apple.com'] },
    { field: 'youtube-music', key: 'youtubeMusic', name: 'YouTube Music', hosts: ['music.youtube.com'] },
    { field: 'youtube', key: 'youtube', name: 'YouTube', hosts: ['www.youtube.com', 'youtube.com', 'm.youtube.com', 'youtu.be'] },
  ];

  // The GitHub issue form for one album. Keys are the field ids of
  // .github/ISSUE_TEMPLATE/add-link.yml. ``changes`` holds only what the
  // visitor entered in the suggest sheet on this site. The album's existing
  // links are never sent: GitHub submits a pre-filled value instead of an
  // edit typed over it, so a correction made on GitHub's form is lost.
  function suggestLinkUrl(item, changes) {
    const label = item.label || '';
    const params = new URLSearchParams(Object.assign({
      template: 'add-link.yml',
      title: `Suggestion: ${label}${item.language ? ` (${item.language})` : ''}`,
      entry: label,
      language: item.language || '',
      section: [item.category, item.subsection].filter(Boolean).join(' / '),
    }, changes || {}));
    // Leave empty fields out so the form shows its placeholders.
    Array.from(params.keys()).forEach(key => { if (!params.get(key)) params.delete(key); });
    return `${REPO_URL}/issues/new?${params.toString()}`;
  }

  // Where the entry being rendered is filed, for the pre-filled form.
  const renderContext = { category: '', subsection: '' };
  const EDIT_ICON = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13.5 3.5l3 3L7 16l-3.6.6L4 13z"/></svg>';

  // A small pencil on every album tile (every language row of a film):
  // opens the suggestion form with that album already identified.
  // The suggest sheet only handles the music providers, so an entry that
  // shows none of them (a fan site with just a web link) gets no pencil.
  function suggestable(providerIds) {
    const ids = providerIds || providerOrder;
    return SUGGEST_PROVIDERS.some(provider => ids.indexOf(provider.key) !== -1);
  }

  // Albums the suggest sheet can be opened for; tiles point at them by index.
  const suggestStore = [];
  function registerSuggestion(item) {
    suggestStore.push(item);
    return suggestStore.length - 1;
  }

  function renderSuggestEdit(label, language, target) {
    const item = {
      label,
      language,
      category: renderContext.category,
      subsection: renderContext.subsection,
      date: target.date || '',
      links: target.links || {},
    };
    const name = label + (language ? ` (${language})` : '');
    // The link still works without the sheet (it opens the bare form).
    return `<a class="entry-edit" data-suggest="${registerSuggestion(item)}" href="${escapeHtml(suggestLinkUrl(item))}" target="_blank" rel="noopener" aria-label="Suggest a link or fix for ${escapeHtml(name)}" title="Suggest a link or fix">${EDIT_ICON}</a>`;
  }

  // The loaded sections, so a gap in the report can be traced back to the
  // entry it is about.
  let loadedSections = [];

  // The album a Missing Links / Sources row refers to: the report only
  // carries its position, the links and date live on the entry itself.
  function qualityTarget(item) {
    const section = loadedSections.find(candidate => candidate.id === item.categoryId);
    const subsection = section && (section.subsections || []).find(candidate => candidate.id === item.subsectionId);
    const entry = subsection && (subsection.items || [])[(item.entryIndex || 0) - 1];
    if (!entry) return null;
    const target = item.versionIndex
      ? (entry.versions || [])[item.versionIndex - 1]
      : item.singleIndex ? (entry.singles || [])[item.singleIndex - 1] : entry;
    if (!target || (target.title || '') !== (item.label || '')) return null;
    return {
      links: target.links || {},
      date: target.date || '',
      providers: target.providers || entry.providers || subsection.providers || section.providers || providerOrder,
    };
  }

  // ---------- Missing Links filters ----------
  // The report can be narrowed by what is missing (a provider, or a source
  // citation), by language and by archive section. Several values in one
  // group widen it (Spotify or Apple Music); groups combine (Tamil and
  // Spotify), so one language's or one provider's gaps can be worked through.
  const QA_SOURCE = 'source';
  const QA_NO_LANGUAGE = 'none';
  const QA_LANGUAGE_ORDER = ['tamil', 'hindi', 'telugu', 'malayalam', 'kannada', 'other'];

  function qualityMissingKeys(item, kind) {
    return kind === 'links' ? (item.missing || []) : [QA_SOURCE];
  }

  function qualityLanguageKey(item) {
    return item.language ? languageKey(item.language) : QA_NO_LANGUAGE;
  }

  function renderQualityFilters(missingLinks, missingSources, sectionTitles) {
    const all = missingLinks.map(item => ({ item, kind: 'links' }))
      .concat(missingSources.map(item => ({ item, kind: 'sources' })));

    const missingValues = providerOrder
      .filter(id => missingLinks.some(item => (item.missing || []).indexOf(id) !== -1))
      .map(id => ({ value: id, label: providers[id].label }));
    if (missingSources.length) missingValues.push({ value: QA_SOURCE, label: 'Source citation' });

    const languageKeys = Array.from(new Set(all.map(({ item }) => qualityLanguageKey(item))));
    const rank = key => {
      const index = QA_LANGUAGE_ORDER.indexOf(key);
      return key === QA_NO_LANGUAGE ? 1000 : (index === -1 ? 500 : index);
    };
    languageKeys.sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
    const languageValues = languageKeys.map(key => ({
      value: key,
      label: key === QA_NO_LANGUAGE ? 'No language' : languageLabel(key),
    }));

    const sectionValues = Array.from(new Set(all.map(({ item }) => item.categoryId).filter(Boolean)))
      .map(id => ({ value: id, label: sectionTitles.get(id) || id }));

    const group = (dimension, title, values) => values.length < 2 ? '' : `
      <div class="qa-filter-group" role="group" aria-label="Filter by ${escapeHtml(title.toLowerCase())}">
        <span class="qa-filter-label">${escapeHtml(title)}</span>
        ${values.map(({ value, label }) =>
          `<button class="qa-chip" type="button" data-qa-dim="${dimension}" data-qa-value="${escapeHtml(value)}" aria-pressed="false">${escapeHtml(label)}<span class="qa-chip-count"></span></button>`
        ).join('')}
      </div>`;

    return `<div class="qa-filters" id="qa-filters">
      ${group('missing', 'Missing', missingValues)}
      ${group('language', 'Language', languageValues)}
      ${group('section', 'Section', sectionValues)}
      <div class="qa-filter-status">
        <span class="qa-filter-summary" aria-live="polite"></span>
        <button class="qa-clear" type="button" hidden>Clear filters</button>
      </div>
    </div>`;
  }

  function renderQualityItem(item, kind) {
    const label = item.label || 'Untitled';
    const language = item.language ? ` · ${item.language}` : '';
    const year = item.year || '—';
    const context = [item.category, item.subsection].filter(Boolean).join(' / ');
    const target = qualityTarget(item) || { links: {}, date: '', providers: item.missing || providerOrder };
    // Show the entry as its tile does — the links it already has open
    // directly, the missing ones run a search — and name what is missing.
    const missingNames = (item.missing || []).map(id => (providers[id] || {}).label).filter(Boolean).join(', ');
    const icons = `<div class="entry-actions">${renderProviderLinks(filmProviderQuery(label, item.language), target.links, target.providers)}</div>`;
    const missing = kind === 'links'
      ? `${icons}<div class="missing-list source-missing">Missing: ${escapeHtml(missingNames)}</div>`
      : `${icons}<div class="missing-list source-missing">Missing: a source citation</div>`;
    item = Object.assign({}, item, { links: target.links, date: target.date });
    const searchText = [label, language, year, context, (item.missing || []).join(' '), kind].join(' ').toLowerCase();
    // What the report's own filters (and the language / year menus) match on.
    const facets = `data-qa-missing="${escapeHtml(qualityMissingKeys(item, kind).join(' '))}" data-qa-language="${escapeHtml(qualityLanguageKey(item))}" data-qa-section="${escapeHtml(item.categoryId || '')}" data-year="${escapeHtml(String(item.year || ''))}"`;
    return `<div class="entry quality-entry" data-search="${escapeHtml(searchText)}" ${facets}>
      <div class="entry-top">
        <div class="entry-title">${highlight(label)}${language ? `<em>${highlight(language)}</em>` : ''}</div>
        <div class="entry-year">${year}</div>
      </div>
      <div class="entry-note">${escapeHtml(context)}</div>
      ${missing}
      <a class="suggest-link" data-suggest="${registerSuggestion(item)}" href="${escapeHtml(suggestLinkUrl(item))}" target="_blank" rel="noopener">${kind === 'links' ? 'Suggest a link' : 'Suggest a source'}</a>
    </div>`;
  }

  function renderQualitySubsection(id, title, items, kind) {
    return `<div class="subsection" data-sub-id="${id}">
      <div class="sub-head">
        <span class="sub-title">${escapeHtml(title)}</span>
        <span class="sub-count" data-total="${items.length}">${items.length} entries</span>
      </div>
      <div class="grid">
        ${items.map(item => renderQualityItem(item, kind)).join('')}
      </div>
    </div>`;
  }

  function renderQualitySection(quality, sections) {
    const missingLinks = quality.missingLinks || [];
    const missingSources = quality.missingSources || [];
    const sectionTitles = new Map(sections.map(section => [section.id, section.title]));
    return `<section class="section data-quality hidden" id="section-data-quality" data-section-id="data-quality">
      <div class="section-head">
        <h2 class="section-title">Missing Links / Sources</h2>
        <div class="section-count">${missingLinks.length + missingSources.length} gaps</div>
      </div>
      <p class="contribute-callout">
        Know one of these? Tap <strong>Suggest a link</strong> on an entry, paste the Spotify, Apple Music or YouTube link, and submit — no coding needed, just a free GitHub account. A link that checks out is published automatically. The pencil on any card in the archive does the same for corrections and release dates.
        Comfortable with JSON? <a href="${REPO_URL}#contributing" target="_blank" rel="noopener">Edit the data directly</a>.
      </p>
      ${renderQualityFilters(missingLinks, missingSources, sectionTitles)}
      ${renderQualitySubsection('missing-links', 'Missing album / release direct links', missingLinks, 'links')}
      ${renderQualitySubsection('missing-sources', 'Missing source citations', missingSources, 'sources')}
    </section>`;
  }

  // ---------- Mount ----------
  function mount(discography) {
  const sections = discography.categories;
  loadedSections = sections;
  const quality = discography.quality || { missingLinks: [], missingSources: [] };
  const main = document.getElementById('main');
  const empty = document.getElementById('empty');
  const dataUpdated = document.getElementById('data-updated');
  if (dataUpdated && discography.generatedAt) {
    dataUpdated.textContent = `Data current as of ${formatDisplayDate(discography.generatedAt)}.`;
  }
  const sectionsHtml = sections.map(renderSection).join('') + renderQualitySection(quality, sections);
  // Insert before empty state
  main.insertAdjacentHTML('afterbegin', sectionsHtml);

  // ---------- Build category nav ----------
  const catsContainer = document.getElementById('cats');
  const languageContainer = document.getElementById('languages');
  const stickyBar = document.querySelector('.search-bar');
  const cats = [{ id: 'all', label: 'All' }]
    .concat(sections.map(s => ({ id: s.id, label: s.title })))
    .concat([{ id: 'data-quality', label: 'Missing Links / Sources' }]);
  // The tab row uses short names so it fits on one line; headings and the
  // phone filter sheet keep the full ones.
  const SHORT_LABELS = { films: 'Films', nonfilm: 'Non-film', ads: 'Ads & ringtones', noncreative: 'Other work', videos: 'Videos', 'new-releases': 'Latest', fans: 'Fan sites', 'data-quality': 'Missing links' };
  catsContainer.innerHTML = cats.map((c, i) =>
    `<button class="cat-pill ${i === 0 ? 'active' : ''}" type="button" data-cat="${c.id}" title="${escapeHtml(c.label)}" aria-pressed="${i === 0 ? 'true' : 'false'}">${escapeHtml(SHORT_LABELS[c.id] || c.label)}</button>`
  ).join('');
  const languages = [{ id: 'all', label: 'Language' }].concat(collectLanguages(sections));
  // Language is a pull-down menu (a native select), like the year filter.
  languageContainer.innerHTML = languages.map(language =>
    `<option value="${escapeHtml(language.id)}">${escapeHtml(language.label)}</option>`
  ).join('');
  const yearSelect = document.getElementById('years');
  const years = ['all'].concat(collectYears(sections));
  yearSelect.innerHTML = years.map(year =>
    `<option value="${escapeHtml(year)}">${year === 'all' ? 'Year' : escapeHtml(year)}</option>`
  ).join('');

  // ---------- Filter sheet (phones) ----------
  const sheet = document.getElementById('filter-sheet');
  const sheetSections = document.getElementById('sheet-sections');
  const sheetLanguages = document.getElementById('sheet-languages');
  const sheetYears = document.getElementById('sheet-years');
  const CHECK_ICON = '<svg class="sheet-check" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3.5 9.5 3.5 3.5 7.5-8"/></svg>';
  sheetSections.innerHTML = cats.map((c, i) => {
    // "All" counts the archive itself, not the Missing Links report that
    // lists the same entries a second time.
    const count = c.id === 'all'
      ? main.querySelectorAll('.section:not(#section-data-quality) .entry').length
      : main.querySelectorAll(`#section-${c.id} .entry`).length;
    return `<button class="sheet-row ${i === 0 ? 'active' : ''}" type="button" data-cat="${escapeHtml(c.id)}" aria-pressed="${i === 0 ? 'true' : 'false'}">
      <span>${c.id === 'all' ? 'All sections' : escapeHtml(c.label)}</span>
      <span class="sheet-row-count">${count}</span>${CHECK_ICON}
    </button>`;
  }).join('');
  sheetLanguages.innerHTML = languages.map((language, i) =>
    `<button class="sheet-chip ${i === 0 ? 'active' : ''}" type="button" data-language="${escapeHtml(language.id)}" aria-pressed="${i === 0 ? 'true' : 'false'}">${language.id === 'all' ? 'All' : escapeHtml(language.label)}</button>`
  ).join('');
  sheetYears.innerHTML = years.map(year =>
    `<option value="${escapeHtml(year)}">${year === 'all' ? 'Any year' : escapeHtml(year)}</option>`
  ).join('');

  // ---------- Collapsible sections ----------
  function setCollapsed(box, collapsed) {
    box.classList.toggle('collapsed', collapsed);
    const head = box.querySelector(':scope > .section-head, :scope > .sub-head');
    if (head) head.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  }

  function expandAncestors(el) {
    const subsection = el.closest('.subsection');
    if (subsection) setCollapsed(subsection, false);
    const section = el.closest('.section');
    if (section) setCollapsed(section, false);
  }

  document.querySelectorAll('.section-head, .sub-head').forEach(head => {
    head.setAttribute('role', 'button');
    head.setAttribute('tabindex', '0');
    head.setAttribute('aria-expanded', 'true');
  });

  function toggleCollapseFromEvent(e) {
    const head = e.target.closest('.section-head, .sub-head');
    if (!head || !main.contains(head)) return false;
    const box = head.closest('.section, .subsection');
    if (!box) return false;
    setCollapsed(box, !box.classList.contains('collapsed'));
    return true;
  }

  main.addEventListener('click', (e) => {
    toggleCollapseFromEvent(e);
  });
  main.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    if (e.target.closest('.section-head, .sub-head') && toggleCollapseFromEvent(e)) {
      e.preventDefault();
    }
  });

  function setActiveCategoryButton(categoryId) {
    document.querySelectorAll('.cat-pill').forEach(pill => {
      const isActive = pill.getAttribute('data-cat') === categoryId;
      pill.classList.toggle('active', isActive);
      pill.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    });
    sheetSections.querySelectorAll('.sheet-row').forEach(row => {
      const isActive = row.getAttribute('data-cat') === categoryId;
      row.classList.toggle('active', isActive);
      row.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    });
  }

  function setActiveLanguageButton(languageId) {
    languageContainer.value = languageId;
    languageContainer.classList.toggle('active', languageId !== 'all');
    sheetLanguages.querySelectorAll('.sheet-chip').forEach(chip => {
      const isActive = chip.getAttribute('data-language') === languageId;
      chip.classList.toggle('active', isActive);
      chip.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    });
  }

  // ---------- Stats ----------
  const countSectionEntries = (section) =>
    (section.subsections || []).reduce((count, subsection) => count + shownItems(subsection).length, 0);

  const splitStatIds = (value) =>
    (value || '').split(',').map(id => id.trim()).filter(Boolean);

  function computeStats() {
    const categoryCounts = new Map();
    const subsectionCounts = new Map();
    let total = 0;

    sections.forEach(section => {
      const sectionTotal = countSectionEntries(section);
      categoryCounts.set(section.id, sectionTotal);
      // Fan sites are pointers to other people's collections, not works.
      if (section.id !== 'fans') total += sectionTotal;
      (section.subsections || []).forEach(subsection => {
        subsectionCounts.set(subsection.id, shownItems(subsection).length);
      });
    });

    document.querySelectorAll('.stat-num').forEach(statEl => {
      if (statEl.dataset.statTotal === 'true') {
        statEl.textContent = total;
        return;
      }

      const categoryTotal = splitStatIds(statEl.dataset.statCategories)
        .reduce((sum, id) => sum + (categoryCounts.get(id) || 0), 0);
      const subsectionTotal = splitStatIds(statEl.dataset.statSubsections)
        .reduce((sum, id) => sum + (subsectionCounts.get(id) || 0), 0);
      statEl.textContent = categoryTotal + subsectionTotal;
    });

    document.getElementById('match-count').textContent = total;
  }
  computeStats();

  // ---------- Filter / Search ----------
  const searchInput = document.getElementById('search');
  const clearBtn = document.getElementById('clear');
  const countEl = document.getElementById('match-count');
  const resultNav = document.getElementById('result-nav');
  const resultPrev = document.getElementById('result-prev');
  const resultNext = document.getElementById('result-next');
  const resultPosition = document.getElementById('result-position');
  let activeCat = 'all';
  let activeLang = 'all';
  let activeYear = 'all';
  let activeResultIndex = -1;
  let visibleResults = [];

  // Cache entries and subsections for fast filtering
  const allEntries = Array.from(document.querySelectorAll('.entry'));
  // Every word the archive has, for a search word that matches nothing as
  // typed: "amrutha" finds Amritha, "bomay" Bombay (search.js).
  const fuzzy = window.arrSearch
    ? window.arrSearch.dictionary(allEntries.map(el => (el.getAttribute('data-search') || '') + ' ' + (el.getAttribute('data-entry-meta') || '')))
    : null;
  const allSubsections = Array.from(document.querySelectorAll('.subsection'));
  const allSections = Array.from(document.querySelectorAll('.section'));

  // Missing Links filters: a set of chosen values per group.
  const qaFilters = { missing: new Set(), language: new Set(), section: new Set() };
  const qaPanel = document.getElementById('qa-filters');
  const qaEntries = allEntries.filter(el => el.classList.contains('quality-entry'));
  const qaEntryValues = new Map(qaEntries.map(el => [el, {
    missing: (el.getAttribute('data-qa-missing') || '').split(' ').filter(Boolean),
    language: [el.getAttribute('data-qa-language') || ''],
    section: [el.getAttribute('data-qa-section') || ''],
  }]));
  const qaActive = () => Object.values(qaFilters).some(set => set.size > 0);

  // A gap matches when, in every group with a choice made, it has one of
  // the chosen values. The language and year menus above apply here too.
  // `skipGroup` leaves one group out, to count what each of its chips
  // would show.
  function qaMatches(el, skipGroup) {
    const values = qaEntryValues.get(el);
    if (!values) return false;
    if (activeLang !== 'all' && values.language[0] !== activeLang) return false;
    if (activeYear !== 'all' && (el.getAttribute('data-year') || '') !== activeYear) return false;
    return Object.keys(qaFilters).every(group => {
      const chosen = qaFilters[group];
      return group === skipGroup || chosen.size === 0 || values[group].some(value => chosen.has(value));
    });
  }

  function syncQaFilters() {
    if (!qaPanel) return;
    qaPanel.querySelectorAll('.qa-chip').forEach(chip => {
      const group = chip.getAttribute('data-qa-dim');
      const value = chip.getAttribute('data-qa-value');
      const pressed = qaFilters[group].has(value);
      const count = qaEntries.filter(el => qaEntryValues.get(el)[group].indexOf(value) !== -1 && qaMatches(el, group)).length;
      chip.classList.toggle('active', pressed);
      chip.setAttribute('aria-pressed', pressed ? 'true' : 'false');
      chip.disabled = count === 0 && !pressed;
      chip.querySelector('.qa-chip-count').textContent = count;
    });
    const shown = qaEntries.filter(el => !el.classList.contains('hidden')).length;
    const narrowed = shown !== qaEntries.length;
    qaPanel.querySelector('.qa-filter-summary').textContent = narrowed ? `Showing ${shown} of ${qaEntries.length} gaps` : '';
    qaPanel.querySelector('.qa-clear').hidden = !qaActive();
    document.querySelectorAll('#section-data-quality .sub-count').forEach(countEl => {
      const total = Number(countEl.getAttribute('data-total')) || 0;
      const visible = countEl.closest('.subsection').querySelectorAll('.entry:not(.hidden)').length;
      countEl.textContent = narrowed ? `${visible} of ${total} entries` : `${total} entries`;
    });
  }

  function toggleQaFilter(group, value) {
    const chosen = qaFilters[group];
    if (!chosen) return;
    if (chosen.has(value)) chosen.delete(value);
    else chosen.add(value);
    applyFilter();
  }

  function clearQaFilters() {
    Object.values(qaFilters).forEach(set => set.clear());
  }

  if (qaPanel) {
    qaPanel.addEventListener('click', (e) => {
      const chip = e.target.closest('.qa-chip');
      if (chip) {
        toggleQaFilter(chip.getAttribute('data-qa-dim'), chip.getAttribute('data-qa-value'));
        return;
      }
      if (e.target.closest('.qa-clear')) {
        clearQaFilters();
        applyFilter();
      }
    });
  }

  function rowMatchesFilters(row) {
    const rowLanguage = row.getAttribute('data-language');
    const matchesLanguage = activeLang === 'all' || rowLanguage === '' || rowLanguage === activeLang;
    const matchesYear = activeYear === 'all' || row.getAttribute('data-year') === activeYear;
    return matchesLanguage && matchesYear;
  }

  // The singles row matches when any single is in the chosen language and
  // year; it stays hidden otherwise, like a version row.
  function singlesRowMatches(row) {
    const languages = (row.getAttribute('data-single-languages') || '').split(' ');
    const years = (row.getAttribute('data-single-years') || '').split(' ');
    return (activeLang === 'all' || languages.indexOf(activeLang) !== -1)
      && (activeYear === 'all' || years.indexOf(activeYear) !== -1);
  }

  function syncVersionRows(el) {
    const versionRows = Array.from(el.querySelectorAll('.entry-version[data-language]'));
    const singlesRow = el.querySelector('.singles-row');
    let singlesVisible = false;
    if (singlesRow) {
      singlesVisible = singlesRowMatches(singlesRow);
      singlesRow.classList.toggle('hidden', !singlesVisible);
    }
    if (!versionRows.length) {
      // A forthcoming film has no album rows, but its singles have languages.
      if (singlesVisible && (activeLang !== 'all' || activeYear !== 'all')) return true;
      if (activeLang !== 'all') return false;
      return activeYear === 'all' || (el.getAttribute('data-year') || '') === activeYear;
    }

    // A score or instrumental row (no language) is shown with its card but
    // does not by itself make the card match a language.
    let visibleRows = 0;
    versionRows.forEach(row => {
      const matches = rowMatchesFilters(row);
      row.classList.toggle('hidden', !matches);
      if (matches && (activeLang === 'all' || row.getAttribute('data-language') !== '')) visibleRows++;
    });

    if (activeLang === 'all' && activeYear === 'all') {
      if (singlesRow) singlesRow.classList.remove('hidden');
      return true;
    }
    return visibleRows > 0 || singlesVisible;
  }

  function entrySearchText(el) {
    if (activeLang === 'all' && activeYear === 'all') return el.getAttribute('data-search') || '';

    const versionRows = Array.from(el.querySelectorAll('.entry-version[data-language]'));
    if (!versionRows.length) return el.getAttribute('data-search') || '';
    const matchingRows = versionRows.filter(rowMatchesFilters);
    const singlesRow = el.querySelector('.singles-row');
    if (singlesRow && singlesRowMatches(singlesRow)) matchingRows.push(singlesRow);
    if (!matchingRows.length) return '';
    return (
      matchingRows.map(row => row.getAttribute('data-search') || row.textContent || '').join(' ') +
      ' ' +
      (el.getAttribute('data-entry-meta') || '')
    ).toLowerCase();
  }

  function syncResultNav() {
    const hasScopedResults = visibleResults.length > 0 && (currentQuery || activeCat !== 'all' || activeLang !== 'all' || activeYear !== 'all');
    resultNav.hidden = !hasScopedResults;
    resultPrev.disabled = !hasScopedResults || visibleResults.length <= 1;
    resultNext.disabled = !hasScopedResults || visibleResults.length <= 1;
    resultPosition.textContent = hasScopedResults && activeResultIndex >= 0
      ? `${activeResultIndex + 1} / ${visibleResults.length}`
      : '—';
  }

  function setActiveResult(index, shouldScroll) {
    allEntries.forEach(el => el.classList.remove('active-result'));

    if (index < 0 || visibleResults.length === 0) {
      activeResultIndex = -1;
      syncResultNav();
      return;
    }

    activeResultIndex = ((index % visibleResults.length) + visibleResults.length) % visibleResults.length;
    const activeResult = visibleResults[activeResultIndex];
    activeResult.classList.add('active-result');
    syncResultNav();

    if (shouldScroll) {
      expandAncestors(activeResult);
      activeResult.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  function navigateResults(delta) {
    if (visibleResults.length === 0 || resultNav.hidden) return;
    const nextIndex = activeResultIndex < 0 ? 0 : activeResultIndex + delta;
    setActiveResult(nextIndex, true);
  }

  function applyFilter(options = {}) {
    const previousActive = activeResultIndex >= 0 ? visibleResults[activeResultIndex] : null;
    const query = searchInput.value.trim().toLowerCase();
    const previousQuery = currentQuery;
    currentQuery = query;
    // An exact phrase wins when anything contains it ("jai ho" finds the
    // song, not every entry with "jai" and "ho" somewhere). Otherwise every
    // word must match somewhere in the entry: "shreya tamil 2010".
    let terms = searchTerms(query);
    if (terms.length > 1 && allEntries.some(el => (el.getAttribute('data-search') || '').indexOf(query) !== -1)) {
      terms = [query];
    }
    // A word nothing contains is read as the archive's likeliest word for
    // it ("amruta" as "amritha"), and the count says so.
    const corrected = [];
    const variants = terms.map(term => {
      if (!fuzzy || term.length < 3 || allEntries.some(el => (el.getAttribute('data-search') || '').indexOf(term) !== -1)) return [term];
      const [best] = fuzzy.closest(term, 1);
      if (!best) return [term];
      corrected.push(best);
      return [best];
    });
    activeTerms = [].concat(...variants);
    let visibleCount = 0;

    // First pass: entries
    allEntries.forEach(el => {
      const matchesLanguage = qaEntryValues.has(el) ? qaMatches(el) : syncVersionRows(el);
      const text = entrySearchText(el);
      const matchesQuery = variants.every(words => words.some(word => text.indexOf(word) !== -1));
      if (matchesLanguage && matchesQuery) {
        el.classList.remove('hidden');
        visibleCount++;
      } else {
        el.classList.add('hidden');
      }
    });

    // Hide subsections with no visible entries
    allSubsections.forEach(sub => {
      const visibleEntries = sub.querySelectorAll('.entry:not(.hidden)').length;
      sub.classList.toggle('hidden', visibleEntries === 0);
    });

    // Filter by category and hide sections with no visible content
    allSections.forEach(sec => {
      const sid = sec.getAttribute('data-section-id');
      const catMatch = sid === 'data-quality'
        ? activeCat === sid
        : (activeCat === 'all' || activeCat === sid);
      const hasVisible = sec.querySelectorAll('.subsection:not(.hidden)').length > 0;
      sec.classList.toggle('hidden', !catMatch || !hasVisible);
    });

    // Recount only entries in visible sections.
    visibleCount = 0;
    allSections.forEach(sec => {
      if (sec.classList.contains('hidden')) return;
      visibleCount += sec.querySelectorAll('.entry:not(.hidden)').length;
    });

    countEl.textContent = visibleCount;
    const matchLabel = document.getElementById('match-label');
    matchLabel.textContent = (visibleCount === 1 ? 'entry' : 'entries') + (corrected.length ? ` for “${corrected.join(' ')}”` : '');
    matchLabel.title = corrected.length ? `No exact match, so showing the closest: ${corrected.join(', ')}` : '';
    clearBtn.hidden = (!query && activeCat === 'all' && activeLang === 'all' && activeYear === 'all' && !qaActive());
    syncQaFilters();
    syncSearchField();
    syncFilterButton(visibleCount);
    visibleResults = allEntries.filter(el => {
      if (el.classList.contains('hidden')) return false;
      const section = el.closest('.section');
      return section && !section.classList.contains('hidden');
    });

    if (visibleResults.length > 0 && (query || activeCat !== 'all' || activeLang !== 'all' || activeYear !== 'all')) {
      const retainedIndex = previousActive ? visibleResults.indexOf(previousActive) : -1;
      const nextIndex = retainedIndex >= 0 ? retainedIndex : 0;
      setActiveResult(nextIndex, Boolean(options.scrollToFirst && query && query !== previousQuery));
    } else {
      setActiveResult(-1, false);
    }

    // empty state
    const allHidden = !Array.from(document.querySelectorAll('.section')).some(s => !s.classList.contains('hidden'));
    empty.classList.toggle('show', allHidden && (query || activeCat !== 'all' || activeLang !== 'all' || activeYear !== 'all'));

    // While searching, surface matches hidden inside collapsed boxes.
    if (query) {
      allSections.forEach(sec => {
        if (!sec.classList.contains('hidden') && sec.querySelector('.entry:not(.hidden)')) setCollapsed(sec, false);
      });
      allSubsections.forEach(sub => {
        if (!sub.classList.contains('hidden') && sub.querySelector('.entry:not(.hidden)')) setCollapsed(sub, false);
      });
    }

    // re-highlight: requires re-render of visible matches. For perf, only highlight on query change.
    if (query) {
      reHighlight(query);
    } else {
      removeHighlights();
      showCreditMatches([]);
    }
  }

  // Highlight: walk through visible entries' relevant text nodes and wrap matches in <mark>
  // The terms the current search is matching on (one phrase, or its words).
  let activeTerms = [];

  function searchTerms(query) {
    return (query || '').toLowerCase().split(/\s+/).filter(Boolean);
  }

  // Show which songs and performers a search hit when they are not already
  // on the card, so a match on a track name is never a mystery.
  const MATCHES_SHOWN = 4;
  const TRACK_PROVIDER_NAMES = { spotify: 'Spotify', appleMusic: 'Apple Music' };

  function trackLink(text, track, source) {
    if (source.play >= 0) {
      const what = escapeHtml(`${track}${source.label ? ' (' + source.label + ')' : ''}`);
      return `<button type="button" class="match-track" data-play-one="${source.play}" title="Play ${what} here" aria-label="Play ${what} here">${escapeHtml(text)}</button>`
        + `<button type="button" class="match-add" data-add-list="${source.play}" title="Add ${what} to your playlist" aria-label="Add ${what} to your playlist">+</button>`;
    }
    const where = [source.label, TRACK_PROVIDER_NAMES[source.provider]].filter(Boolean).join(', ');
    const title = `Play ${track}${where ? ' (' + where + ')' : ''}`;
    return `<a class="match-track" href="${escapeHtml(source.url)}" target="_blank" rel="noopener" title="${escapeHtml(title)}" aria-label="${escapeHtml(title)}">${escapeHtml(text)}</a>`;
  }

  // One matched song. On a single album the name itself opens the song and
  // its language follows; a song on several language albums lists each
  // language as its own link, so the right version is one tap away.
  function renderTrackHit(track, sources) {
    const labelled = sources.filter(source => source.label);
    if (labelled.length > 1) {
      const versions = labelled.map(source => (
        source.url || source.play >= 0 ? trackLink(source.label, track, source) : `<span class="match-lang">${escapeHtml(source.label)}</span>`
      )).join(' ');
      return `♪ ${escapeHtml(track)} ${versions}`;
    }
    const source = sources[0] || {};
    const name = source.url || source.play >= 0 ? trackLink(track, track, source) : escapeHtml(track);
    return `♪ ${name}${source.label ? ` <span class="match-lang">${escapeHtml(source.label)}</span>` : ''}`;
  }

  function showCreditMatches(terms) {
    const words = terms.filter(term => term.length >= 2);
    allEntries.forEach(el => {
      const box = el.querySelector('.entry-match');
      if (!box) return;
      const credits = creditsStore[el.getAttribute('data-credits')];
      const hits = [];
      if (words.length && credits && !el.classList.contains('hidden')) {
        const matches = value => words.some(word => value.toLowerCase().indexOf(word) !== -1);
        credits.tracks.filter(matches).forEach(track => hits.push(renderTrackHit(track, credits.sources[track.toLowerCase()] || [])));
        credits.artists.slice(CREDITS_SHOWN).filter(matches).forEach(artist => hits.push(escapeHtml(artist)));
        credits.lyricists.filter(matches).forEach(name => hits.push('Lyrics: ' + escapeHtml(name)));
      }
      box.hidden = hits.length === 0;
      const more = hits.length - MATCHES_SHOWN;
      box.innerHTML = hits.slice(0, MATCHES_SHOWN).join(' · ') + (more > 0 ? ` · +${more} more` : '');
    });
  }

  function reHighlight() {
    removeHighlights();
    const terms = activeTerms.slice();
    showCreditMatches(terms);
    if (!terms.length) return;
    const escaped = terms
      .sort((a, b) => b.length - a.length)
      .map(term => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    const re = new RegExp('(' + escaped.join('|') + ')', 'gi');
    const selectors = '.entry:not(.hidden) .entry-title, .entry:not(.hidden) .entry-note, .entry:not(.hidden) .entry-credits, .entry:not(.hidden) .entry-match, .entry:not(.hidden) .entry-version:not(.hidden) .version-title, .entry:not(.hidden) .missing-list';
    document.querySelectorAll(selectors).forEach(el => {
      // skip if already highlighted
      if (el.querySelector('mark')) return;
      const html = el.innerHTML;
      // Only highlight text not inside tags. Simple approach: split on tags.
      const parts = html.split(/(<[^>]+>)/g);
      const newHtml = parts.map(p => {
        if (p.startsWith('<')) return p;
        return p.replace(re, '<mark>$1</mark>');
      }).join('');
      el.innerHTML = newHtml;
    });
  }

  function removeHighlights() {
    document.querySelectorAll('mark').forEach(m => {
      const parent = m.parentNode;
      if (!parent) return;
      while (m.firstChild) parent.insertBefore(m.firstChild, m);
      parent.removeChild(m);
      parent.normalize();
    });
  }

  // The clear-text button inside the field shows only while there is text.
  const searchField = document.getElementById('search-field');
  const searchClear = document.getElementById('search-clear');
  const searchKbd = document.getElementById('search-kbd');
  if (searchKbd && !/Mac|iPhone|iPad/.test(navigator.platform || '')) searchKbd.textContent = 'Ctrl K';

  function syncSearchField() {
    const hasValue = searchInput.value.length > 0;
    searchClear.hidden = !hasValue;
    searchField.classList.toggle('has-value', hasValue);
  }

  searchClear.addEventListener('click', () => {
    searchInput.value = '';
    applyFilter();
    searchInput.focus();
  });

  // Debounce search
  let searchTimer = null;
  searchInput.addEventListener('input', () => {
    syncSearchField();
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(() => applyFilter({ scrollToFirst: true }), 100);
  });

  function resetFilters() {
    searchInput.value = '';
    activeCat = 'all';
    activeLang = 'all';
    clearQaFilters();
    setActiveCategoryButton(activeCat);
    setActiveLanguageButton(activeLang);
    setYear('all', { apply: false });
    applyFilter();
  }

  function setYear(year, { apply = true } = {}) {
    activeYear = year || 'all';
    yearSelect.value = activeYear;
    sheetYears.value = activeYear;
    yearSelect.classList.toggle('active', activeYear !== 'all');
    if (apply) applyFilter({ scrollToFirst: !sheet.open });
  }

  function setLanguage(language) {
    activeLang = language || 'all';
    setActiveLanguageButton(activeLang);
    applyFilter({ scrollToFirst: !sheet.open });
  }

  clearBtn.addEventListener('click', resetFilters);

  function selectCategory(cat) {
    activeCat = cat;
    setActiveCategoryButton(activeCat);
    applyFilter();
    // Scroll to section
    if (cat !== 'all') {
      const target = document.getElementById('section-' + cat);
      if (target) {
        setCollapsed(target, false);
        const stickyOffset = stickyBar ? stickyBar.offsetHeight + 24 : 120;
        const top = target.getBoundingClientRect().top + window.pageYOffset - stickyOffset;
        window.scrollTo({ top, behavior: 'smooth' });
      }
    } else {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }

  catsContainer.addEventListener('click', (e) => {
    const btn = e.target.closest('.cat-pill');
    if (btn) selectCategory(btn.getAttribute('data-cat'));
  });

  languageContainer.addEventListener('change', () => setLanguage(languageContainer.value));
  yearSelect.addEventListener('change', () => setYear(yearSelect.value));

  // ---------- Filter sheet behaviour ----------
  const filterOpen = document.getElementById('filter-open');
  const filterBadge = document.getElementById('filter-badge');
  const sheetShow = document.getElementById('sheet-show');
  const sheetReset = document.getElementById('sheet-reset');

  function syncFilterButton(visibleCount) {
    const active = [activeCat, activeLang, activeYear].filter(value => value !== 'all').length;
    filterBadge.hidden = active === 0;
    filterBadge.textContent = active;
    filterOpen.classList.toggle('active', active > 0);
    filterOpen.setAttribute('aria-label', active ? `Filters, ${active} active` : 'Filters');
    sheetShow.textContent = `Show ${visibleCount} ${visibleCount === 1 ? 'entry' : 'entries'}`;
    sheetReset.disabled = active === 0 && !searchInput.value;
  }

  function closeSheet({ showResults = false } = {}) {
    if (!sheet.open) return;
    sheet.close();
    // Language and year narrow the list in place; land on the first match.
    if (showResults && activeCat === 'all' && (activeLang !== 'all' || activeYear !== 'all')) {
      applyFilter({ scrollToFirst: true });
    }
  }

  filterOpen.addEventListener('click', () => {
    if (typeof sheet.showModal === 'function') sheet.showModal();
    else sheet.setAttribute('open', '');
  });
  document.getElementById('sheet-done').addEventListener('click', () => closeSheet({ showResults: true }));
  sheetShow.addEventListener('click', () => closeSheet({ showResults: true }));
  sheetReset.addEventListener('click', resetFilters);
  // A tap on the dimmed backdrop lands on the dialog element itself.
  sheet.addEventListener('click', (e) => { if (e.target === sheet) closeSheet(); });

  sheetSections.addEventListener('click', (e) => {
    const row = e.target.closest('.sheet-row');
    if (!row) return;
    sheet.close();
    selectCategory(row.getAttribute('data-cat'));
  });
  sheetLanguages.addEventListener('click', (e) => {
    const chip = e.target.closest('.sheet-chip');
    if (chip) setLanguage(chip.getAttribute('data-language'));
  });
  sheetYears.addEventListener('change', () => setYear(sheetYears.value));

  // ---------- Suggest sheet ----------
  // The pencil on a tile opens this sheet: the album's current links, a
  // field per provider and a Paste button. Editing happens here, on our own
  // page; GitHub then only receives finished values and a tap on Submit.
  const suggestSheet = document.getElementById('suggest-sheet');
  const suggestFields = document.getElementById('suggest-fields');
  const suggestDate = document.getElementById('suggest-date');
  const suggestSource = document.getElementById('suggest-source');
  const suggestGo = document.getElementById('suggest-go');
  const suggestHint = document.getElementById('suggest-hint');
  let suggestItem = null;

  suggestFields.innerHTML = SUGGEST_PROVIDERS.map(provider => `
    <div class="suggest-field">
      <div class="suggest-field-head">
        <label class="suggest-name" for="suggest-${provider.field}">${provider.name}</label>
        <a class="suggest-search" data-search="${provider.field}" href="#" target="_blank" rel="noopener">Find on ${provider.name}
          <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 2.5h5v5M9.5 2.5 3 9"/></svg></a>
      </div>
      <div class="suggest-current" data-current="${provider.field}"></div>
      <input class="suggest-input" id="suggest-${provider.field}" data-field="${provider.field}" type="url" inputmode="url"
        autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="Paste the ${provider.name} link">
    </div>`).join('');

  function providerForUrl(url) {
    let host = '';
    try { host = new URL(url).hostname.toLowerCase(); } catch (error) { return null; }
    return SUGGEST_PROVIDERS.find(provider => provider.hosts.indexOf(host) !== -1) || null;
  }

  function suggestChanges() {
    const changes = {};
    suggestFields.querySelectorAll('.suggest-input').forEach(input => {
      const value = input.value.trim();
      if (value) changes[input.getAttribute('data-field')] = value;
    });
    const date = suggestDate.value.trim();
    if (date && suggestItem && date !== (suggestItem.date || '')) changes['release-date'] = date;
    const source = suggestSource.value.trim();
    if (source) changes.notes = source;
    return changes;
  }

  function syncSuggestGo() {
    const changes = suggestChanges();
    const ready = Object.keys(changes).length > 0;
    suggestGo.href = suggestItem ? suggestLinkUrl(suggestItem, changes) : '#';
    suggestGo.classList.toggle('disabled', !ready);
    suggestGo.setAttribute('aria-disabled', ready ? 'false' : 'true');
  }

  function openSuggest(item) {
    suggestItem = item;
    document.getElementById('suggest-album').textContent =
      item.label + (item.language ? ` · ${item.language}` : '');
    // The same search the tile's provider icon runs when it has no link:
    // find the album there, copy its link, come back and paste.
    const searchQuery = filmProviderQuery(item.label, item.language);
    SUGGEST_PROVIDERS.forEach(provider => {
      const current = (item.links || {})[provider.key] || '';
      suggestFields.querySelector(`[data-search="${provider.field}"]`).href = providers[provider.key].search(searchQuery);
      const box = suggestFields.querySelector(`[data-current="${provider.field}"]`);
      box.innerHTML = current
        ? `Now: <a href="${escapeHtml(current)}" target="_blank" rel="noopener">${escapeHtml(current.replace(/^https?:\/\//, ''))}</a>`
        : 'No link yet — find it, copy its link, then paste it here.';
      const input = document.getElementById(`suggest-${provider.field}`);
      input.value = '';
      input.placeholder = current ? `Paste a new ${provider.name} link to replace it` : `Paste the ${provider.name} link`;
    });
    suggestDate.value = item.date || '';
    suggestSource.value = '';
    suggestHint.textContent = '';
    syncSuggestGo();
    if (typeof suggestSheet.showModal === 'function') suggestSheet.showModal();
    else suggestSheet.setAttribute('open', '');
  }

  // Read the clipboard and put the link in the field of the provider it
  // belongs to. Browsers ask the visitor to allow this the first time.
  document.getElementById('suggest-paste').addEventListener('click', async () => {
    let text = '';
    try {
      text = await navigator.clipboard.readText();
    } catch (error) {
      suggestHint.textContent = 'Could not read the clipboard here. Tap a field and paste into it instead.';
      return;
    }
    const url = (text.match(/https?:\/\/\S+/) || [''])[0];
    const provider = url && providerForUrl(url);
    if (!provider) {
      suggestHint.textContent = url
        ? 'That link is not from Spotify, Apple Music or YouTube.'
        : 'There is no link on the clipboard. Copy the album link first.';
      return;
    }
    const input = document.getElementById(`suggest-${provider.field}`);
    input.value = url;
    input.classList.add('filled');
    setTimeout(() => input.classList.remove('filled'), 900);
    suggestHint.textContent = `Added as the ${provider.name} link.`;
    syncSuggestGo();
  });

  suggestSheet.addEventListener('input', () => {
    suggestHint.textContent = '';
    syncSuggestGo();
  });
  suggestGo.addEventListener('click', (e) => {
    if (suggestGo.classList.contains('disabled')) {
      e.preventDefault();
      suggestHint.textContent = 'Add at least one link, or change the date.';
      return;
    }
    // The link opens GitHub in a new tab; close the sheet behind it.
    setTimeout(() => suggestSheet.close(), 0);
  });
  document.getElementById('suggest-cancel').addEventListener('click', () => suggestSheet.close());
  suggestSheet.addEventListener('click', (e) => { if (e.target === suggestSheet) suggestSheet.close(); });

  main.addEventListener('click', (e) => {
    const trigger = e.target.closest('[data-suggest]');
    if (!trigger || e.metaKey || e.ctrlKey || e.shiftKey) return;
    const item = suggestStore[trigger.getAttribute('data-suggest')];
    if (!item) return;
    e.preventDefault();
    openSuggest(item);
  });

  // ---------- Singles sheet ----------
  const singlesSheet = document.getElementById('singles-sheet');
  const singlesList = document.getElementById('singles-list');
  main.addEventListener('click', (e) => {
    const row = e.target.closest('.singles-row');
    if (!row) return;
    const entry = singlesStore[row.getAttribute('data-singles')];
    if (!entry) return;
    document.getElementById('singles-title').textContent = entry.filmTitle;
    singlesList.innerHTML = entry.html;
    if (typeof singlesSheet.showModal === 'function') singlesSheet.showModal();
    else singlesSheet.setAttribute('open', '');
  });
  singlesSheet.addEventListener('click', (e) => {
    if (e.target === singlesSheet) { singlesSheet.close(); return; }
    // Playing one leaves the sheet, which would cover the player.
    if (e.target.closest('.play-here')) { singlesSheet.close(); return; }
    // A suggestion for one single opens the suggest sheet in its place.
    const trigger = e.target.closest('[data-suggest]');
    if (!trigger || e.metaKey || e.ctrlKey || e.shiftKey) return;
    const item = suggestStore[trigger.getAttribute('data-suggest')];
    if (!item) return;
    e.preventDefault();
    singlesSheet.close();
    openSuggest(item);
  });
  document.getElementById('singles-done').addEventListener('click', () => singlesSheet.close());

  // Drag the grabber down to dismiss.
  const sheetHandle = document.getElementById('sheet-handle');
  let dragStartY = null;
  sheetHandle.addEventListener('pointerdown', (e) => {
    if (e.target.closest('button')) return;
    dragStartY = e.clientY;
    sheetHandle.setPointerCapture(e.pointerId);
    sheet.style.transition = 'none';
  });
  sheetHandle.addEventListener('pointermove', (e) => {
    if (dragStartY === null) return;
    sheet.style.transform = `translateY(${Math.max(0, e.clientY - dragStartY)}px)`;
  });
  function endSheetDrag(e) {
    if (dragStartY === null) return;
    const distance = e.clientY - dragStartY;
    dragStartY = null;
    sheet.style.transition = '';
    sheet.style.transform = '';
    if (distance > 90) closeSheet();
  }
  sheetHandle.addEventListener('pointerup', endSheetDrag);
  sheetHandle.addEventListener('pointercancel', endSheetDrag);

  resultPrev.addEventListener('click', () => navigateResults(-1));
  resultNext.addEventListener('click', () => navigateResults(1));

  // Initial filter pass (no query)
  applyFilter();

  // Keyboard: Cmd/Ctrl+K or / focuses search, and so does simply typing.
  function isEditable(el) {
    if (!el) return false;
    return el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName);
  }

  function focusSearch({ select = false } = {}) {
    searchInput.focus();
    if (select) {
      searchInput.select();
    } else {
      const end = searchInput.value.length;
      searchInput.setSelectionRange(end, end);
    }
  }

  // ---------- Pull down to search (installed app) ----------
  // In the installed app there is no browser pull-to-refresh, so pulling
  // down at the top of the page reveals a hint and, past the threshold,
  // focuses the search field on release. Left off in a browser tab, where
  // that gesture belongs to the browser.
  const isInstalled = (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches)
    || navigator.standalone === true;
  if (isInstalled && 'ontouchstart' in window) {
    const PULL_THRESHOLD = 72;
    const pullHint = document.createElement('div');
    pullHint.className = 'pull-hint';
    pullHint.setAttribute('aria-hidden', 'true');
    pullHint.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><span></span>';
    const pullLabel = pullHint.querySelector('span');
    document.body.appendChild(pullHint);
    let pullStartY = null;
    let pullDistance = 0;

    function renderPull() {
      const armed = pullDistance >= PULL_THRESHOLD;
      const progress = Math.min(pullDistance / PULL_THRESHOLD, 1);
      pullHint.style.opacity = progress;
      // The hint follows the finger with resistance, like a system pull.
      pullHint.style.transform = `translate(-50%, ${Math.min(pullDistance * 0.5, 64) - 48}px)`;
      pullHint.classList.toggle('armed', armed);
      pullLabel.textContent = armed ? 'Release to search' : 'Pull to search';
    }

    function resetPull() {
      pullStartY = null;
      pullDistance = 0;
      pullHint.style.opacity = 0;
      pullHint.style.transform = 'translate(-50%, -48px)';
      pullHint.classList.remove('armed');
    }

    document.addEventListener('touchstart', (e) => {
      const blocked = sheet.open || e.touches.length !== 1 || window.scrollY > 0 || isEditable(document.activeElement);
      pullStartY = blocked ? null : e.touches[0].clientY;
      pullDistance = 0;
    }, { passive: true });

    document.addEventListener('touchmove', (e) => {
      if (pullStartY === null) return;
      // Scrolling down the page (or a second finger) is not a pull.
      if (window.scrollY > 0 || e.touches.length !== 1) { resetPull(); return; }
      pullDistance = Math.max(0, e.touches[0].clientY - pullStartY);
      renderPull();
    }, { passive: true });

    document.addEventListener('touchend', () => {
      const armed = pullStartY !== null && pullDistance >= PULL_THRESHOLD;
      resetPull();
      if (!armed) return;
      // Focus inside the touch handler so the keyboard is allowed to open.
      focusSearch({ select: true });
      if (stickyBar) stickyBar.scrollIntoView({ block: 'start' });
    });
    document.addEventListener('touchcancel', resetPull);
    resetPull();
  }

  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      focusSearch({ select: true });
      return;
    }
    if (e.key === '/' && !isEditable(document.activeElement)) {
      e.preventDefault();
      focusSearch();
      return;
    }
    // Type-to-search: a printable key pressed outside any field moves focus
    // to the search box before the character is inserted, so it lands there.
    // Space is left alone (it scrolls the page and toggles sections).
    if (
      e.key.length === 1 && e.key !== ' '
      && !e.metaKey && !e.ctrlKey && !e.altKey
      && !e.isComposing
      && !isEditable(document.activeElement)
    ) {
      focusSearch();
    }
    if (e.key === 'Enter' && document.activeElement === searchInput && !resultNav.hidden) {
      e.preventDefault();
      navigateResults(e.shiftKey ? -1 : 1);
    }
    if (e.key === 'Escape' && document.activeElement === searchInput) {
      searchInput.value = '';
      applyFilter();
    }
  });
  }

  // ---------- Play here (playlist.js) ----------
  // The player sits at the top centre; once the search bar sticks to the
  // top of the window, it moves down to just below the bar.
  const stickyBar = document.querySelector('.search-bar');
  let playerTopQueued = false;
  function notePlayerTop() {
    playerTopQueued = false;
    if (!stickyBar) return;
    const box = stickyBar.getBoundingClientRect();
    const top = box.top <= 1 ? Math.round(box.bottom) + 8 : 12;
    document.documentElement.style.setProperty('--player-top', top + 'px');
  }
  const queuePlayerTop = () => { if (!playerTopQueued) { playerTopQueued = true; requestAnimationFrame(notePlayerTop); } };
  window.addEventListener('scroll', queuePlayerTop, { passive: true });
  window.addEventListener('resize', queuePlayerTop);
  notePlayerTop();

  document.addEventListener('click', event => {
    const player = window.arrPlayer;
    if (!player) return;
    const one = event.target.closest('[data-play-one]');
    if (one) { player.playNow(playStore[Number(one.getAttribute('data-play-one'))][0]); return; }
    const all = event.target.closest('[data-play-list]');
    if (all) { player.playAll(all.getAttribute('data-play-name') || 'Album', playStore[Number(all.getAttribute('data-play-list'))]); return; }
    const add = event.target.closest('[data-add-list]');
    if (add) player.add(playStore[Number(add.getAttribute('data-add-list'))]);
  });

  // Installable + offline: see sw.js. Skipped for file:// and the
  // single-file dist page, which have no service worker beside them.
  if ('serviceWorker' in navigator && /^https?:$/.test(location.protocol)) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('./sw.js').catch(() => {});
    });
  }

  // ---------- Self-repair ----------
  // The page, the script and the data are fetched separately, and the
  // service worker may answer one of them from its cache while another
  // comes fresh from the network (a slow connection, or a deploy landing
  // mid-load). A newer script on an older page then fails to start. When
  // start-up fails, throw the cached copies away and reload once, so
  // everything is fetched together; only if that fails too is the error
  // shown.
  const REPAIR_FLAG = 'arr-repair-attempted';

  async function repairAndReload() {
    let attempted = true;
    try {
      attempted = sessionStorage.getItem(REPAIR_FLAG) === '1';
      sessionStorage.setItem(REPAIR_FLAG, '1');
    } catch (error) {
      // No session storage: cannot guard against a reload loop, so don't.
    }
    if (attempted || !/^https?:$/.test(location.protocol) || navigator.onLine === false) return false;
    try {
      if (window.caches) {
        const keys = await caches.keys();
        await Promise.all(keys.filter(key => key.indexOf('arr-shell') === 0).map(key => caches.delete(key)));
      }
    } catch (error) {
      // Reload regardless; the network copy is what we are after.
    }
    window.location.reload();
    return true;
  }

  async function start() {
    try {
      const data = await loadDiscography();
      mount(data);
      if (window.arrPlayer && window.arrPlayer.refreshSongs) window.arrPlayer.refreshSongs(data);
      try { sessionStorage.removeItem(REPAIR_FLAG); } catch (error) { /* nothing to clear */ }
    } catch (error) {
      if (await repairAndReload()) return;
      showDataError(error);
    }
  }

  start();
})();
