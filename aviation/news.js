(() => {
  const issueLimit = 5;
  const { esc, mark, headline } = site;
  const app = document.getElementById('app');

  function card(article) {
    const source = site.sourceUrl(article.url);
    const digest = article.summary || article.short_summary;
    const impact = article.short_lease_impact || article.lease_impact?.split(/(?<=。)\s*/)[0];
    const sections = [
      ['背景', article.background],
      ['業界への影響（AI分析）', article.why_it_matters],
      ['リースへの影響（AI分析）', article.lease_impact === impact ? '' : article.lease_impact],
    ];
    return `<article class="news-card">
      <p class="news-meta">${site.sourceLabel(article)}${article.published_at ? ` · ${esc(article.published_at.slice(0, 10))}` : ''}</p>
      <h2 tabindex="-1">${headline(article)}</h2>
      ${digest ? `<p class="digest">${esc(digest)}</p>` : ''}
      ${impact ? `<p class="impact"><strong>${mark('impact')}</strong> ${esc(impact)}</p>` : ''}
      ${source ? `<a class="original-link" href="${esc(source)}" target="_blank" rel="noopener">${mark('original')} ↗</a>` : ''}
      ${sections.some(([, text]) => text) ? `<details>
        <summary>${mark('details')}</summary>
        ${sections.filter(([, text]) => text).map(([label, text]) => `<h3>${label}</h3><p>${esc(text)}</p>`).join('')}
      </details>` : ''}
    </article>`;
  }

  function render(data) {
    const brief = data.todays_brief || [];
    const byKey = new Map();
    for (const article of [...brief, ...Object.values(data.categories || {}).flat()]) {
      const key = site.articleKey(article.url || article.title);
      if (!byKey.has(key)) byKey.set(key, article);
    }
    if (!byKey.size) {
      app.textContent = 'ニュースがありません。';
      return;
    }

    // Older issues may have no editorial selection.
    const ranked = brief.length
      ? [...new Set(brief.map(article => byKey.get(site.articleKey(article.url || article.title))))]
      : [...byKey.values()];
    const daily = ranked.slice(0, issueLimit);
    function showIssue() {
      const key = new URLSearchParams(location.hash.slice(1)).get('article');
      const selected = byKey.get(site.articleKey(key));
      // Old search results can point to an article outside the daily selection.
      const articles = selected && !daily.includes(selected)
        ? [selected, ...daily.slice(0, issueLimit - 1)]
        : daily;
      app.innerHTML = articles.map(card).join('');
      if (!selected) return;

      const element = app.children[articles.indexOf(selected)];
      const details = element.querySelector('details');
      if (details) details.open = true;
      element.querySelector('h2').focus({ preventScroll: true });
      element.scrollIntoView({ block: 'start' });
    }

    showIssue();
    window.addEventListener('hashchange', () => {
      if (location.hash.startsWith('#article=') || !location.hash) showIssue();
    });
  }

  site.loadIssue('news', './news.json').then(render).catch(error => {
    console.error(error);
    app.textContent = 'ニュースの読み込みに失敗しました。';
  });
})();
