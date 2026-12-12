const site = (() => {
  const labels = {
    skip: ['本文へ移動', 'Skip to content'],
    indexTitle: ['航空機リースニュース', 'Aircraft leasing news'],
    featuresTitle: ['航空業界の特集記事', 'Aviation in depth'],
    marketTitle: ['マーケット概況', 'Market overview'],
    archiveTitle: ['過去号と記事検索', 'Issues and search'],
    industry: ['業界分析', 'Industry Analysis'], future: ['航空の未来', 'Future of Aviation'],
    strategy: ['航空会社の戦略', 'Airline Strategy'], technology: ['航空機技術', 'Aircraft Technology'],
    infrastructure: ['空港・インフラ', 'Airport & Infrastructure'], culture: ['人と文化', 'People & Culture'],
    company: ['企業発表', 'Company release'], regulator: ['規制当局', 'Regulator'],
    trade: ['専門メディア', 'Trade press'], media: ['報道', 'Media'],
    news: ['ニュース', 'News'], features: ['特集', 'Features'],
    market: ['市場', 'Market'], archive: ['過去号', 'Archive'],
    latest: ['最新号', 'Latest issue'], older: ['← 前の号', '← Older'],
    newer: ['次の号 →', 'Newer →'], light: ['ライト', 'Light'], dark: ['ダーク', 'Dark'],
    language: ['英語の見出しとメニューに切り替える', 'Switch headlines and menus to Japanese'],
    updated: ['最終更新', 'Last updated'], unavailable: ['取得できず', 'Unavailable'],
    related: ['関連記事', 'Related coverage'],
    brief: ['重要ニュース', 'Top stories'], all: ['すべて', 'All'],
    original: ['原文を読む', 'Read original'], details: ['詳細分析を見る', 'Read analysis'],
    facts: ['何が起きたか', 'What happened'], impact: ['リースへの影響（AI分析）', 'Leasing impact (AI analysis)'],
    search: ['検索', 'Search'], searchArchive: ['過去号を検索', 'Search the archive'],
    more: ['さらに表示', 'Show more'], posted: ['掲載記事を見る', 'Open article'],
    lease: ['リース市場', 'Lease market'], fleet: ['機材・発注', 'Fleet & orders'],
    finance: ['航空会社財務', 'Airline finance'], regulation: ['規制・安全', 'Regulation'],
    geopolitics: ['地政学', 'Geopolitics'], sustainability: ['持続可能性', 'Sustainability'],
  };
  const routes = { news: 'index.html', features: 'features.html', market: 'market.html', archive: 'archive.html' };
  const params = new URLSearchParams(location.search);
  const datePattern = /^\d{4}-\d{2}-\d{2}$/;
  const requestedDate = params.get('date');
  const date = datePattern.test(requestedDate) ? requestedDate : null;
  let english = localStorage.getItem('aviation-lang') === 'en';
  let dark = localStorage.getItem('aviation-theme') === 'dark' ||
    (!localStorage.getItem('aviation-theme') && matchMedia('(prefers-color-scheme: dark)').matches);

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]
    ));
  }

  function sourceUrl(value) {
    try {
      const url = new URL(value);
      return ['https:', 'http:'].includes(url.protocol) ? url.href : '';
    } catch {
      return '';
    }
  }

  function label(key) {
    return labels[key][english ? 1 : 0];
  }

  function mark(key) {
    return `<span data-label="${key}">${label(key)}</span>`;
  }

  function excerpt(text, limit = 92) {
    const sentence = text?.split(/(?<=。)\s*/)[0] || '';
    const characters = Array.from(sentence);
    return characters.length > limit ? characters.slice(0, limit).join('') + '…' : sentence;
  }

  function renderHeadline(element) {
    const lang = english ? 'en' : 'ja';
    element.textContent = element.dataset[lang];
    element.lang = element.dataset[lang + 'Lang'];
  }

  function sourceLabel(article) {
    const kind = article.source_type;
    const prefix = ['company', 'regulator', 'trade', 'media'].includes(kind) ? mark(kind) + ' · ' : '';
    return prefix + esc(article.source);
  }

  function headline(article, { completeExcerpt = false } = {}) {
    const japanese = article.title_ja || (article.original_title ? article.title : '');
    const original = article.title_en || article.original_title || article.title || japanese;
    const originalLang = /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u.test(original) ? 'ja' : 'en';
    const summary = article.short_summary || article.summary || '';
    const legacyExcerpt = !japanese && originalLang === 'en' &&
      (completeExcerpt ? summary.match(/^[^。]*。/)?.[0] : excerpt(summary));
    const title = japanese || (legacyExcerpt ? `要点｜${legacyExcerpt}` : original);
    const japaneseLang = japanese || legacyExcerpt ? 'ja' : originalLang;
    return `<span data-headline data-ja="${esc(title)}" data-en="${esc(original)}"
      data-ja-lang="${japaneseLang}" data-en-lang="${originalLang}" lang="${english ? originalLang : japaneseLang}">${esc(english ? original : title)}</span>`;
  }

  function translate() {
    document.querySelectorAll('[data-label]').forEach(element => {
      element.textContent = label(element.dataset.label);
      element.lang = english ? 'en' : 'ja';
    });
    document.querySelectorAll('[data-headline]').forEach(renderHeadline);
    const language = document.getElementById('lang-toggle');
    language.querySelector('[lang="ja"]').classList.toggle('selected-language', !english);
    language.querySelector('[lang="en"]').classList.toggle('selected-language', english);
    language.title = label('language');
    language.setAttribute('aria-label', language.title);
    language.setAttribute('aria-pressed', String(english));
    const theme = document.getElementById('theme-toggle');
    theme.textContent = dark ? '☼' : '☾';
    theme.title = label(dark ? 'light' : 'dark');
    theme.setAttribute('aria-label', theme.title);
    theme.setAttribute('aria-pressed', String(dark));
  }

  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  document.getElementById('theme-toggle').addEventListener('click', () => {
    dark = !dark;
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    localStorage.setItem('aviation-theme', dark ? 'dark' : 'light');
    translate();
  });
  document.getElementById('lang-toggle').addEventListener('click', () => {
    english = !english;
    localStorage.setItem('aviation-lang', english ? 'en' : 'ja');
    translate();
  });
  translate();

  async function json(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  const archiveIndex = json('./archive/index.json').catch(() => null);

  function hasIssue(index, day, kind) {
    if (index?.pages) return index.pages[day]?.includes(kind) ?? false;
    return index?.dates?.includes(day) ?? false;
  }

  function issueUrl(kind, day) {
    return `./${routes[kind]}${day ? `?date=${encodeURIComponent(day)}` : ''}`;
  }

  function articleKey(value) {
    const source = sourceUrl(value);
    if (!source) return value;
    const url = new URL(source);
    for (const key of [...url.searchParams.keys()]) {
      if (/^(utm_source|utm_medium|utm_campaign|utm_term|utm_content|ref)$/i.test(key)) {
        url.searchParams.delete(key);
      }
    }
    return url.host + url.pathname.replace(/\/+$/, '') + url.search;
  }

  function articleLink(day, url) {
    return `${issueUrl('news', day)}#${new URLSearchParams({ article: url })}`;
  }

  function renderDateNav(kind, index, displayed, archived) {
    const dates = (index?.dates ?? []).filter(day => datePattern.test(day) && hasIssue(index, day, kind)).sort();
    const older = dates.findLast(day => day < displayed);
    const newer = archived && dates.find(day => day > displayed);
    const link = (day, key) => `<a class="date-nav-btn" href="${issueUrl(kind, day)}">${mark(key)}</a>`;
    document.getElementById('date-nav').innerHTML = `<div class="date-nav">
      ${older ? link(older, 'older') : ''}
      ${displayed ? `<time datetime="${displayed}">${displayed.replaceAll('-', '.')}</time>` : ''}
      ${newer ? link(newer, 'newer') : ''}
      ${archived ? link(null, 'latest') : ''}
    </div>`;
    if (!archived) return;
    const dateLinks = document.querySelectorAll('[data-route]');
    for (const anchor of dateLinks) {
      const target = anchor.dataset.route;
      if (target === 'archive') {
        anchor.href = `${issueUrl(target)}#issue-${displayed}`;
      } else if (target === kind || hasIssue(index, displayed, target)) {
        anchor.href = issueUrl(target, displayed);
      } else {
        anchor.href = `${issueUrl(target)}?from=${displayed}`;
      }
    }
  }

  async function loadIssue(kind, latestFile) {
    const index = await archiveIndex;
    const missing = date && index?.pages && !hasIssue(index, date, kind);
    const archived = date && !missing;
    const data = await json(archived ? `./archive/${kind}_${date}.json` : latestFile);
    const loadedAt = data.generated_at_jst ?? data.updated_at_jst;
    const timestamp = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(loadedAt) ? loadedAt : '';
    const displayed = archived ? date : timestamp.slice(0, 10);
    renderDateNav(kind, index, displayed, archived);
    const update = document.getElementById('update-time');
    const notices = [];
    if (timestamp) {
      update.innerHTML = `${mark('updated')} <time datetime="${timestamp.replace(' ', 'T')}+09:00">${timestamp.slice(11)} JST</time>`;
      if (!archived && Date.now() - Date.parse(timestamp.replace(' ', 'T') + '+09:00') > 36 * 3600000) {
        notices.push(`更新が遅れています。${timestamp.slice(0, 10)}版を表示中です。`);
      }
    }
    const fallback = missing ? date : params.get('from');
    if (datePattern.test(fallback)) {
      notices.push(`${fallback}の号がないため、最新号を表示しています。`);
    }
    document.getElementById('issue-notice').textContent = notices.join(' ');
    return data;
  }

  return { esc, mark, sourceLabel, headline, excerpt, json, archiveIndex, hasIssue, issueUrl, articleKey, articleLink, sourceUrl, loadIssue };
})();
