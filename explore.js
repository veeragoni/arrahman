/* Explore: the discography as a graph.
 *
 * Films and albums, the people on them (singers, directors), their years
 * and their languages float as labels joined by lines. Each kind of thing
 * has one colour everywhere on the page. Searching finds an album,
 * a song or a person; picking one centres it, draws its songs around it and
 * opens a panel where every song is a direct link to the track.
 *
 * Reads the same dist/discography.json as the archive. No libraries. */
(function () {
  'use strict';

  const DATA_URL = './dist/discography.json';
  // Sections whose entries are albums; the rest (ads, books, institutions)
  // have no songs or performers to connect.
  const ALBUM_CATEGORIES = new Set(['films', 'nonfilm', 'new-releases']);
  const EXTRA_TITLE_PATTERN = /\s*[\(\[]\s*(background score|original score|score|bgm|instrumentals?|dialogues?)\s*[\)\]]\s*$/i;
  const PROVIDERS = [
    ['spotify', 'Spotify'],
    ['appleMusic', 'Apple Music'],
    ['youtubeMusic', 'YouTube Music'],
    ['youtube', 'YouTube'],
  ];
  // The same marks the archive uses for each streaming platform.
  const PROVIDER_ICONS = {
    spotify: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11.4" fill="#1DB954"/><path d="M17.82 9.98c-3.13-1.86-7.58-2.03-10.58-1.12-.5.15-1.03-.13-1.18-.63s.13-1.02.63-1.18c3.45-1.05 8.45-.84 12.09 1.32.45.27.6.85.33 1.3-.27.44-.85.58-1.29.31zm-.56 3.02c-.23.38-.72.5-1.1.27-2.61-1.6-6.58-2.07-9.66-1.13-.43.13-.87-.11-1-.53-.13-.42.11-.87.53-1 3.55-1.08 7.94-.56 10.96 1.29.38.23.5.72.27 1.1zm-1.31 2.83c-.18.3-.57.39-.87.21-2.28-1.39-5.16-1.7-8.55-.93-.34.08-.68-.13-.76-.47-.08-.34.13-.68.47-.76 3.73-.85 6.92-.49 9.51 1.09.3.18.39.57.2.86z" fill="#000000"/></svg>`,
    appleMusic: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="1" y="1" width="22" height="22" rx="5" fill="#fa2d55"/><path d="M16.8 5.1v9.8c0 1.55-1.31 2.72-3.02 2.72-1.43 0-2.48-.82-2.48-1.96 0-1.19 1.08-2.05 2.55-2.05.54 0 1.02.12 1.39.33V8.72l-5.35 1.05v6.13c0 1.55-1.31 2.72-3.02 2.72-1.43 0-2.48-.82-2.48-1.96 0-1.19 1.08-2.05 2.55-2.05.54 0 1.02.12 1.39.33V7.95l8.47-1.68z" fill="#ffffff"/></svg>`,
    youtubeMusic: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11.4" fill="#ff0033"/><circle cx="12" cy="12" r="8.1" fill="#ff1744"/><circle cx="12" cy="12" r="5.45" fill="none" stroke="#ffffff" stroke-width="1.4"/><path d="M10.2 8.85v6.3L15.65 12z" fill="#ffffff"/></svg>`,
    youtube: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="1.5" y="5" width="21" height="14" rx="3.2" fill="#FF0000"/><path d="M10 8.65v6.7L15.8 12z" fill="#FFFFFF"/></svg>`,
  };
  const PROVIDER_NAMES = { spotify: 'Spotify', appleMusic: 'Apple Music', youtubeMusic: 'YouTube Music', youtube: 'YouTube' };
  // A person is always on the graph once they are on this many albums;
  // everyone else appears when one of their albums is opened.
  const BASE_PERSON_ALBUMS = 2;
  const RESULTS_PER_GROUP = 6;
  // While searching, the graph shows at most this many matches, and draws
  // the neighbours of each when there are only a few.
  const GRAPH_MATCHES = 70;
  const GRAPH_MATCHES_NARROW = 12;
  const COMBINED_RESULTS = 40;
  const EXPAND_MATCHES = 4;
  // While searching, the Player lists at most this many of the songs found.
  const TYPED_SONGS = 200;
  // How many shared singers and directors a year or language view draws.
  const HUB_PEOPLE = 36;
  const PERSON_SONGS_SHOWN = 120;
  const COMPOSER_ID = 'p:arrahman';

  // One colour per kind of thing, used for its label on the graph, in the
  // legend and in the panel. Checked for colour-blind separation on the page
  // background; each kind also differs in type (songs italic with a note,
  // years large serif, languages small capitals) so colour is never alone.
  const COLORS = {
    album: '236, 234, 215',
    person: '240, 194, 74',
    director: '255, 111, 92',
    lyricist: '216, 180, 254',
    song: '77, 163, 255',
    year: '224, 106, 208',
    language: '47, 208, 160',
    link: '212, 165, 116',
  };
  const HUBS = new Set(['year', 'language']);

  // The kind a node is coloured and named as: a person is a singer, a
  // lyricist or a director.
  function kindOf(node) {
    return node.type === 'person' ? node.kind : node.type;
  }
  const BODY_FONT = "'Manrope', -apple-system, BlinkMacSystemFont, system-ui, sans-serif";
  const MONO_FONT = "'JetBrains Mono', ui-monospace, monospace";
  const DISPLAY_FONT = "'Fraunces', Georgia, serif";

  const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------- Small helpers ----------
  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  // fold, soundKey and prefixDistance are shared with the discography
  // page (search.js).
  const { fold, soundKey, skeleton, skeletonFor, prefixDistance } = window.arrSearch;

  function slug(text) {
    return fold(text).replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  }

  // "K.S. Chithra" and "K S Chithra" are one person.
  function personKey(name) {
    return fold(name).replace(/[^a-z0-9]/g, '');
  }

  function releaseYear(date, fallback) {
    const match = /(19|20)\d{2}/.exec(String(date || ''));
    return match ? Number(match[0]) : (Number(fallback) || 0);
  }

  function baseTitle(title) {
    return String(title || '').replace(EXTRA_TITLE_PATTERN, '').trim();
  }

  // Deterministic layout: the graph looks the same on every visit.
  function seededRandom(seed) {
    let state = seed >>> 0;
    return function () {
      state = (state + 0x6D2B79F5) >>> 0;
      let t = state;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // ---------- Graph model ----------
  const nodesById = new Map();
  const albums = [];
  const people = [];
  const years = [];
  const languages = [];
  const searchIndex = [];

  function songName(name) {
    const bare = String(name || '')
      .replace(/\s*[\(\[][^\)\]]*\bfrom\b[^\)\]]*[\)\]]/gi, '')
      .replace(/\s+-\s+from\s+.*$/i, '')
      .trim();
    return bare || name;
  }

  // What a single is called without its film and language:
  // 'Ravana Tandavam (From "Ramayana") [TAMIL]' is "Ravana Tandavam".
  function singleName(name) {
    const bare = songName(String(name || '').replace(/\s*[(\[]\s*from\s*["“][^"”]*["”]\s*[)\]]/ig, ''));
    return bare.replace(/\s*\[[^\]]*\]/g, '').trim() || bare;
  }

  function makeNode(id, type, label) {
    const node = { id, type, label, x: 0, y: 0, vx: 0, vy: 0, px: 0, py: 0, size: 12, width: 0, links: [], base: true, phase: nodesById.size * 2.399 };
    nodesById.set(id, node);
    return node;
  }

  // Where one song can be played: every provider its album is on. With the
  // song's id on a provider the link opens the song itself; without one it
  // opens the album there, which has the song on it.
  function songPlays(name, version, index) {
    const links = version.links || {};
    const plays = [];
    PROVIDERS.forEach(([provider]) => {
      if (!links[provider]) return;
      const id = ((version.trackIdsBy || {})[provider] || [])[index]
        || (version.trackSource === provider ? (version.trackIds || [])[index] : '');
      let url = '';
      if (id && provider === 'spotify') url = 'https://open.spotify.com/track/' + encodeURIComponent(id);
      if (id && provider === 'appleMusic') url = links.appleMusic.split('?')[0] + '?i=' + encodeURIComponent(id);
      // YouTube Music and YouTube: a song's own video, where the data has it.
      const video = (provider === 'youtubeMusic' || provider === 'youtube') && window.arrPlayer
        ? window.arrPlayer.youtubeId(version, index, (version.tracks || []).length) : '';
      if (video) url = (provider === 'youtube' ? 'https://www.youtube.com/watch?v=' : 'https://music.youtube.com/watch?v=') + video;
      plays.push({ provider, url: url || links[provider], direct: Boolean(url), id: video || (url ? id : '') });
    });
    return plays;
  }

  // The provider last chosen for a song is used for the quick play links.
  let preferredProvider = '';
  try { preferredProvider = window.localStorage.getItem('explore-provider') || ''; } catch (error) { /* storage can be blocked */ }

  function bestPlay(source) {
    return source.plays.find(play => play.provider === preferredProvider)
      || source.plays.find(play => play.direct) || source.plays[0] || null;
  }

  // People who are lyricists rather than voices. Providers list some
  // lyricists among a track's artists; for these people that is a lyrics
  // credit. Someone who writes and sings (provider-credited on many albums
  // they did not write for) is left as a singer who is also a lyricist.
  const establishedLyricists = new Set();
  const ESTABLISHED_LYRICIST_ALBUMS = 3;

  function noteLyricists(data) {
    const wrote = new Map();
    const elsewhere = new Map();
    const bump = (map, key) => map.set(key, (map.get(key) || 0) + 1);
    (data.categories || []).forEach(category => (category.subsections || []).forEach(subsection => {
      (subsection.items || []).forEach(item => {
        const writers = new Set();
        const voices = new Set();
        (item.versions || [item]).forEach(version => {
          (version.lyricists || []).forEach(name => writers.add(personKey(name)));
          (version.artists || []).forEach(name => voices.add(personKey(name)));
        });
        writers.forEach(key => bump(wrote, key));
        voices.forEach(key => { if (!writers.has(key)) bump(elsewhere, key); });
      });
    }));
    wrote.forEach((count, key) => {
      if (key && count >= ESTABLISHED_LYRICIST_ALBUMS && (elsewhere.get(key) || 0) <= count / 3 && 'p:' + key !== COMPOSER_ID) {
        establishedLyricists.add(key);
      }
    });
  }

  function addAlbum(item, category) {
    const versions = Array.isArray(item.versions) && item.versions.length ? item.versions : [item];
    const primary = versions.find(version => !EXTRA_TITLE_PATTERN.test(version.title || '')) || versions[0];
    const title = baseTitle(primary.title || item.title || '');
    if (!title) return;
    const year = Number(item.year) || releaseYear(primary.date, item.y);
    const id = 'a:' + slug(title) + (year ? '-' + year : '');

    // The same album can be listed twice (a film and its newly found
    // release); it is one place on the graph.
    let album = nodesById.get(id);
    if (!album) {
      album = makeNode(id, 'album', title);
      Object.assign(album, {
        year, kind: category.id === 'films' ? 'Film' : category.id === 'new-releases' ? 'Release' : 'Album', versions: [], songs: new Map(),
        people: new Map(), lyricists: new Map(), writtenIn: new Map(), languages: new Set(), director: '', art: '',
      });
      albums.push(album);
    }
    if (item.director && !album.director) album.director = item.director;

    versions.forEach(version => {
      const language = item.versions ? (version.language || '') : '';
      const extra = EXTRA_TITLE_PATTERN.exec(version.title || '');
      const label = [language, extra ? extra[1].replace(/\b\w/g, c => c.toUpperCase()) : ''].filter(Boolean).join(' · ');
      album.versions.push({ label, language, title: baseTitle(version.title || ''), extra: Boolean(extra), links: version.links || {} });
      if (language && !/^(other|version)$/i.test(language)) album.languages.add(language);
      if (!album.art && version.art) album.art = version.art;
      // Which languages of the album each lyricist wrote for.
      const wroteFor = key => {
        if (!album.writtenIn.has(key)) album.writtenIn.set(key, new Set());
        album.writtenIn.get(key).add(language);
      };
      (version.lyricists || []).forEach(name => {
        const key = personKey(name);
        if (!key) return;
        if (!album.lyricists.has(key)) album.lyricists.set(key, name);
        wroteFor(key);
      });
      (version.artists || []).forEach(name => {
        const key = personKey(name);
        if (!key) return;
        // Providers list some lyricists among a track's artists.
        if (establishedLyricists.has(key)) { if (!album.lyricists.has(key)) album.lyricists.set(key, name); wroteFor(key); return; }
        if (!album.people.has(key)) album.people.set(key, name);
      });
      // A second song of the same title on one listing (two "Laali Laali"s,
      // two singers) is a song of its own.
      const titlesSeen = new Map();
      (version.tracks || []).forEach((name, index) => {
        const base = fold(name);
        const nth = (titlesSeen.get(base) || 0) + 1;
        titlesSeen.set(base, nth);
        const key = nth > 1 ? `${base}~${nth}` : base;
        if (!album.songs.has(key)) album.songs.set(key, { name, key, sources: [], singers: new Map(), lyricists: new Map() });
        const song = album.songs.get(key);
        let byArtist = false;
        ((version.trackArtists || [])[index] || []).forEach(singer => {
          const id = personKey(singer);
          if (!id) return;
          if (establishedLyricists.has(id)) {
            byArtist = true;
            song.lyricists.set(id, singer);
            if (!album.lyricists.has(id)) album.lyricists.set(id, singer);
            return;
          }
          song.singers.set(id, singer);
          if (!album.people.has(id)) album.people.set(id, singer);
        });
        // Who wrote this song: named for it, or the album's only lyricist.
        const written = (version.trackLyricists || [])[index] || [];
        const writers = written.length ? written : ((version.lyricists || []).length === 1 ? version.lyricists : []);
        writers.forEach(writer => { const id = personKey(writer); if (id) song.lyricists.set(id, writer); });
        album.songs.get(key).sources.push({ label, language, written: byArtist || writers.length > 0, links: version.links || {}, plays: songPlays(name, version, index) });
      });
    });
    (item.singles || []).forEach(single => addSingle(album, single));
  }

  // A song released on its own belongs to its film: as one more language of
  // a song the album has, or as a song of its own. One whose song list is
  // not fetched yet is listed by its title.
  function addSingle(album, single) {
    const language = single.language || '';
    if (language && !/^(other|version)$/i.test(language)) album.languages.add(language);
    if (!album.art && single.art) album.art = single.art;
    const credit = (song, name) => {
      const id = personKey(name);
      if (!id) return;
      const writes = establishedLyricists.has(id);
      (writes ? song.lyricists : song.singers).set(id, name);
      const onAlbum = writes ? album.lyricists : album.people;
      if (!onAlbum.has(id)) onAlbum.set(id, name);
    };
    const tracks = (single.tracks || []).length ? single.tracks : [single.title];
    tracks.forEach((track, index) => {
      const name = singleName(track);
      const base = fold(name);
      if (!base) return;
      let song = album.songs.get(base) || Array.from(album.songs.values()).find(each => fold(songName(each.name)) === base);
      if (!song) {
        song = { name, key: base, sources: [], singers: new Map(), lyricists: new Map() };
        album.songs.set(base, song);
      }
      ((single.trackArtists || [])[index] || []).forEach(singer => credit(song, singer));
      const plays = songPlays(name, single, index);
      const ids = new Set(plays.filter(play => play.id).map(play => play.id));
      const same = song.sources.find(source => source.plays.some(play => play.id && ids.has(play.id)));
      if (same) {
        // The very same recording, where the album did not say its language.
        if (!same.label && language) Object.assign(same, { label: language, language });
        return;
      }
      const onAlbum = song.sources.some(source => (!language || source.language === language) && source.plays.some(play => play.direct));
      if (!onAlbum) song.sources.push({ label: language, language, links: single.links || {}, plays });
    });
  }

  // What the player needs to play one song in one language: its Spotify
  // and Apple Music ids. Songs known only by their album have none.
  const entriesByKey = new Map();
  function makeEntry(album, song, source) {
    const spotify = source.plays.find(play => play.provider === 'spotify' && play.id);
    const apple = source.plays.find(play => play.provider === 'appleMusic' && play.id);
    const video = source.plays.find(play => (play.provider === 'youtubeMusic' || play.provider === 'youtube') && play.id);
    if (!spotify && !apple && !video) return null;
    const entry = {
      k: spotify ? 's:' + spotify.id : apple ? 'a:' + apple.id : 'v:' + video.id,
      t: song.name, al: album.label, lg: source.label || '', y: album.year || '',
      s: spotify ? spotify.id : '', a: apple ? apple.id : '', au: apple ? source.links.appleMusic : '',
      v: video ? video.id : '',
      n: song.node.id,
    };
    if (!entry.s && !entry.a && !entry.v) return null;
    [entry.s && 's:' + entry.s, entry.a && 'a:' + entry.a, entry.v && 'v:' + entry.v].forEach(key => { if (key && !entriesByKey.has(key)) entriesByKey.set(key, entry); });
    return entry;
  }

  // The songs to play for a list: in the chosen languages when there are
  // any (a film's Telugu and Tamil tracks are both kept), otherwise each
  // song once, in the first language it can be played in.
  function entriesFor(songs, languages) {
    const out = [];
    songs.forEach(song => {
      const playable = song.sources.filter(source => source.entry);
      const chosen = languages && languages.length ? playable.filter(source => languages.includes(source.language)) : playable.slice(0, 1);
      chosen.forEach(source => out.push(source.entry));
    });
    return out;
  }

  function addPerson(name, role, album) {
    const key = personKey(name);
    if (!key) return;
    const id = 'p:' + key;
    let person = nodesById.get(id);
    if (!person) {
      person = makeNode(id, 'person', name);
      Object.assign(person, { roles: new Set(), albums: [], songs: [], directed: [] });
      people.push(person);
    }
    // Prefer a mixed-case spelling over an all-caps one from a provider.
    if (person.label === person.label.toUpperCase() && name !== name.toUpperCase()) person.label = name;
    person.roles.add(role);
    if (!person.albums.includes(album)) person.albums.push(album);
    if (role === 'Director' && !person.directed.includes(album)) person.directed.push(album);
  }

  function link(a, b, length) {
    const edge = { a, b, length };
    a.links.push(edge);
    b.links.push(edge);
    return edge;
  }

  function neighbour(node, edge) {
    return edge.a === node ? edge.b : edge.a;
  }

  function buildGraph(data) {
    noteLyricists(data);
    (data.categories || []).forEach(category => {
      if (!ALBUM_CATEGORIES.has(category.id)) return;
      (category.subsections || []).forEach(subsection => {
        (subsection.items || []).forEach(item => addAlbum(item, category));
      });
    });

    albums.forEach(album => {
      album.people.forEach(name => addPerson(name, 'Singer', album));
      album.lyricists.forEach(name => addPerson(name, 'Lyricist', album));
      if (album.director) addPerson(album.director, 'Director', album);
    });

    const hub = (list, id, type, label) => {
      let node = nodesById.get(id);
      if (!node) {
        node = makeNode(id, type, label);
        node.albums = [];
        list.push(node);
      }
      return node;
    };
    albums.forEach(album => {
      if (album.year) {
        album.yearNode = hub(years, 'y:' + album.year, 'year', String(album.year));
        album.yearNode.albums.push(album);
        link(album, album.yearNode, 150);
      }
      album.languages.forEach(language => {
        const node = hub(languages, 'l:' + slug(language), 'language', language.toUpperCase());
        node.name = language;
        node.albums.push(album);
        link(album, node, 300);
      });
    });
    years.sort((a, b) => Number(a.label) - Number(b.label));
    years.forEach(year => { year.size = 24; });
    languages.forEach(language => { language.size = Math.min(22, 13 + Math.sqrt(language.albums.length) * 0.7); });

    people.forEach(person => {
      person.kind = person.roles.has('Singer') ? 'person' : person.roles.has('Lyricist') ? 'lyricist' : 'director';
      person.director = person.kind === 'director';
      // The composer is on nearly everything, so in the full graph he would
      // only be a knot of lines; he appears when searched for or opened.
      person.base = person.albums.length >= BASE_PERSON_ALBUMS && person.id !== COMPOSER_ID;
      person.albums.sort((a, b) => (a.year || 9999) - (b.year || 9999));
      person.albums.forEach(album => link(person, album, 95));
      person.size = Math.min(22, 10.5 + Math.sqrt(person.albums.length) * 1.9);
    });
    albums.forEach(album => {
      album.size = Math.min(19, 11 + Math.sqrt(album.songs.size + album.people.size) * 0.75);
    });

    // Songs get a node only while something they belong to is open. Each is
    // joined to its album and, where the data says who sings it, its singers.
    albums.forEach(album => {
      album.songNodes = [];
      album.songs.forEach(song => {
        const nth = /~(\d+)$/.exec(song.key);
        const node = makeNode('s:' + album.id.slice(2) + ':' + slug(song.name) + (nth ? '-' + nth[1] : ''), 'song', song.name);
        Object.assign(node, { base: false, size: 12, album, song });
        link(node, album, 78);
        song.node = node;
        album.songNodes.push(node);
        song.sources.forEach(source => { source.entry = makeEntry(album, song, source); });
        new Set(Array.from(song.singers.keys()).concat(Array.from(song.lyricists.keys()))).forEach(key => {
          const person = nodesById.get('p:' + key);
          if (!person) return;
          link(node, person, 110);
          person.songs.push(node);
        });
      });
    });

    // The search index is rebuilt from the data on every load, so anything
    // added to the archive is findable here without a separate step.
    const index = (group, node, weight, name) => {
      const text = fold(name || node.name || node.label);
      const words = text.split(/[^a-z0-9]+/).filter(Boolean);
      searchIndex.push({
        group, node, weight, text, words, name: name || node.name || node.label,
        compact: words.join(''),
        sounds: words.map(soundKey),
        skeletons: words.map(skeleton),
        soundsCompact: soundKey(words.join('')),
      });
    };
    albums.forEach(album => {
      index('Films & albums', album, album.links.length);
      // A film is findable by its title in any language.
      const titles = new Set([album.label]);
      album.versions.forEach(version => {
        if (!version.title || titles.has(version.title)) return;
        titles.add(version.title);
        index('Films & albums', album, album.links.length, version.title);
      });
      // A song is found by its own name: providers add the album's
      // ('Naazuka - From "Ufff Yeh Siyapaa"'), which would put every song
      // ahead of the album when the album is what was searched for.
      album.songs.forEach(song => index('Songs', song.node, album.links.length, songName(song.name)));
    });
    people.forEach(person => index('People', person, person.albums.length));
    years.concat(languages).forEach(node => index('Years & languages', node, node.albums.length));
  }

  function placeNodes() {
    const random = seededRandom(1992);
    const jitter = spread => (random() - 0.5) * spread;
    // Years run left to right as a loose timeline; albums start near
    // their year and languages in the middle.
    years.forEach((year, index) => {
      const along = years.length > 1 ? index / (years.length - 1) : 0.5;
      year.x = (along - 0.5) * 2600;
      year.y = Math.sin(along * Math.PI * 3) * 380;
    });
    languages.forEach((language, index) => {
      language.x = (index - (languages.length - 1) / 2) * 220;
      language.y = jitter(120);
    });
    albums.forEach(album => {
      const origin = album.yearNode || { x: jitter(1800), y: 520 };
      album.x = origin.x + jitter(360);
      album.y = origin.y + jitter(420);
    });
    people.forEach(person => {
      let x = 0, y = 0;
      person.albums.forEach(album => { x += album.x; y += album.y; });
      person.x = x / person.albums.length + jitter(160);
      person.y = y / person.albums.length + jitter(160);
    });
  }

  // ---------- Simulation ----------
  let active = [];        // nodes currently on the graph
  let activeEdges = [];
  let alpha = 1;
  // What is left of the motion once a layout has been worked out: a brief,
  // faint drift rather than a wobble.
  const CALM = 0.07;

  // The graph has two views. With nothing chosen it is the whole
  // constellation. Once something is searched for or opened it is "local":
  // only that item and what it connects to, gathered around it.
  let local = false;

  function setLocal(on) {
    if (on === local) return;
    local = on;
    nodesById.forEach(node => {
      if (on) { node.homeX = node.x; node.homeY = node.y; }
      else if (node.base) { node.x = node.homeX; node.y = node.homeY; node.vx = 0; node.vy = 0; }
      node.gathered = false;
    });
  }

  function localNodes() {
    const shown = new Set();
    const around = centre => {
      shown.add(centre);
      // Someone on hundreds of songs is drawn with their albums only; the
      // panel lists the songs.
      const crowded = centre.type === 'person' && centre.songs.length > PERSON_SONGS_SHOWN;
      centre.links.forEach(edge => {
        const other = neighbour(centre, edge);
        if (!(crowded && other.type === 'song')) shown.add(other);
      });
    };
    if (state.combo) {
      comboNodes(state.filters, state.combo).forEach(node => shown.add(node));
    } else if (state.focus) {
      around(state.focus);
    } else if (state.preview) {
      state.matches.forEach(node => shown.add(node));
    } else {
      // A handful of matches are drawn with everything they connect to.
      const expand = state.matches.size <= EXPAND_MATCHES;
      state.matches.forEach(node => {
        shown.add(node);
        if (node.type === 'song') shown.add(node.album);
        if (expand) around(node.type === 'song' ? node.album : node);
      });
    }
    // Every film or album on show is joined to its year, so a singer's or a
    // language's albums fall into place along time.
    const onShow = Array.from(shown).filter(node => node.type === 'album');
    onShow.forEach(album => { if (album.yearNode) shown.add(album.yearNode); });
    // ...and to its languages.
    onShow.forEach(album => album.languages.forEach(language => {
      const node = nodesById.get('l:' + slug(language));
      if (node) shown.add(node);
    }));
    // A year or a language on its own is a crowd of albums; the singers and
    // directors most of them share are drawn in too, which shows who that
    // year or language belonged to.
    if (state.focus && HUBS.has(state.focus.type)) {
      const counts = new Map();
      onShow.forEach(album => album.links.forEach(edge => {
        const other = neighbour(album, edge);
        if (other.type === 'person' && other.id !== COMPOSER_ID) counts.set(other, (counts.get(other) || 0) + 1);
      }));
      Array.from(counts.entries())
        .filter(([person, count]) => count >= 2 || person.director)
        .sort((a, b) => b[1] - a[1])
        .slice(0, HUB_PEOPLE)
        .forEach(([person]) => shown.add(person));
    }
    return shown;
  }

  function refreshActive() {
    let shown;
    if (!state.filters.length && !state.matches) {
      setLocal(false);
      shown = new Set();
      nodesById.forEach(node => { if (node.base) shown.add(node); });
    } else {
      setLocal(true);
      shown = localNodes();
      // Nodes already on screen stay put; newcomers gather around the open
      // node, or around whatever was there before.
      let anchor = state.focus;
      if (!anchor || !anchor.gathered) {
        const staying = Array.from(shown).filter(node => node.gathered);
        if (staying.length) {
          anchor = { x: 0, y: 0 };
          staying.forEach(node => { anchor.x += node.x / staying.length; anchor.y += node.y / staying.length; });
        } else if (!anchor) anchor = { x: camera.x, y: camera.y };
      }
      if (state.focus) state.focus.gathered = true;
      const spread = 34 * Math.sqrt(shown.size) + 50;
      // Spread to suit the space: wide on a desktop, tall on a phone.
      const area = freeArea();
      const wide = (area.right - area.left) >= (area.bottom - area.top);
      shown.forEach(node => {
        if (node.gathered) return;
        node.x = anchor.x + (Math.random() - 0.5) * spread * (wide ? 2.2 : 1.2);
        node.y = anchor.y + (Math.random() - 0.5) * spread * (wide ? 1.3 : 1.9);
        node.vx = 0; node.vy = 0;
        node.gathered = true;
      });
      nodesById.forEach(node => { if (node.gathered && !shown.has(node)) node.gathered = false; });
    }
    // Under a language filter an album goes by its title in that language.
    albums.forEach(album => { album.alias = ''; });
    if (state.combo) state.combo.albums.forEach(album => { album.alias = titleIn(album, state.combo.languages); });
    active = Array.from(shown);
    const edges = new Set();
    active.forEach(node => node.links.forEach(edge => {
      if (shown.has(edge.a) && shown.has(edge.b)) edges.add(edge);
    }));
    activeEdges = Array.from(edges);
    active.forEach(node => { node.degree = 0; });
    activeEdges.forEach(edge => { edge.a.degree++; edge.b.degree++; });
    measureLabels();
    if (local) settle(0.975); else alpha = 0;
  }

  function tick(decay) {
    const count = active.length;
    // Labels are wide and short, so two nodes side by side need more room
    // than two stacked: horizontal distance counts for less.
    const squash = 0.42;
    for (let i = 0; i < count; i++) {
      const a = active[i];
      for (let j = i + 1; j < count; j++) {
        const b = active[j];
        let dx = (b.x - a.x) * squash;
        let dy = b.y - a.y;
        let distance2 = dx * dx + dy * dy;
        if (distance2 > 90000) continue;
        if (distance2 < 1) { dx = 0.5 - (i % 2); dy = 0.5; distance2 = 1; }
        const strength = (HUBS.has(a.type) || HUBS.has(b.type) ? 2200 : 900) * alpha / distance2;
        const fx = dx * strength / squash;
        const fy = dy * strength;
        a.vx -= fx; a.vy -= fy;
        b.vx += fx; b.vy += fy;
      }
    }
    for (const edge of activeEdges) {
      const a = edge.a, b = edge.b;
      const dx = b.x - a.x, dy = b.y - a.y;
      const distance = Math.sqrt(dx * dx + dy * dy) || 1;
      const pull = (distance - edge.length) / distance * alpha * 0.9 / Math.min(Math.max(a.degree, 1), Math.max(b.degree, 1));
      const share = a.degree / (a.degree + b.degree || 1);
      a.vx += dx * pull * (1 - share); a.vy += dy * pull * (1 - share);
      b.vx -= dx * pull * share; b.vy -= dy * pull * share;
    }
    // Everything is drawn gently towards the middle: of the whole graph,
    // or of the local view.
    let middleX = 0, middleY = 0;
    if (local && count) {
      for (const node of active) { middleX += node.x; middleY += node.y; }
      middleX /= count; middleY /= count;
    }
    const gravity = local ? 2.5 : 1;
    for (const node of active) {
      node.vx -= (node.x - middleX) * 0.004 * gravity * alpha;
      node.vy -= (node.y - middleY) * 0.006 * gravity * alpha;
      if (node === drag.node) { node.vx = 0; node.vy = 0; continue; }
      node.vx *= 0.72; node.vy *= 0.72;
      node.x += node.vx; node.y += node.vy;
    }
    alpha *= decay || 0.955;
  }

  // Work a layout out before it is shown, so labels appear where they will
  // stay and can be clicked straight away.
  function settle(decay) {
    alpha = 1;
    for (let guard = 0; alpha > CALM && guard < 400; guard++) tick(decay);
    alpha = reducedMotion ? 0 : CALM;
  }

  function reheat(amount) {
    alpha = Math.max(alpha, amount);
    requestDraw();
  }

  // ---------- Camera and canvas ----------
  const canvas = document.getElementById('graph');
  const ctx = canvas.getContext('2d');
  const HOME_ZOOM = 0.9;
  const camera = { x: 0, y: 0, k: HOME_ZOOM };
  let cameraTarget = null;
  // 'graph' is the constellation; 'player' lists the songs of what is open.
  let view = 'graph';
  let viewWidth = 0, viewHeight = 0, pixelRatio = 1;
  // follow: what the camera keeps framed while the layout settles — a node
  // ({ node, k }) or everything on the graph ({ fit: maxZoom }).
  // filters: what is open. One filter is that item's own view (also kept in
  // focus); several narrow each other down (their result is kept in combo).
  const state = { filters: [], focus: null, combo: null, mirrored: false, hover: null, matches: null, typed: null, follow: null };
  const drag = { node: null, panning: false, moved: false, touch: false, startX: 0, startY: 0, lastX: 0, lastY: 0 };
  let lastTap = null;
  const pointers = new Map();
  let pinch = null;

  function resize() {
    pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
    // Its own box: on a wide screen the open player takes a column on the right.
    viewWidth = canvas.clientWidth || window.innerWidth;
    viewHeight = canvas.clientHeight || window.innerHeight;
    canvas.width = Math.round(viewWidth * pixelRatio);
    canvas.height = Math.round(viewHeight * pixelRatio);
    requestDraw();
  }

  // The part of the screen not covered by the search column or the panel.
  function freeArea() {
    const area = { left: 0, top: 0, right: viewWidth, bottom: viewHeight };
    const narrow = window.innerWidth <= 760;
    const panel = document.getElementById('panel');
    if (!panel.hidden) {
      const box = panel.getBoundingClientRect();
      if (narrow) area.bottom = box.top; else area.right = box.left;
    }
    if (document.body.classList.contains('docked')) {
      const finder = document.getElementById('finder').getBoundingClientRect();
      const list = document.getElementById('results');
      if (narrow || window.innerWidth < 1100) area.top = Math.min(finder.bottom, viewHeight * 0.5);
      else if (!list.hidden) area.left = finder.right;
    }
    if (area.bottom - area.top < 120) area.top = Math.max(0, area.bottom - 120);
    return area;
  }

  function viewCentre() {
    const area = freeArea();
    return { x: (area.left + area.right) / 2, y: (area.top + area.bottom) / 2 };
  }

  function toWorld(screenX, screenY) {
    return { x: (screenX - viewWidth / 2) / camera.k + camera.x, y: (screenY - viewHeight / 2) / camera.k + camera.y };
  }

  function moveCamera(x, y, k) {
    const centre = viewCentre();
    const target = {
      k,
      x: x - (centre.x - viewWidth / 2) / k,
      y: y - (centre.y - viewHeight / 2) / k,
    };
    if (reducedMotion) { Object.assign(camera, target); cameraTarget = null; } else cameraTarget = target;
    requestDraw();
  }

  function fitAll(maxZoom) {
    // The whole constellation is too big to fit with readable labels;
    // "all of it" there means back to the middle at a comfortable zoom.
    if (!local) { moveCamera(0, 0, HOME_ZOOM); return; }
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    active.forEach(node => {
      minX = Math.min(minX, node.x); maxX = Math.max(maxX, node.x);
      minY = Math.min(minY, node.y); maxY = Math.max(maxY, node.y);
    });
    if (!isFinite(minX)) return;
    const area = freeArea();
    const fit = Math.min((area.right - area.left) / (maxX - minX + 320), (area.bottom - area.top) / (maxY - minY + 160));
    // On a phone, fitting everything would shrink the labels past reading
    // and tapping; it stays close enough for both, and the rest is a drag away.
    const least = window.innerWidth <= 760 ? 0.55 : 0.25;
    moveCamera((minX + maxX) / 2, (minY + maxY) / 2, Math.max(least, Math.min(maxZoom || 1.1, fit)));
  }

  function zoomBy(factor, screenX, screenY) {
    const before = toWorld(screenX, screenY);
    state.follow = null;
    camera.k = Math.max(0.2, Math.min(4, camera.k * factor));
    const after = toWorld(screenX, screenY);
    camera.x += before.x - after.x;
    camera.y += before.y - after.y;
    cameraTarget = null;
    requestDraw();
  }

  function nodeFont(node) {
    if (node.type === 'year') return `300 ${node.size}px ${DISPLAY_FONT}`;
    if (node.type === 'language') return `500 ${node.size}px ${MONO_FONT}`;
    if (node.type === 'song') return `italic 400 ${node.size}px ${BODY_FONT}`;
    // Films are set heavier than other albums and singles.
    if (node.type === 'album') return `${node.kind === 'Film' ? 600 : 400} ${node.size}px ${BODY_FONT}`;
    return `400 ${node.size}px ${BODY_FONT}`;
  }

  const SONG_GLYPH = '\u25B6\uFE0E ';
  function labelText(node) {
    // A song's label starts with ▶, which plays it (see endPointer).
    return node.type === 'song' ? SONG_GLYPH + node.label : (node.alias || node.label);
  }

  function measureLabels() {
    active.forEach(node => {
      const text = labelText(node);
      if (node.measured === text) return;
      ctx.font = nodeFont(node);
      node.width = ctx.measureText(text).width;
      node.measured = text;
    });
  }

  // The nodes to keep bright: the one under the pointer and what it
  // touches, else whatever the search matched. null means all of them.
  function litNodes() {
    const centre = state.hover || (local ? null : state.focus);
    if (centre) {
      const lit = new Set([centre]);
      centre.links.forEach(edge => lit.add(neighbour(centre, edge)));
      return lit;
    }
    return state.filters.length || state.preview ? null : state.matches;
  }

  // How faint the unlit labels are: nearly gone in the full graph, only
  // set back a little in a local view.
  function dimLevel() {
    return local ? 0.62 : 0.13;
  }

  // Small labels are skipped when the full graph is zoomed far out.
  function labelVisible(node, lit) {
    if (local || (lit && lit.has(node))) return true;
    return node.size * camera.k >= 7.2;
  }

  let drawQueued = false;
  function requestDraw() {
    if (drawQueued) return;
    drawQueued = true;
    requestAnimationFrame(frame);
  }

  // The graph is never quite still: every label sways a few pixels around
  // its place, slowly enough to click. The sway stops under the pointer,
  // while something is being dragged, and for people who ask for less motion.
  const SWAY = 4.5;
  let swayClock = 0;
  let lastFrame = 0;

  function swaying() {
    return view === 'graph' && !reducedMotion && !document.hidden && active.length > 0;
  }

  function frame(now) {
    drawQueued = false;
    let moving = false;
    const elapsed = lastFrame ? Math.min(now - lastFrame, 100) : 16;
    lastFrame = now;
    if (!state.hover && !drag.node && !pointers.size) swayClock += elapsed;
    if (view === 'graph' && alpha > 0.004) {
      tick();
      moving = true;
      if (state.follow && !drag.node) {
        if (state.follow.node) moveCamera(state.follow.node.x, state.follow.node.y, state.follow.k);
        else fitAll(state.follow.fit);
      }
    }
    if (cameraTarget) {
      const ease = 0.14;
      camera.x += (cameraTarget.x - camera.x) * ease;
      camera.y += (cameraTarget.y - camera.y) * ease;
      camera.k += (cameraTarget.k - camera.k) * ease;
      if (Math.abs(cameraTarget.x - camera.x) < 0.3 && Math.abs(cameraTarget.y - camera.y) < 0.3 && Math.abs(cameraTarget.k - camera.k) < 0.002) {
        Object.assign(camera, cameraTarget);
        cameraTarget = null;
      } else moving = true;
    }
    // Where each label is drawn this frame: its place plus the sway.
    const sway = reducedMotion ? 0 : SWAY;
    for (const node of active) {
      const still = node === drag.node;
      node.px = node.x + (still ? 0 : Math.sin(swayClock * 0.0011 + node.phase) * sway);
      node.py = node.y + (still ? 0 : Math.cos(swayClock * 0.0009 + node.phase * 1.7) * sway);
    }
    draw();
    if (moving || swaying()) requestDraw();
  }

  // Where the graph is drawn relative to its own coordinates (always at
  // its own place now; kept so drawing and hit-testing share one transform).
  const layer = { x: 0, y: 0, scale: 1, skip: null };

  function draw() {
    ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    ctx.clearRect(0, 0, viewWidth, viewHeight);
    ctx.translate(viewWidth / 2, viewHeight / 2);
    ctx.scale(camera.k, camera.k);
    ctx.translate(-camera.x, -camera.y);
    layer.x = 0; layer.y = 0; layer.scale = 1; layer.skip = null;
    drawGraphLayer();
  }

  // Lines and labels of the nodes on show, in world coordinates.
  function drawGraphLayer() {
    const lit = litNodes();
    const halfW = viewWidth / 2 / camera.k + 200, halfH = viewHeight / 2 / camera.k + 60;
    const onScreen = node => node.type !== layer.skip
      && Math.abs(node.px * layer.scale + layer.x - camera.x) < halfW && Math.abs(node.py * layer.scale + layer.y - camera.y) < halfH;

    ctx.lineWidth = 1 / camera.k / layer.scale;
    ctx.beginPath();
    for (const edge of activeEdges) {
      if (state.hover && (edge.a === state.hover || edge.b === state.hover)) continue;
      if (!onScreen(edge.a) && !onScreen(edge.b)) continue;
      if (edge.a.type === layer.skip || edge.b.type === layer.skip) continue;
      ctx.moveTo(edge.a.px, edge.a.py);
      ctx.lineTo(edge.b.px, edge.b.py);
    }
    ctx.strokeStyle = `rgba(${COLORS.link}, ${local ? 0.2 : state.hover ? 0.035 : 0.085})`;
    ctx.stroke();

    const centre = state.hover;
    if (centre) {
      ctx.beginPath();
      for (const edge of centre.links) {
        const other = neighbour(centre, edge);
        if (!active.includes(other)) continue;
        ctx.moveTo(edge.a.px, edge.a.py);
        ctx.lineTo(edge.b.px, edge.b.py);
      }
      ctx.strokeStyle = `rgba(${COLORS.link}, 0.55)`;
      ctx.stroke();
    }

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    // Dim labels first so bright ones are drawn on top of them.
    for (const pass of [false, true]) {
      for (const node of active) {
        const bright = !lit || lit.has(node);
        if (bright !== pass || !onScreen(node) || !labelVisible(node, lit)) continue;
        const color = COLORS[kindOf(node)];
        let opacity = node.type === 'year' && !local ? 0.6 : node.type === 'album' && node.kind !== 'Film' ? 0.7 : 0.95;
        if (!bright) opacity = dimLevel();
        ctx.font = nodeFont(node);
        const current = state.filters.includes(node);
        if (current) {
          const padX = 9, padY = 5;
          ctx.fillStyle = `rgba(${color}, 0.16)`;
          roundRect(node.px - node.width / 2 - padX, node.py - node.size / 2 - padY, node.width + padX * 2, node.size + padY * 2, 7);
          ctx.fill();
          opacity = 1;
        }
        ctx.fillStyle = `rgba(${color}, ${opacity})`;
        ctx.fillText(labelText(node), node.px, node.py);
      }
    }
  }

  function roundRect(x, y, width, height, radius) {
    ctx.beginPath();
    ctx.moveTo(x + radius, y);
    ctx.arcTo(x + width, y, x + width, y + height, radius);
    ctx.arcTo(x + width, y + height, x, y + height, radius);
    ctx.arcTo(x, y + height, x, y, radius);
    ctx.arcTo(x, y, x + width, y, radius);
    ctx.closePath();
  }

  // The label under the pointer: a finger gets a wider reach than a mouse,
  // and among labels in reach the nearest (a bright one before a dim one)
  // wins.
  function nodeAt(screenX, screenY, touch) {
    const point = toWorld(screenX, screenY);
    point.x = (point.x - layer.x) / layer.scale;
    point.y = (point.y - layer.y) / layer.scale;
    const lit = litNodes();
    const slack = (touch ? 18 : 9) / camera.k / layer.scale;
    let found = null, foundLit = false, foundGap = Infinity;
    for (const node of active) {
      if (!labelVisible(node, lit) || node.type === layer.skip) continue;
      const gapX = Math.max(0, Math.abs(point.x - node.px) - node.width / 2);
      const gapY = Math.max(0, Math.abs(point.y - node.py) - node.size / 2);
      if (gapX > slack || gapY > slack) continue;
      const gap = Math.hypot(gapX, gapY);
      const bright = Boolean(lit && lit.has(node));
      if (!found || (bright && !foundLit) || (bright === foundLit && gap < foundGap)) {
        found = node; foundLit = bright; foundGap = gap;
      }
    }
    return found;
  }

  // ---------- Pointer and keyboard ----------
  canvas.addEventListener('pointerdown', event => {
    canvas.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 2) {
      const [a, b] = Array.from(pointers.values());
      pinch = { distance: Math.hypot(a.x - b.x, a.y - b.y) };
      state.follow = null;
      drag.node = null; drag.panning = false;
      return;
    }
    // A finger always moves the view; only a mouse drags a label about.
    drag.touch = event.pointerType !== 'mouse';
    drag.node = nodeAt(event.clientX, event.clientY, drag.touch);
    drag.panning = !drag.node || drag.touch;
    drag.moved = false;
    drag.startX = drag.lastX = event.clientX;
    drag.startY = drag.lastY = event.clientY;
    cameraTarget = null;
    if (!drag.node) state.follow = null;
  });

  canvas.addEventListener('pointermove', event => {
    if (pointers.has(event.pointerId)) pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pinch && pointers.size === 2) {
      const [a, b] = Array.from(pointers.values());
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      zoomBy(distance / pinch.distance, (a.x + b.x) / 2, (a.y + b.y) / 2);
      pinch.distance = distance;
      dock();
      return;
    }
    if (!pointers.size) {
      if (event.pointerType !== 'mouse') return;
      const hover = nodeAt(event.clientX, event.clientY);
      if (hover !== state.hover) {
        state.hover = hover;
        canvas.classList.toggle('pointing', Boolean(hover));
        requestDraw();
      }
      return;
    }
    const dx = event.clientX - drag.lastX, dy = event.clientY - drag.lastY;
    // A finger wobbles: it has to travel further before a tap becomes a drag.
    if (!drag.moved && Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) < (drag.touch ? 10 : 5)) return;
    if (!drag.moved && drag.touch) state.follow = null;
    drag.moved = true;
    drag.lastX = event.clientX; drag.lastY = event.clientY;
    canvas.classList.add('dragging');
    if (drag.node && !drag.touch) {
      drag.node.x += dx / camera.k;
      drag.node.y += dy / camera.k;
      reheat(0.12);
    } else if (drag.panning) {
      camera.x -= dx / camera.k;
      camera.y -= dy / camera.k;
      dock();
      requestDraw();
    }
  });

  function endPointer(event) {
    const wasPinch = Boolean(pinch);
    pointers.delete(event.pointerId);
    if (pointers.size < 2) pinch = null;
    canvas.classList.remove('dragging');
    if (wasPinch || event.type === 'pointercancel') {
      drag.node = null;
      drag.panning = false;
      // The finger left on the screen after a pinch carries on moving the view.
      const rest = wasPinch && pointers.size === 1 ? Array.from(pointers.values())[0] : null;
      if (rest) { drag.panning = true; drag.moved = true; drag.lastX = rest.x; drag.lastY = rest.y; }
      return;
    }
    const node = drag.node;
    drag.node = null; drag.panning = false;
    if (drag.moved) return;
    if (!node) {
      // Two quick taps on an empty spot zoom in there.
      const now = Date.now();
      if (drag.touch && lastTap && now - lastTap.t < 320 && Math.hypot(event.clientX - lastTap.x, event.clientY - lastTap.y) < 30) {
        lastTap = null;
        zoomBy(1.8, event.clientX, event.clientY);
        dock();
      } else lastTap = { t: now, x: event.clientX, y: event.clientY };
      return;
    }
    lastTap = null;
    // A song plays from its ▶, or from a second click once it is open.
    if (node.type === 'song' && (node === state.focus || onSongGlyph(node, event.clientX))) {
      playSongNode(node);
      if (node !== state.focus) pick(node);
      return;
    }
    pick(node);
  }

  // Whether a click on a song's label landed on its ▶ (the label's start).
  function onSongGlyph(node, screenX) {
    const point = toWorld(screenX, 0);
    const x = (point.x - layer.x) / layer.scale;
    ctx.font = nodeFont(node);
    const glyph = ctx.measureText(SONG_GLYPH).width;
    return x <= node.px - node.width / 2 + glyph + 4 / camera.k / layer.scale;
  }

  // In the site's player when the song can play there; otherwise its link.
  function playSongNode(node) {
    const source = node.song.sources.find(each => each.entry);
    if (source && window.arrPlayer) { window.arrPlayer.playNow(source.entry); return; }
    const play = node.song.sources.map(bestPlay).find(Boolean);
    if (play) window.open(play.url, '_blank', 'noopener');
  }
  canvas.addEventListener('pointerup', endPointer);
  canvas.addEventListener('pointercancel', endPointer);
  canvas.addEventListener('pointerleave', () => {
    if (state.hover) { state.hover = null; canvas.classList.remove('pointing'); requestDraw(); }
  });

  canvas.addEventListener('wheel', event => {
    event.preventDefault();
    const amount = event.ctrlKey ? event.deltaY * 0.012 : event.deltaY * 0.0022;
    zoomBy(Math.exp(-amount), event.clientX, event.clientY);
    dock();
  }, { passive: false });

  document.getElementById('zoom-in').addEventListener('click', () => { zoomBy(1.35, viewCentre().x, viewCentre().y); dock(); });
  document.getElementById('zoom-out').addEventListener('click', () => { zoomBy(1 / 1.35, viewCentre().x, viewCentre().y); dock(); });
  document.getElementById('zoom-reset').addEventListener('click', () => { fitAll(); dock(); });

  // Keep the whole graph framed while a change settles.
  function fitSoon(maxZoom) {
    state.follow = { fit: maxZoom || 1.1 };
    fitAll(maxZoom);
  }

  function dock() {
    document.body.classList.add('docked');
  }

  // Where the graph camera was, for coming back to it from the Player view.
  const cameras = { graph: null };

  function setView(name) {
    if (name === view) return;
    if (view === 'graph') cameras.graph = { x: camera.x, y: camera.y, k: camera.k };
    view = name;
    document.body.classList.toggle('player-view', view === 'player');
    document.querySelectorAll('[data-view]').forEach(button => {
      button.setAttribute('aria-pressed', button.getAttribute('data-view') === view ? 'true' : 'false');
    });
    cameraTarget = null;
    state.follow = null;
    state.hover = null;
    if (view === 'player') {
      dock();
      renderSongView();
    } else if (cameras.graph) {
      resize();
      Object.assign(camera, cameras.graph);
      if (local) fitSoon(1.5);
    }
    try {
      const url = new URL(location.href);
      if (view !== 'graph') url.searchParams.set('view', view); else url.searchParams.delete('view');
      history.replaceState(null, '', url);
    } catch (error) { /* file: pages */ }
    requestDraw();
    window.dispatchEvent(new Event('resize'));
  }

  document.querySelectorAll('[data-view]').forEach(button => {
    button.addEventListener('click', () => setView(button.getAttribute('data-view')));
  });

  // ---------- Selection and the detail panel ----------
  const panel = document.getElementById('panel');
  const panelTitles = document.getElementById('panel-titles');
  const panelBody = document.getElementById('panel-body');

  // What an album is called in the chosen languages: a film often has a
  // different title in each ("Indian" is "Bharatheeyudu" in Telugu).
  function titleIn(album, languages) {
    if (!languages || !languages.length) return album.label;
    const titles = [];
    album.versions.forEach(version => {
      if (!version.extra && version.title && languages.includes(version.language) && !titles.includes(version.title)) titles.push(version.title);
    });
    return titles.length ? titles.join(' / ') : album.label;
  }

  const byYear = (a, b) => (a.year || 9999) - (b.year || 9999) || a.label.localeCompare(b.label);

  // What several filters have in common: the films and albums that have all
  // of them, and on each the songs the filters leave in. A language keeps
  // the songs in that language, a singer the songs they are on, a song
  // only itself.
  function combine(filters) {
    let common = null;
    filters.forEach(filter => {
      const set = new Set(albumsOf(filter));
      common = common ? new Set(Array.from(common).filter(album => set.has(album))) : set;
    });
    const list = Array.from(common || []).sort(byYear);
    const languages = filters.filter(filter => filter.type === 'language').map(filter => filter.name);
    const credited = filters.filter(filter => filter.type === 'person' && (filter.roles.has('Singer') || filter.roles.has('Lyricist')));
    const wanted = filters.filter(filter => filter.type === 'song');
    const songs = new Map();
    list.forEach(album => {
      // A singer or lyricist narrows an album's songs only where the album
      // says who is on which song; otherwise all its songs stay.
      const singersKnown = album.songNodes.some(node => node.song.singers.size);
      // A lyricist credited on the album but on none of its songs may have
      // written any song that names no writer, in a language they are
      // credited for or one that credits nobody (Veturi on Sakhi, whose
      // lyricists are all listed under Alai Payuthey).
      const creditedLanguages = new Set(Array.from(album.writtenIn.values()).flatMap(set => Array.from(set)));
      const onNoSong = key => !album.songNodes.some(node => node.song.lyricists.has(key) || node.song.singers.has(key));
      const mayHaveWritten = (key, song) => song.sources.some(source => !source.written
        && (!creditedLanguages.has(source.language) || (album.writtenIn.get(key) || new Set()).has(source.language))
        && (!languages.length || languages.includes(source.language)));
      const onSong = (person, song) => {
        // A director is on every song of their own film, also when they are
        // credited as a singer or lyricist elsewhere (Mani Ratnam).
        if (person.directed.includes(album)) return true;
        const key = person.id.slice(2);
        if (song.singers.has(key) || song.lyricists.has(key)) return true;
        if (album.lyricists.has(key) && onNoSong(key)) return mayHaveWritten(key, song);
        return album.people.has(key) && !singersKnown;
      };
      songs.set(album, Array.from(album.songs.values()).filter(song => (
        (!wanted.length || wanted.some(node => node.song === song))
        && (!languages.length || song.sources.some(source => languages.includes(source.language)))
        && credited.every(person => onSong(person, song))
      )));
    });
    return { albums: list, songs, languages };
  }

  function comboNodes(filters, combo) {
    const shown = new Set(filters);
    combo.albums.slice(0, GRAPH_MATCHES).forEach(album => shown.add(album));
    if (combo.albums.length <= EXPAND_MATCHES) {
      combo.albums.forEach(album => combo.songs.get(album).forEach(song => {
        shown.add(song.node);
        if (combo.albums.length === 1) song.node.links.forEach(edge => { const other = neighbour(song.node, edge); if (other.type === 'person') shown.add(other); });
      }));
    }
    return shown;
  }

  function setFilters(list, options) {
    options = options || {};
    dock();
    closeResults();
    state.hover = null;
    state.filters = list;
    state.focus = list.length === 1 ? list[0] : null;
    state.combo = list.length > 1 ? combine(list) : null;
    state.matches = null;
    state.typed = null;
    state.preview = false;
    // The search box always says what the graph is filtered by.
    if (options.mirror || list.length > 1) {
      input.value = list.map(node => node.name || node.label).join(', ');
      clearButton.hidden = false;
      state.mirrored = true;
    }
    refreshActive();
    renderPanel();
    fitSoon(1.5);
    if (!options.fromHash) {
      try { history.replaceState(null, '', '#' + list.map(node => encodeURIComponent(node.id)).join('&')); } catch (error) { /* file: pages */ }
    }
  }

  // Open exactly this.
  function select(node, options) {
    setFilters([node], options);
  }

  // A click while something is open narrows it: an album, then a language,
  // is that album in that language. A song always opens on its own, and a
  // second album or year takes the place of the first.
  function pick(node) {
    const open = state.filters;
    if (!open.length || node.type === 'song' || open.includes(node)) { select(node, { mirror: open.length > 1 }); return; }
    let next = open.filter(filter => filter.type !== 'song');
    if (node.type === 'album' || node.type === 'year') next = next.filter(filter => filter.type !== node.type);
    setFilters(next.concat(node), { mirror: true });
  }

  function clearSelection(silent) {
    if (!state.filters.length) return;
    // Closing steps back one filter at a time.
    if (!silent && state.filters.length > 1) { setFilters(state.filters.slice(0, -1), { mirror: true }); return; }
    state.filters = [];
    state.focus = null;
    state.combo = null;
    panel.hidden = true;
    document.body.classList.remove('has-panel');
    renderSongView();
    if (silent) return;
    if (state.mirrored) { input.value = ''; clearButton.hidden = true; state.mirrored = false; }
    // Closing what was opened from a search goes back to that search.
    if (input.value.trim()) { updateResults(); return; }
    refreshActive();
    fitSoon();
    try { history.replaceState(null, '', location.pathname + location.search); } catch (error) { /* file: pages */ }
  }

  function nodeButton(node, text) {
    return `<button type="button" class="node-link t-${kindOf(node)}" data-node="${escapeHtml(node.id)}">${escapeHtml(text || node.label)}</button>`;
  }

  function playTitle(song, source, play) {
    const where = [source.label, PROVIDER_NAMES[play.provider]].filter(Boolean).join(', ');
    return escapeHtml(`${play.direct ? 'Play' : 'Open the album for'} ${song.name}${where ? ' (' + where + ')' : ''}`);
  }

  // Songs and lists the open panel can hand to the player, by number.
  let panelEntries = [];
  let panelLists = [];
  function remember(entry) { panelEntries.push(entry); return panelEntries.length - 1; }

  // "Play all" and "Add all" for a list of songs.
  function songActions(name, entries) {
    if (!entries.length) return '';
    panelLists.push({ name, entries });
    const index = panelLists.length - 1;
    const count = entries.length === 1 ? '1 song' : entries.length + ' songs';
    return `<div class="song-actions"><button type="button" data-play-list="${index}">▶ Play all ${count}</button>`
      + `<button type="button" data-add-list="${index}">+ Add all to playlist</button></div>`;
  }

  // Every playable song on these albums, oldest album first.
  function albumEntries(list, languages) {
    return entriesFor(list.slice().sort(byYear).flatMap(album => Array.from(album.songs.values())), languages);
  }

  // One song in a list: its name opens the song on the graph, and a play
  // link for each language it comes in opens the track itself.
  function songRow(song, context, languages) {
    const plays = song.sources.filter(source => !languages || !languages.length || languages.includes(source.language)).map(source => {
      if (source.entry) {
        const key = remember(source.entry);
        const what = escapeHtml(song.name + (source.label ? ' (' + source.label + ')' : ''));
        return `<button type="button" class="lang" data-play="${key}" title="Play ${what} here" aria-label="Play ${what} here">▶ ${escapeHtml(source.label || 'Play')}</button>`
          + `<button type="button" class="add" data-add="${key}" title="Add ${what} to the playlist" aria-label="Add ${what} to the playlist">+</button>`;
      }
      const play = bestPlay(source);
      return play ? `<a class="lang" href="${escapeHtml(play.url)}" target="_blank" rel="noopener" title="${playTitle(song, source, play)}" aria-label="${playTitle(song, source, play)}">▶ ${escapeHtml(source.label || 'Play')}</a>` : '';
    }).join('');
    return `<li><button type="button" class="play" data-node="${escapeHtml(song.node.id)}" title="Show this song on the graph">${escapeHtml(song.name)}</button>`
      + (context ? `<span class="from">${escapeHtml(context)}</span>` : '') + plays + '</li>';
  }

  // The platforms an album can be played on, as icon links: one per
  // platform, from the version in the given languages when there is one.
  function albumIcons(album, languages) {
    const wanted = languages && languages.length ? album.versions.filter(version => languages.includes(version.language)) : [];
    const versions = wanted.length ? wanted : album.versions;
    const icons = PROVIDERS.map(([key, name]) => {
      const version = versions.find(candidate => candidate.links[key]);
      if (!version) return '';
      const where = [name, version.label].filter(Boolean).join(', ');
      return `<a class="icon-link" href="${escapeHtml(version.links[key])}" target="_blank" rel="noopener" title="${escapeHtml(`${album.label} on ${where}`)}" aria-label="${escapeHtml(`${album.label} on ${where}`)}">${PROVIDER_ICONS[key]}</a>`;
    }).join('');
    return icons ? `<span class="icons">${icons}</span>` : '';
  }

  function albumList(list, languages) {
    return '<ul class="albums">' + list.map(album => (
      `<li><button type="button" data-node="${escapeHtml(album.id)}"><span>${escapeHtml(album.alias || album.label)}</span><span class="year">${album.year || ''}</span></button>${albumIcons(album, languages)}</li>`
    )).join('') + '</ul>';
  }

  function listenRows(album, languages) {
    return album.versions.filter(version => !languages || !languages.length || languages.includes(version.language)).map(version => {
      const pills = PROVIDERS.filter(([key]) => version.links[key]).map(([key, name]) => (
        `<a class="pill" href="${escapeHtml(version.links[key])}" target="_blank" rel="noopener">${PROVIDER_ICONS[key]}${name}</a>`
      )).join('');
      const named = version.title && version.title !== album.label ? `<span class="version-title">${escapeHtml(version.title)}</span>` : '';
      return pills ? `<div class="row">${version.label ? `<span class="lang">${escapeHtml(version.label)}</span>` : ''}${named}${pills}</div>` : '';
    }).join('');
  }

  // The panel for several filters at once: what they leave.
  function renderCombo() {
    const combo = state.combo;
    const chips = state.filters.map(filter => (
      `<button type="button" class="t-${kindOf(filter)}" data-remove="${escapeHtml(filter.id)}" title="Remove this filter">${escapeHtml(filter.name || filter.label)} ×</button>`
    )).join('');
    const only = combo.albums.length === 1 ? combo.albums[0] : null;
    const heading = only ? titleIn(only, combo.languages) : `${combo.albums.length} films and albums`;
    const known = only && heading !== only.label ? `<p class="by">${escapeHtml(combo.languages.join(' / '))} title of ${escapeHtml(only.label)}</p>` : '';
    panelEntries = [];
    panelLists = [];
    let body = '';
    const comboName = state.filters.map(filter => filter.name || filter.label).join(' · ');
    const comboEntries = entriesFor(combo.albums.slice().sort(byYear).flatMap(album => combo.songs.get(album) || []), combo.languages);
    if (!combo.albums.length) {
      body = '<section><p class="by">No film or album has all of these together. Remove a filter to widen it.</p></section>';
    } else if (only) {
      const rows = listenRows(only, combo.languages);
      if (rows) body += `<section><h3>Listen to the album</h3><div class="listen">${rows}</div></section>`;
      const songs = combo.songs.get(only);
      body += songs.length
        ? `<section><h3>Songs · ${songs.length}</h3><ul class="songs">${songs.map(song => songRow(song, '', combo.languages)).join('')}</ul></section>`
        : '<section><p class="by">No songs on this album match all of these.</p></section>';
    } else {
      body += `<section><h3>Films &amp; albums</h3>${albumList(combo.albums, combo.languages)}</section>`;
      if (combo.albums.length <= EXPAND_MATCHES) {
        combo.albums.forEach(album => {
          const songs = combo.songs.get(album);
          if (songs.length) body += `<section><h3>${escapeHtml(album.alias || album.label)} · ${songs.length} songs</h3><ul class="songs">${songs.map(song => songRow(song, '', combo.languages)).join('')}</ul></section>`;
        });
      }
    }
    panelTitles.innerHTML = `<p class="kind">Filtered by</p><div class="facts filters">${chips}</div><h2>${escapeHtml(heading)}</h2>${known}${songActions(comboName, comboEntries)}`;
    panelBody.innerHTML = body;
    panel.hidden = false;
    document.body.classList.add('has-panel');
    panelBody.scrollTop = 0;
    renderSongView();
  }

  function renderPanel() {
    if (state.combo) { renderCombo(); return; }
    const node = state.focus;
    panelEntries = [];
    panelLists = [];
    let titles = '', body = '';
    if (node.type === 'album') {
      const director = node.director ? nodesById.get('p:' + personKey(node.director)) : null;
      const facts = [node.yearNode].concat(Array.from(node.languages).map(language => nodesById.get('l:' + slug(language)))).filter(Boolean);
      titles = `<p class="kind">${escapeHtml(node.kind)}</p><h2>${escapeHtml(node.label)}</h2>`
        + (director ? `<p class="by">Directed by ${nodeButton(director)}</p>` : '')
        + (facts.length ? `<div class="facts">${facts.map(fact => (
          `<button type="button" class="t-${fact.type}" data-node="${escapeHtml(fact.id)}">${escapeHtml(fact.name || fact.label)}</button>`
        )).join('')}</div>` : '')
        + songActions(node.label, entriesFor(Array.from(node.songs.values())));
      const rows = listenRows(node);
      if (rows) body += `<section><h3>Listen to the album</h3><div class="listen">${rows}</div></section>`;
      if (node.songs.size) {
        const songs = Array.from(node.songs.values());
        body += `<section><h3>Songs · ${songs.length}</h3><ul class="songs">${songs.map(song => songRow(song)).join('')}</ul></section>`;
      }
      const singers = Array.from(node.people.keys()).map(key => nodesById.get('p:' + key)).filter(Boolean);
      if (singers.length) {
        body += `<section><h3>Voices · ${singers.length}</h3><div class="chips">${singers.map(person => (
          `<button type="button" data-node="${escapeHtml(person.id)}">${escapeHtml(person.label)}</button>`
        )).join('')}</div></section>`;
      }
      const writers = Array.from(node.lyricists.keys()).map(key => nodesById.get('p:' + key)).filter(Boolean);
      if (writers.length) {
        body += `<section><h3>Lyrics · ${writers.length}</h3><div class="chips">${writers.map(person => (
          `<button type="button" class="t-lyricist" data-node="${escapeHtml(person.id)}">${escapeHtml(person.label)}</button>`
        )).join('')}</div></section>`;
      }
      if (!rows && !node.songs.size && !singers.length && !writers.length) body = '<section><p class="by">No links or song list for this one yet.</p></section>';
    } else if (node.type === 'song') {
      const song = node.song;
      const album = node.album;
      const first = song.sources.find(source => source.entry);
      titles = `<p class="kind t-song">Song</p><h2>${escapeHtml(song.name)}</h2>`
        + `<p class="by">From ${nodeButton(album)}${album.year ? ' · ' + album.year : ''}</p>`
        + (first ? `<div class="song-actions"><button type="button" data-play="${remember(first.entry)}">▶ Play${first.label ? ' ' + escapeHtml(first.label) : ''}</button>`
          + `<button type="button" data-add="${panelEntries.length - 1}">+ Add to playlist</button></div>` : '');
      // Every provider the album is on, for each language the song is in.
      const plays = song.sources.filter(source => source.plays.length).map(source => (
        `<div class="row">${source.label ? `<span class="lang">${escapeHtml(source.label)}</span>` : ''}`
        + (source.entry ? `<button type="button" class="pill here" data-play="${remember(source.entry)}">▶ Play here</button><button type="button" class="add" data-add="${panelEntries.length - 1}">+ Playlist</button>` : '')
        + source.plays.map(play => (
          `<a class="pill ${play.direct ? 'play-pill' : 'find-pill'}" href="${escapeHtml(play.url)}" target="_blank" rel="noopener" data-provider="${play.provider}" title="${playTitle(song, source, play)}">${PROVIDER_ICONS[play.provider]}${play.direct ? '▶ ' : 'Album on '}${PROVIDER_NAMES[play.provider]}</a>`
        )).join('') + '</div>'
      )).join('');
      const searched = song.sources.some(source => source.plays.some(play => !play.direct));
      body += plays ? `<section><h3>Play</h3><div class="listen">${plays}</div>${searched ? '<p class="note">▶ opens the song itself. “Album on” opens the album there, where the song’s own link is not known yet.</p>' : ''}</section>`
        : '<section><p class="by">No link to play this one yet.</p></section>';
      const singers = Array.from(song.singers.keys()).map(key => nodesById.get('p:' + key)).filter(Boolean);
      body += singers.length
        ? `<section><h3>Credited on this song</h3><div class="chips">${singers.map(person => (
          `<button type="button" data-node="${escapeHtml(person.id)}">${escapeHtml(person.label)}</button>`
        )).join('')}</div></section>`
        : '<section><h3>Sung by</h3><p class="by">The singers of this song are not listed separately yet; the album page shows everyone on it.</p></section>';
      const writers = Array.from(song.lyricists.keys()).map(key => nodesById.get('p:' + key)).filter(Boolean);
      if (writers.length) {
        body += `<section><h3>Lyrics by</h3><div class="chips">${writers.map(person => (
          `<button type="button" class="t-lyricist" data-node="${escapeHtml(person.id)}">${escapeHtml(person.label)}</button>`
        )).join('')}</div></section>`;
      }
      const others = Array.from(album.songs.values()).filter(other => other !== song);
      if (others.length) body += `<section><h3>More from ${escapeHtml(album.label)}</h3><ul class="songs">${others.map(other => songRow(other)).join('')}</ul></section>`;
    } else if (node.type === 'person') {
      const roles = Array.from(node.roles).join(' · ');
      const personEntries = entriesFor(personSongs(node).map(item => item.song));
      titles = `<p class="kind t-${node.kind}">${escapeHtml(roles)}</p><h2>${escapeHtml(node.label)}</h2>`
        + `<p class="by">${node.albums.length} ${node.albums.length === 1 ? 'album' : 'albums'}${node.id === COMPOSER_ID ? ' he is credited on as a performer or director' : ' with A. R. Rahman'}</p>`
        + songActions(node.label, personEntries);
      body = `<section><h3>Albums</h3>${albumList(node.albums)}</section>`;
      if (node.songs.length) {
        body += `<section><h3>Songs · ${node.songs.length}</h3><ul class="songs">${node.songs.map(item => songRow(item.song, item.album.label)).join('')}</ul></section>`;
      }
    } else {
      const list = node.albums.slice().sort((a, b) => a.year - b.year || a.label.localeCompare(b.label));
      const name = node.type === 'language' ? node.name : node.label;
      const entries = albumEntries(list, node.type === 'language' ? [node.name] : null);
      titles = `<p class="kind t-${node.type}">${node.type === 'language' ? 'Language' : 'Year'}</p><h2>${escapeHtml(name)}</h2><p class="by">${list.length} ${list.length === 1 ? 'film or album' : 'films and albums'}</p>`
        + songActions(`${name} songs`, entries);
      body = `<section><h3>Films &amp; albums</h3>${albumList(list)}</section>`;
    }
    panelTitles.innerHTML = titles;
    panelBody.innerHTML = body;
    panel.hidden = false;
    document.body.classList.add('has-panel');
    panelBody.scrollTop = 0;
    renderSongView();
  }

  // ---------- Player view ----------
  // The same search and filters as the graph, shown as a list of songs to
  // play: a singer lists every song they are on, a language every song in
  // it, an album its tracks. It narrows while typing, as the graph does.
  // Names in the list open what they name.
  const songView = document.getElementById('songview');

  // One row per song: the version it plays (in the chosen languages, or
  // its first playable one) and its other languages as extra buttons.
  // A person's songs: the ones they are credited on, and for a director
  // (who is credited on films, not songs) every song of their films.
  function personSongs(node) {
    const list = [];
    const seen = new Set();
    const add = (song, album) => { if (!seen.has(song)) { seen.add(song); list.push({ song, album }); } };
    (node.directed || []).slice().sort(byYear).forEach(album => album.songs.forEach(song => add(song, album)));
    node.songs.forEach(item => add(item.song, item.album));
    return list;
  }

  function songItems() {
    const items = [];
    const typed = state.filters.length ? null : state.typed;
    const combo = state.combo || (typed && typed.combo);
    const push = (song, album, languages) => {
      const all = song.sources.filter(source => !languages || !languages.length || languages.includes(source.language));
      if (!all.length) return;
      const playable = all.filter(source => source.entry);
      if (languages && languages.length) {
        (playable.length ? playable : all.slice(0, 1)).forEach(source => items.push({ song, album, source, others: [] }));
      } else {
        const main = playable[0] || all[0];
        items.push({ song, album, source: main, others: playable.filter(source => source !== main) });
      }
    };
    const fromAlbums = (list, languages) => list.slice().sort(byYear).forEach(album => album.songs.forEach(song => push(song, album, languages)));
    if (combo) {
      combo.albums.slice().sort(byYear).forEach(album => (combo.songs.get(album) || []).forEach(song => push(song, album, combo.languages)));
      return items;
    }
    if (typed) {
      // The songs of everything the search matched, best match first.
      const seen = new Set();
      const add = (song, album, languages) => {
        if (seen.has(song) || items.length >= TYPED_SONGS) return;
        seen.add(song);
        push(song, album, languages);
      };
      typed.nodes.forEach(match => {
        if (match.type === 'song') add(match.song, match.album);
        else if (match.type === 'person') personSongs(match).forEach(item => add(item.song, item.album));
        else albumsOf(match).slice().sort(byYear).forEach(album => album.songs.forEach(song => add(song, album, match.type === 'language' ? [match.name] : null)));
      });
      return items;
    }
    const node = state.focus;
    if (!node) return items;
    if (node.type === 'album') fromAlbums([node]);
    else if (node.type === 'song') {
      push(node.song, node.album);
      node.album.songs.forEach(song => { if (song !== node.song) push(song, node.album); });
    } else if (node.type === 'person') personSongs(node).forEach(item => push(item.song, item.album));
    else if (node.type === 'language') fromAlbums(node.albums, [node.name]);
    else fromAlbums(node.albums);
    return items;
  }

  function songViewHome() {
    const top = kind => people.filter(person => person.id !== COMPOSER_ID && person.kind === kind && !(kind === 'person' && person.roles.has('Lyricist')) && person.songs.length)
      .sort((a, b) => b.songs.length - a.songs.length).slice(0, 16);
    // Directors by how many of his films they made.
    const directors = people.filter(person => person.id !== COMPOSER_ID && person.directed.length)
      .sort((a, b) => b.directed.length - a.directed.length || a.label.localeCompare(b.label)).slice(0, 20);
    const chip = node => `<button type="button" class="t-${kindOf(node)}" data-node="${escapeHtml(node.id)}">${escapeHtml(node.name || node.label)}</button>`;
    return `<header class="sv-head"><p class="kind">Player</p><h2>Play <em>A.R.&nbsp;Rahman&rsquo;s</em> music</h2>`
      + '<p class="by">Search above for a film, song, singer, lyricist, director, year or language, and its songs line up here. Combine with commas: hariharan, tamil.</p></header>'
      + `<section class="sv-start"><h3>Languages</h3><div class="chips">${languages.slice().sort((a, b) => b.albums.length - a.albums.length).map(chip).join('')}</div></section>`
      + `<section class="sv-start"><h3>Voices</h3><div class="chips">${top('person').map(chip).join('')}</div></section>`
      + `<section class="sv-start"><h3>Lyricists</h3><div class="chips">${top('lyricist').map(chip).join('')}</div></section>`
      + `<section class="sv-start"><h3>Directors</h3><div class="chips">${directors.map(chip).join('')}</div></section>`
      + `<section class="sv-start"><h3>Years</h3><div class="chips">${years.map(chip).join('')}</div></section>`;
  }

  function songViewRow(item) {
    const { song, album, source } = item;
    const entry = source.entry;
    const key = entry ? remember(entry) : -1;
    const voices = Array.from(song.singers.keys()).map(id => nodesById.get('p:' + id)).filter(Boolean);
    const writers = Array.from(song.lyricists.keys()).map(id => nodesById.get('p:' + id)).filter(Boolean);
    const language = source.language ? nodesById.get('l:' + slug(source.language)) : null;
    const who = voices.map(person => nodeButton(person)).join(', ')
      + (writers.length ? `<span class="sv-dim"> · lyrics </span>${writers.map(person => nodeButton(person)).join(', ')}` : '');
    const where = [nodeButton(album, titleIn(album, source.language ? [source.language] : null)), album.yearNode ? nodeButton(album.yearNode) : '',
      language ? nodeButton(language, source.label) : (source.label ? escapeHtml(source.label) : '')].filter(Boolean).join('<span class="sv-dim"> · </span>');
    const others = item.others.map(other => `<button type="button" class="sv-lang" data-play="${remember(other.entry)}" title="Play the ${escapeHtml(other.label)} version">▶ ${escapeHtml(other.label || 'Play')}</button>`).join('');
    const play = bestPlay(source);
    const start = entry
      ? `<button type="button" class="sv-play" data-play="${key}" aria-label="Play ${escapeHtml(song.name)}">▶</button>`
      : (play ? `<a class="sv-play sv-out" href="${escapeHtml(play.url)}" target="_blank" rel="noopener" title="${playTitle(song, source, play)}" aria-label="${playTitle(song, source, play)}">↗</a>` : '<span class="sv-play sv-none" aria-hidden="true">·</span>');
    return `<li${entry ? ` data-key="${escapeHtml(entry.k)}"` : ''}>${start}<div class="sv-main">`
      + (entry ? `<button type="button" class="sv-title" data-play="${key}">${escapeHtml(song.name)}</button>` : `<span class="sv-title">${escapeHtml(song.name)}</span>`)
      + (who ? `<div class="sv-sub">${who}</div>` : '') + (others ? `<div class="sv-others">${others}</div>` : '') + '</div>'
      + `<div class="sv-where">${where}</div>`
      + (entry ? `<button type="button" class="sv-add" data-add="${key}" title="Add to playlist" aria-label="Add ${escapeHtml(song.name)} to the playlist">+</button>` : '')
      + '</li>';
  }

  function renderSongView() {
    if (view !== 'player') return;
    const typed = state.filters.length ? null : state.typed;
    if (!state.filters.length && !typed) { songView.innerHTML = songViewHome(); songView.scrollTop = 0; return; }
    // Nothing is open while typing, so the numbered songs start over.
    if (typed) { panelEntries = []; panelLists = []; }
    const items = songItems();
    const entries = items.filter(item => item.source.entry).map(item => item.source.entry);
    const filters = typed ? typed.filters : state.filters;
    const name = filters.map(filter => filter.name || filter.label).join(' · ') || typed.query;
    const node = state.focus;
    const kind = typed ? 'Search' : state.combo ? 'Filtered by' : node.type === 'person' ? Array.from(node.roles).join(' · ')
      : node.type === 'album' ? node.kind : node.type === 'song' ? 'Song' : node.type === 'language' ? 'Language' : 'Year';
    const chips = state.combo ? `<div class="facts filters">${filters.map(filter => (
      `<button type="button" class="t-${kindOf(filter)}" data-remove="${escapeHtml(filter.id)}" title="Remove this filter">${escapeHtml(filter.name || filter.label)} ×</button>`
    )).join('')}</div>` : '';
    const albumsCount = new Set(items.map(item => item.album)).size;
    const by = node && node.type === 'album' && node.director ? `Directed by ${nodeButton(nodesById.get('p:' + personKey(node.director)) || node, node.director)} · ` : '';
    const capped = typed && !typed.combo && items.length >= TYPED_SONGS;
    const combo = state.combo || (typed && typed.combo);
    const found = !typed || (typed.combo ? filters : typed.nodes).length > 0;
    const none = !found ? 'Nothing matches that. Try a song, film or singer.'
      : combo && !combo.albums.length ? 'No film or album has all of these together.'
        : combo ? `${combo.albums.length === 1 ? 'One film or album matches' : combo.albums.length + ' films and albums match'}, but no single song on ${combo.albums.length === 1 ? 'it' : 'them'} has all of these together.`
          : 'No songs listed for this yet.';
    songView.innerHTML = `<header class="sv-head"><p class="kind${node ? ' t-' + kindOf(node) : ''}">${escapeHtml(kind)}</p>${chips}<h2>${escapeHtml(name)}</h2>`
      + `<p class="by">${by}${capped ? 'First ' : ''}${items.length} ${items.length === 1 ? 'song' : 'songs'}${albumsCount > 1 ? ` on ${albumsCount} films and albums` : ''}${entries.length < items.length ? ` · ${entries.length} play here, ↗ opens the rest` : ''}</p>`
      + `${songActions(node && node.type === 'language' ? `${node.name} songs` : name, entries)}</header>`
      + (items.length ? `<ol class="sv-list">${items.map(songViewRow).join('')}</ol>` : `<p class="by">${none}</p>`);
    songView.scrollTop = 0;
    markPlaying();
  }

  // The song the player is on is marked in the list.
  function markPlaying() {
    const now = window.arrPlayer && window.arrPlayer.nowPlaying ? window.arrPlayer.nowPlaying() : '';
    songView.querySelectorAll('li[data-key]').forEach(row => row.classList.toggle('now', row.getAttribute('data-key') === now));
  }
  document.addEventListener('arr-player-change', markPlaying);

  songView.addEventListener('click', event => {
    const player = window.arrPlayer;
    const play = event.target.closest('[data-play]');
    if (play && player) { player.playNow(panelEntries[Number(play.getAttribute('data-play'))]); return; }
    const add = event.target.closest('[data-add]');
    if (add && player) { player.add([panelEntries[Number(add.getAttribute('data-add'))]]); return; }
    const playList = event.target.closest('[data-play-list]');
    if (playList && player) { const list = panelLists[Number(playList.getAttribute('data-play-list'))]; player.playAll(list.name, list.entries); return; }
    const addList = event.target.closest('[data-add-list]');
    if (addList && player) { player.add(panelLists[Number(addList.getAttribute('data-add-list'))].entries); return; }
    const remove = event.target.closest('[data-remove]');
    if (remove) { setFilters(state.filters.filter(filter => filter.id !== remove.getAttribute('data-remove')), { mirror: true }); return; }
    const target = event.target.closest('[data-node]');
    const node = target && nodesById.get(target.getAttribute('data-node'));
    if (!node) return;
    // A singer, lyricist, director or album opens on its own; a year or a
    // language narrows what is open ("Hariharan", then "Telugu").
    if ((node.type === 'year' || node.type === 'language') && state.filters.length) pick(node); else select(node, { mirror: true });
  });

  panel.addEventListener('click', event => {
    const player = window.arrPlayer;
    const play = event.target.closest('[data-play]');
    if (play && player) { player.playNow(panelEntries[Number(play.getAttribute('data-play'))]); return; }
    const add = event.target.closest('[data-add]');
    if (add && player) { player.add([panelEntries[Number(add.getAttribute('data-add'))]]); return; }
    const playList = event.target.closest('[data-play-list]');
    if (playList && player) { const list = panelLists[Number(playList.getAttribute('data-play-list'))]; player.playAll(list.name, list.entries); return; }
    const addList = event.target.closest('[data-add-list]');
    if (addList && player) { player.add(panelLists[Number(addList.getAttribute('data-add-list'))].entries); return; }
    const provider = event.target.closest('[data-provider]');
    if (provider) {
      preferredProvider = provider.getAttribute('data-provider');
      try { window.localStorage.setItem('explore-provider', preferredProvider); } catch (error) { /* storage can be blocked */ }
      return;
    }
    const remove = event.target.closest('[data-remove]');
    if (remove) {
      const left = state.filters.filter(filter => filter.id !== remove.getAttribute('data-remove'));
      setFilters(left, { mirror: true });
      return;
    }
    const target = event.target.closest('[data-node]');
    if (!target) return;
    const node = nodesById.get(target.getAttribute('data-node'));
    if (node) pick(node);
  });
  document.getElementById('panel-close').addEventListener('click', () => clearSelection());

  // ---------- Search ----------
  const input = document.getElementById('search');
  // A phone's search box is too narrow for the whole prompt.
  const wideSearch = input.placeholder;
  const narrowScreen = window.matchMedia('(max-width: 760px)');
  const fitPlaceholder = () => { input.placeholder = narrowScreen.matches ? 'Search songs, films, people…' : wideSearch; };
  fitPlaceholder();
  if (narrowScreen.addEventListener) narrowScreen.addEventListener('change', fitPlaceholder);
  const results = document.getElementById('results');
  const clearButton = document.getElementById('search-clear');
  let options = [];
  // Whether choosing an option keeps the typed filters (a film from a
  // combined search) or opens it on its own.
  let optionNarrows = [];
  let comboFound = null;
  let activeOption = -1;

  function choose(index) {
    const node = options[index];
    if (!node) return;
    if (optionNarrows[index] && comboFound) {
      setFilters(comboFound.includes(node) ? comboFound : comboFound.filter(filter => filter.type !== 'album').concat(node), { mirror: true });
    } else if (comboFound && comboFound.includes(node)) {
      // One of the typed filters: apply all of them together.
      setFilters(comboFound, { mirror: true });
    } else select(node);
    input.blur();
  }

  // How well one typed word matches an entry: 0 for no match, higher for
  // closer. Exact text beats a spelling variant, which beats a typo.
  function termScore(term, sound, bones, entry) {
    const at = entry.text.indexOf(term);
    if (at === 0) return 12;
    if (at > 0) return /[^a-z0-9]/.test(entry.text[at - 1]) ? 10 : 7;
    if (term.length < 3) return 0;
    if (entry.compact.indexOf(term) !== -1) return 6;
    // Sounds like the start of a word; a longer sound may also run across
    // words ("pachaniyai" in "Pachai Niramae").
    if (sound.length >= 2 && entry.sounds.some(word => word.indexOf(sound) === 0)) return 5;
    if (sound.length >= 3 && entry.soundsCompact.indexOf(sound) !== -1) return 4;
    // Same consonants, other vowels: Amrutha for Amritha.
    if (bones && entry.skeletons.some(word => word === bones)) return 4;
    const limit = term.length >= 8 ? 2 : term.length >= 4 ? 1 : 0;
    if (!limit) return 0;
    for (let i = 0; i < entry.words.length; i++) {
      if (entry.words[i][0] === term[0] && prefixDistance(term, entry.words[i], limit) <= limit) return 3;
      if (entry.sounds[i][0] === sound[0] && prefixDistance(sound, entry.sounds[i], 1) <= 1 && sound.length >= 4) return 2;
    }
    return 0;
  }

  function runSearch(query) {
    const terms = fold(query).split(/[^a-z0-9]+/).filter(Boolean);
    if (!terms.length) return [];
    const sounds = terms.map(soundKey);
    const bones = terms.map(skeletonFor);
    const whole = terms.join(' ');
    const scored = [];
    for (const entry of searchIndex) {
      let score = 0;
      for (let i = 0; i < terms.length; i++) {
        const points = termScore(terms[i], sounds[i], bones[i], entry);
        if (!points) { score = 0; break; }
        score += points;
      }
      if (!score) continue;
      score /= terms.length;
      // A match that accounts for most of the name beats one buried in a long title.
      score += Math.min(1, whole.replace(/ /g, '').length / (entry.compact.length || 1)) * 2;
      if (entry.text === whole) score += 6;
      else if (entry.text.indexOf(whole) === 0) score += 2;
      scored.push({ entry, score });
    }
    scored.sort((a, b) => b.score - a.score || b.entry.weight - a.entry.weight || a.entry.text.length - b.entry.text.length);
    return scored;
  }

  function markTerms(text, terms) {
    const folded = fold(text);
    // fold() keeps one character per character, so positions carry over.
    if (folded.length !== text.length) return escapeHtml(text);
    const marks = new Array(text.length).fill(false);
    terms.forEach(term => {
      let at = folded.indexOf(term);
      while (at !== -1) { for (let i = at; i < at + term.length; i++) marks[i] = true; at = folded.indexOf(term, at + term.length); }
    });
    let html = '', open = false;
    for (let i = 0; i < text.length; i++) {
      if (marks[i] !== open) { html += marks[i] ? '<mark>' : '</mark>'; open = marks[i]; }
      html += escapeHtml(text[i]);
    }
    return html + (open ? '</mark>' : '');
  }

  // The films and albums a node stands for.
  function albumsOf(node) {
    if (node.type === 'album') return [node];
    if (node.type === 'song') return [node.album];
    return node.albums;
  }

  function resultMeta(node) {
    if (node.type === 'album') return [node.kind, node.year || ''].filter(Boolean).join(' · ');
    if (node.type === 'song') {
      const languages = node.song.sources.map(source => source.label).filter(Boolean);
      return [node.album.label, languages.length ? Array.from(new Set(languages)).join(' / ') : (node.album.year || '')].filter(Boolean).join(' · ');
    }
    const count = `${node.albums.length} ${node.albums.length === 1 ? 'album' : 'albums'}`;
    if (node.type !== 'person') return `${node.type === 'year' ? 'Year' : 'Language'} · ${count}`;
    return `${Array.from(node.roles).join(' · ')} · ${count}`;
  }

  function updateResults() {
    const query = input.value.trim();
    clearButton.hidden = !input.value;
    const terms = fold(query).split(/[^a-z0-9]+/).filter(Boolean);
    // Typing starts a new search: whatever was open gives way to it.
    if (state.filters.length) clearSelection(true);
    state.mirrored = false;
    state.preview = false;
    comboFound = null;
    if (!terms.length) {
      const wasSearching = Boolean(state.matches);
      state.matches = null;
      state.typed = null;
      state.preview = false;
      closeResults();
      refreshActive();
      renderSongView();
      if (wasSearching) fitSoon();
      requestDraw();
      return;
    }
    dock();
    const cap = window.innerWidth <= 760 ? GRAPH_MATCHES_NARROW : GRAPH_MATCHES;
    options = [];
    optionNarrows = [];
    let html = '';
    const addOption = (node, words, narrows, name) => {
      html += `<li class="option" role="option" id="option-${options.length}" aria-selected="false" data-index="${options.length}">`
        + `<span class="name t-${kindOf(node)}">${node.type === 'song' ? '♪ ' : ''}${markTerms(name || node.name || node.label, words)}</span>`
        + `<span class="meta">${escapeHtml((name && name !== node.label ? node.label + ' · ' : '') + resultMeta(node))}</span></li>`;
      options.push(node);
      optionNarrows.push(Boolean(narrows));
    };
    const parts = query.split(',').map(part => part.trim()).filter(Boolean);
    if (parts.length > 1) {
      // Commas combine filters: each part is read as its best match, and
      // the result is the films and albums that have all of them.
      const filters = parts.map(part => {
        const hit = runSearch(part)[0];
        return { part, node: hit ? hit.entry.node : null };
      });
      const found = filters.filter(filter => filter.node);
      comboFound = Array.from(new Set(found.map(filter => filter.node)));
      const combo = combine(comboFound);
      const list = combo.albums;
      // The graph previews exactly what choosing these filters would show.
      state.matches = comboNodes(comboFound, combo);
      state.preview = true;
      state.typed = { query, filters: comboFound, combo };
      html += `<li class="group" role="presentation">${comboFound.length > 1 ? 'Filters · applied together' : 'Filters'}</li>`;
      filters.forEach(filter => {
        if (filter.node) addOption(filter.node, fold(filter.part).split(/[^a-z0-9]+/).filter(Boolean));
        else html += `<li class="empty" role="presentation">No match for “${escapeHtml(filter.part)}”</li>`;
      });
      if (found.length > 1) {
        html += `<li class="group" role="presentation">With all of them · ${list.length}</li>`;
        if (!list.length) html += '<li class="empty" role="presentation">No film or album has all of these together.</li>';
        list.slice(0, COMBINED_RESULTS).forEach(album => addOption(album, [], true));
      }
    } else {
      const scored = runSearch(query);
      // The graph itself is the result: it narrows to what matched.
      state.matches = new Set(scored.slice(0, cap).map(item => item.entry.node));
      // The Player lists the songs of the same matches.
      state.typed = { query, filters: [], nodes: Array.from(state.matches) };
      const groups = ['Films & albums', 'People', 'Songs', 'Years & languages'];
      const bestOf = group => { const hit = scored.find(item => item.entry.group === group); return hit ? hit.score : 0; };
      groups.sort((a, b) => bestOf(b) - bestOf(a));
      groups.forEach(group => {
        const seen = new Set();
        const hits = scored.filter(item => item.entry.group === group && !seen.has(item.entry.node) && seen.add(item.entry.node)).slice(0, RESULTS_PER_GROUP);
        if (!hits.length) return;
        html += `<li class="group" role="presentation">${escapeHtml(group)}</li>`;
        hits.forEach(item => addOption(item.entry.node, terms, false, item.entry.name));
      });
    }
    if (!options.length && parts.length < 2) html = '<li class="empty" role="presentation">Nothing matches that. Try a song, film or singer.</li>';
    results.innerHTML = html;
    results.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    setActiveOption(options.length ? 0 : -1);
    refreshActive();
    renderSongView();
    fitSoon(1.5);
  }

  function setActiveOption(index) {
    activeOption = index;
    results.querySelectorAll('.option').forEach(option => {
      const selected = Number(option.getAttribute('data-index')) === index;
      option.setAttribute('aria-selected', selected ? 'true' : 'false');
      if (selected) option.scrollIntoView({ block: 'nearest' });
    });
    if (index >= 0) input.setAttribute('aria-activedescendant', 'option-' + index);
    else input.removeAttribute('aria-activedescendant');
  }

  function closeResults() {
    results.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    options = [];
    activeOption = -1;
  }

  input.addEventListener('input', updateResults);
  input.addEventListener('focus', () => { if (input.value.trim() && !state.filters.length) updateResults(); });
  input.addEventListener('keydown', event => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (!options.length) return;
      event.preventDefault();
      const step = event.key === 'ArrowDown' ? 1 : -1;
      setActiveOption((activeOption + step + options.length) % options.length);
    } else if (event.key === 'Enter') {
      if (activeOption >= 0 && options[activeOption]) {
        event.preventDefault();
        choose(activeOption);
      }
    } else if (event.key === 'Escape') {
      if (!results.hidden) { event.stopPropagation(); closeResults(); }
    }
  });
  results.addEventListener('mousedown', event => event.preventDefault());
  results.addEventListener('click', event => {
    const option = event.target.closest('.option');
    if (!option) return;
    choose(Number(option.getAttribute('data-index')));
  });
  clearButton.addEventListener('click', () => {
    input.value = '';
    updateResults();
    input.focus();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') clearSelection();
    else if (event.key === '/' && document.activeElement !== input) { event.preventDefault(); input.focus(); }
    // Typing anywhere on the page starts a search.
    else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey && event.key !== ' '
      && !/^(INPUT|BUTTON|A)$/.test((document.activeElement || document.body).tagName)) input.focus();
  });

  // "Explore" in the top bar goes back to the start: nothing searched,
  // nothing open, the whole graph and the headline.
  document.getElementById('explore-home').addEventListener('click', event => {
    event.preventDefault();
    clearSelection(true);
    input.value = '';
    clearButton.hidden = true;
    state.mirrored = false;
    state.matches = null;
    state.typed = null;
    state.preview = false;
    state.hover = null;
    closeResults();
    document.body.classList.remove('docked');
    refreshActive();
    state.follow = null;
    moveCamera(0, 0, HOME_ZOOM);
    if (view === 'player') { dock(); renderSongView(); }
    try { history.replaceState(null, '', location.pathname + location.search); } catch (error) { /* file: pages */ }
  });

  // ---------- Start ----------
  function selectFromHash() {
    if (window.arrPlayer && window.arrPlayer.openShared(location.hash, key => entriesByKey.get(key))) {
      try { history.replaceState(null, '', location.pathname + location.search); } catch (error) { /* file: pages */ }
      return false;
    }
    const list = location.hash.slice(1).split('&').map(id => nodesById.get(decodeURIComponent(id))).filter(Boolean);
    if (list.length) setFilters(list, { fromHash: true });
    return list.length > 0;
  }

  async function start() {
    const status = document.getElementById('status');
    resize();
    window.addEventListener('resize', resize);
    // The player's column opening or folding changes the graph's width too.
    if (window.ResizeObserver) new ResizeObserver(resize).observe(canvas);
    let data;
    try {
      const response = await fetch(DATA_URL);
      if (!response.ok) throw new Error('HTTP ' + response.status);
      data = await response.json();
    } catch (error) {
      status.textContent = 'The discography could not be loaded. Check your connection and reload.';
      return;
    }
    status.hidden = true;
    buildGraph(data);
    if (window.arrPlayer && window.arrPlayer.refreshSongs) window.arrPlayer.refreshSongs(data);
    placeNodes();
    refreshActive();
    // Lay the whole graph out before the first frame.
    settle(0.985);
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(() => { active.forEach(node => { node.measured = null; }); measureLabels(); requestDraw(); });
    }
    if (window.arrPlayer) window.arrPlayer.onOpenSong(id => { const node = nodesById.get(id); if (node) select(node); });
    window.addEventListener('hashchange', selectFromHash);
    document.addEventListener('visibilitychange', () => { lastFrame = 0; requestDraw(); });
    if (!selectFromHash()) requestDraw();
    const startView = new URLSearchParams(location.search).get('view');
    if (startView === 'player') setView(startView);
    if (window.matchMedia('(pointer: fine)').matches && !location.hash) input.focus({ preventScroll: true });
  }

  start();
})();
