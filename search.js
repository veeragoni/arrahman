/* Forgiving search, shared by the discography and explore pages.
 *
 * Nothing here knows any particular title or name: it works from the
 * words the site already has.
 *
 * - fold: lower case without accents ("Ā" is "a").
 * - soundKey: how a transliterated word sounds, roughly, so "Pachchani",
 *   "Pacchani" and "Pachani", "Uff" and "Ufff", or "Kadhal" and "Kaadal"
 *   come out the same.
 * - skeleton: a word's sound without its inner vowels, which change most
 *   between transliterations: Amritha, Amrita, Amrutha and Amruta are all
 *   "amrt".
 * - prefixDistance: the fewest edits that turn a word as typed into the
 *   start of a known word (a typo-tolerant "starts with").
 * - dictionary(words).closest(term): the site's own words that a typed
 *   word most likely meant ("amrutha" → "amritha", "bomay" → "bombay",
 *   "harharan" → "hariharan"), by sound and by a typo or two. */
(function () {
  'use strict';

  function fold(text) {
    return String(text || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '');
  }

  function soundKey(word) {
    return word
      .replace(/ph/g, 'f').replace(/w/g, 'v').replace(/z/g, 's').replace(/ck|q/g, 'k')
      .replace(/([bcdgjkpst])h/g, '$1')
      .replace(/oo|ou/g, 'u').replace(/ee|ie/g, 'i').replace(/ai|ay|ei|ey/g, 'e')
      .replace(/y/g, 'i')
      .replace(/(.)\1+/g, '$1');
  }

  // The first letter, then the consonants: vowels inside a transliterated
  // word vary the most.
  function skeleton(word) {
    const sound = soundKey(word);
    return (sound.charAt(0) + sound.slice(1).replace(/[aeiou]/g, '')).replace(/(.)\1+/g, '$1');
  }
  // Only a word long enough to have a telling skeleton is matched by it.
  function skeletonFor(term) {
    const key = skeleton(term);
    return term.length >= 4 && key.length >= 3 ? key : '';
  }

  // Fewest edits that turn `term` into the start of `word`, giving up once
  // it exceeds `limit`.
  function prefixDistance(term, word, limit) {
    const columns = Math.min(word.length, term.length + limit);
    let previous = new Array(columns + 1);
    for (let j = 0; j <= columns; j++) previous[j] = j;
    for (let i = 1; i <= term.length; i++) {
      const current = [i];
      let best = i;
      for (let j = 1; j <= columns; j++) {
        const cost = term.charCodeAt(i - 1) === word.charCodeAt(j - 1) ? 0 : 1;
        current[j] = Math.min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost);
        if (current[j] < best) best = current[j];
      }
      if (best > limit) return limit + 1;
      previous = current;
    }
    return Math.min.apply(null, previous);
  }

  // How many typos a word of this length may carry.
  function typoLimit(length) {
    return length >= 8 ? 2 : length >= 4 ? 1 : 0;
  }

  function words(text) {
    return fold(text).split(/[^a-z0-9]+/).filter(Boolean);
  }

  // The site's words, to look up what a typed word was meant to be.
  function dictionary(texts) {
    const known = new Map();
    // How often each word is used: of two equally close words, the
    // common one ("bombay") is likelier meant than the rare one ("boman").
    texts.forEach(text => words(text).forEach(word => {
      if (word.length < 2) return;
      const keys = known.get(word);
      if (keys) keys.uses += 1;
      else known.set(word, { sound: soundKey(word), bones: skeleton(word), uses: 1 });
    }));
    const cache = new Map();
    return {
      has(word) { return known.has(word); },
      // Up to `max` known words for `typed`, likeliest first: same sound,
      // then sounds like the start of it or has the same consonants, then a
      // typo or two away; among equals, the most used.
      closest(typed, max) {
        const term = fold(typed);
        const key = term + '|' + (max || 8);
        if (cache.has(key)) return cache.get(key);
        const found = [];
        if (term.length >= 3) {
          const sound = soundKey(term);
          const bones = skeletonFor(term);
          const limit = typoLimit(term.length);
          known.forEach((keys, word) => {
            let rank = -1;
            if (keys.sound === sound) rank = 0;
            else if (sound.length >= 2 && keys.sound.indexOf(sound) === 0 && word.length - term.length <= 4) rank = 1;
            else if (bones && keys.bones === bones) rank = 1;
            else if (limit && word[0] === term[0]) {
              const distance = prefixDistance(term, word, limit);
              if (distance <= limit) rank = 1 + distance;
            }
            if (rank >= 0) found.push({ word, rank, uses: keys.uses, gap: Math.abs(word.length - term.length) });
          });
        }
        found.sort((a, b) => a.rank - b.rank || b.uses - a.uses || a.gap - b.gap || a.word.localeCompare(b.word));
        const result = found.slice(0, max || 8).map(item => item.word);
        cache.set(key, result);
        return result;
      },
    };
  }

  window.arrSearch = { fold, soundKey, skeleton, skeletonFor, prefixDistance, typoLimit, words, dictionary };
})();
