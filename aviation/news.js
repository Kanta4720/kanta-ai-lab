(() => {
  const categories = {
    'Lease Market': 'lease', 'Fleet & Orders': 'fleet', 'Airline Finance': 'finance',
    Regulations: 'regulation', Geopolitics: 'geopolitics', Sustainability: 'sustainability',
  };
  const { esc, mark, headline } = site;
  const app = document.getElementById('app');

  function card(article, index) {
    const source = site.sourceUrl(article.url);
    const category = Object.hasOwn(categories, article.category) ? mark(categories[article.category]) : esc(article.category);
    const digest = article.summary || article.short_summary;
    const impact = article.short_lease_impact || article.lease_impact?.split(/(?<=。)\s*/)[0];
    const sections = [
      ['背景', article.background],
      ['業界への影響（AI分析）', article.why_it_matters],
      ['リースへの影響（AI分析）', article.lease_impact === impact ? '' : article.lease_impact],
    ];
    return `<article class="news-card" id="news-${index}" data-category="${esc(article.category)}">
      <p class="news-meta"><b>${category}</b>  ${site.sourceLabel(article)}${article.published_at ? ` · ${esc(article.published_at.slice(0, 10))}` : ''}</p>
      <h2 tabindex="-1">${headline(article)}</h2>
      ${digest ? `<p class="digest">${esc(digest)}</p>` : ''}
      ${impact ? `<p class="impact"><strong>${mark('impact')}</strong> ${esc(impact)}</p>` : ''}
      ${source ? `<a class="original-link" href="${esc(source)}" target="_blank" rel="noopener">${mark('original')} ↗</a>` : ''}
      ${sections.some(([, text]) => text) ? `<details>
        <summary>${mark('details')}</summary>
        ${sections.filter(([, text]) => text).map(([label, text]) => `<h3>${label}</h3><p>${esc(text)}</p>`).join('')}
      </details>` : ''}
      <div class="related-slot" data-article="${index}"></div>
    </article>`;
  }

  function render(data) {
    const brief = data.todays_brief || [];
    const articles = [];
    const positions = new Map();
    for (const article of [...brief, ...Object.values(data.categories || {}).flat()]) {
      const key = site.articleKey(article.url || article.title);
      if (!positions.has(key)) {
        positions.set(key, articles.length);
        articles.push(article);
      }
    }
    if (!articles.length) {
      app.textContent = 'ニュースがありません。';
      return;
    }

    const filters = [['', 'all'], ...Object.entries(categories)];
    const counts = new Map();
    for (const article of articles) counts.set(article.category, (counts.get(article.category) || 0) + 1);
    app.innerHTML = `
      <div class="news-layout">
        <div class="news-filters" aria-label="カテゴリー">
          ${filters.map(([category, label]) => {
            const count = category ? counts.get(category) || 0 : articles.length;
            return `<button type="button" data-filter="${esc(category)}" aria-pressed="${!category}" ${count ? '' : 'disabled'}>${mark(label)} <span>${count}</span></button>`;
          }).join('')}
        </div>
        ${brief.length ? `<details class="news-brief" ${matchMedia('(min-width: 960px)').matches ? 'open' : ''}><summary>${mark('brief')} (${brief.length})</summary>
          <ol>${brief.map(article => {
            const index = positions.get(site.articleKey(article.url || article.title));
            return `<li><a class="brief-link" href="#news-${index}" data-article="${index}">${headline(article)}</a>
              <p>${esc(article.source)}</p></li>`;
          }).join('')}</ol></details>` : ''}
        <div class="article-list">${articles.map(card).join('')}</div>
      </div>`;

    const buttons = [...app.querySelectorAll('[data-filter]')];
    const cards = [...app.querySelectorAll('.news-card')];
    function filter(category) {
      for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.filter === category));
      for (const element of cards) element.hidden = Boolean(category && element.dataset.category !== category);
    }
    function openArticle(index) {
      const element = cards[index];
      if (!element) return;
      if (element.hidden) filter('');
      const details = element.querySelector('details');
      if (details) details.open = true;
      element.querySelector('h2').focus({ preventScroll: true });
      element.scrollIntoView({ block: 'start' });
    }
    for (const button of buttons) button.addEventListener('click', () => filter(button.dataset.filter));
    for (const link of app.querySelectorAll('.brief-link')) {
      link.addEventListener('click', event => {
        event.preventDefault();
        const index = Number(link.dataset.article);
        history.replaceState(null, '', site.articleLink(new URLSearchParams(location.search).get('date'), articles[index].url || articles[index].title));
        if (matchMedia('(max-width: 959px)').matches) link.closest('details').open = false;
        openArticle(index);
      });
    }
    function openFromHash() {
      const key = site.articleKey(new URLSearchParams(location.hash.slice(1)).get('article'));
      if (positions.has(key)) openArticle(positions.get(key));
    }
    window.addEventListener('hashchange', openFromHash);
    openFromHash();
    related.mount(app, articles);
  }

  site.loadIssue('news', './news.json').then(render).catch(error => {
    console.error(error);
    app.textContent = 'ニュースの読み込みに失敗しました。';
  });
})();
