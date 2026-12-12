(async () => {
  const panel = document.getElementById('discovery-panel');
  if (!panel || new URLSearchParams(location.search).has('date')) return;
  const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Tokyo' }).format(new Date());
  let dismissed;
  try {
    dismissed = localStorage.getItem('aviation-discovery-dismissed');
  } catch {
    // The card can still be closed when browser storage is unavailable.
  }

  try {
    const response = await fetch('./discovery.json');
    if (!response.ok) return;
    const { date, article } = await response.json();
    if (date !== today || !article || !Array.isArray(article.story)) return;
    const identity = date + '/' + article.topic_key;
    if (dismissed === identity) return;
    const source = site.sourceUrl(article.source_url);
    if (!source) return;
    const { esc, mark } = site;
    panel.innerHTML = `
      <section class="discovery-card" aria-labelledby="discovery-title" lang="ja">
        <div class="discovery-meta">今日の航空へぇネタ · ${esc(article.genre)}</div>
        <button class="discovery-close" type="button" aria-label="今日の航空へぇネタを閉じる">×</button>
        <h2 id="discovery-title">${esc(article.title)}</h2>
        <div class="discovery-story">${article.story.map(sentence => `<p>${esc(sentence)}</p>`).join('')}</div>
        <p class="discovery-why">${esc(article.why_interesting)}</p>
        <p class="discovery-takeaway"><strong>明日話せる一言</strong>${esc(article.takeaway)}</p>
        <a class="read-link" href="${esc(source)}" target="_blank" rel="noopener">${mark('discoverySource')} · ${esc(article.source)} ↗</a>
      </section>`;
    panel.querySelector('button').addEventListener('click', () => {
      try {
        localStorage.setItem('aviation-discovery-dismissed', identity);
      } catch {
        // Dismissal still works for this page view.
      }
      panel.replaceChildren();
      (document.querySelector('#daily-news h2') || document.getElementById('main-content'))?.focus({ preventScroll: true });
    });
  } catch (error) {
    console.warn('The daily aviation discovery is unavailable.');
  }
})();
