const related = (() => {
  const topics = [
    [/貨物.{0,5}(転用|改修|改造)|旅客.{0,7}貨物|\b(?:p2f|freighter conversions?|converted freighters?|converted.{0,28}freighter)\b/i, 4],
    [/貨物機|貨物型|貨物輸送|航空貨物|\b(?:freighters?|air cargo|cargo aircraft|cargo routes|cargo airlines?|A(?:330|350)[-0-9]*F|7(?:47|67|77)[-0-9]*F)\b/i, 2],
    [/胴体延長|運航コスト|座席当たり|\b(?:stretch(?:es|ed|ing)?|operating costs?|unit costs?)\b/i, 2],
    [/納入|引き渡し|受注残|生産(終了|増強|拡大|計画)|\b(?:deliveries|backlog|production ramp|production line|production rate)\b/i, 1],
    [/初飛行|型式証明|機体認証|\b(?:maiden flight|first flight|type certification)\b/i, 3],
    [/退役|機材更新|後継機|\b(?:retir(?:es?|ed|ement)|replace.{0,20}fleet|fleet renewal|boneyard)\b/i, 2],
    [/新規発注|受注[^残]|機材発注|\b(?:aircraft orders?|fleet orders?|orders? (?:airbus|boeing|embraer))\b/i, 2],
    [/リースバック|ウェットリース|\b(?:sale.and.leaseback|wet leas\w*|acmi)\b/i, 4],
    [/リース契約|機材リース|\b(?:lease agreements?|lease contracts?|aircraft leasing)\b/i, 2],
    [/破綻|破産|法的整理|\b(?:bankruptcy|insolvenc\w*|chapter 11)\b/i, 4],
    [/人員削減|レイオフ|\b(?:layoffs?|workforce cuts?|job cuts?)\b/i, 4],
    [/エンジン整備|部品供給|航空整備|\b(?:MRO|engine maintenance|engine overhaul|engine shortage)\b/i, 3],
    [/航空燃料|排出削減|\b(?:SAF|sustainable aviation fuel|aviation emissions)\b/i, 2],
    [/アクセシビリティ|車いす|\b(?:accessibility|wheelchair)\b/i, 4],
    [/領空閉鎖|戦争危険保険|\b(?:airspace closure|airspace disruption|war risk insurance)\b/i, 3],
    [/空港.{0,8}滑走路|\b(?:runway expansion|airport slots?)\b/i, 2],
  ];
  const accident = /事故|逸脱|墜落|衝突|行方不明|\b(?:crash|overrun|runway excursion|incident|accident|wreckage|missing|disappears?)\b/i;
  const aircraft = /\b(?:A(?:220|3[0123458]0)|7(?:17|27|37|47|57|67|77|87)|E(?:170|175|190|195)|CRJ[279]00|ATR\s?72|MD-?11)(?=[^0-9]|$)/gi;
  const { esc, mark } = site;
  let indexPromise;

  function signals(article) {
    const title = [article.title, article.title_ja, article.title_en, article.original_title].filter(Boolean).join(' ');
    const context = [article.summary, article.short_summary, article.lead, article.background].filter(Boolean).join(' ');
    const result = new Map();
    const headlineTopics = new Set();
    for (const [position, [pattern, weight]] of topics.entries()) {
      if (pattern.test(title)) {
        result.set(position, weight * 2);
        headlineTopics.add(position);
      }
      else if (pattern.test(context)) result.set(position, weight);
    }
    for (const name of context.match(aircraft) || []) result.set(name.toUpperCase(), 1);
    for (const name of title.match(aircraft) || []) {
      result.set(name.toUpperCase(), 3);
      headlineTopics.add(name.toUpperCase());
    }
    return { result, headlineTopics, accident: accident.test(title) };
  }

  function matchArticles(article, issueDate, index) {
    const selected = signals(article);
    const url = site.articleKey(article.url);
    return index.flatMap(candidate => {
      const date = candidate.article.dates.find(day => day < issueDate);
      if (!date || candidate.url === url || selected.accident !== candidate.accident) return [];
      let score = 0;
      let matchesCurrentHeadline = false;
      for (const [key, weight] of selected.result) {
        const other = candidate.result.get(key);
        if (!other) continue;
        score += weight * other * (candidate.headlineTopics.has(key) ? 1 : .25);
        matchesCurrentHeadline ||= selected.headlineTopics.has(key);
      }
      return score >= 4 && matchesCurrentHeadline ? [{ article: candidate.article, date, score }] : [];
    }).sort((a, b) => b.score - a.score || b.date.localeCompare(a.date)).slice(0, 3);
  }

  function loadIndex() {
    indexPromise ??= site.json('./related-index.json').then(articles => articles.map(article => ({
      article, url: site.articleKey(article.url), ...signals(article),
    }))).catch(error => {
      console.warn('Related articles could not be loaded', error);
      return [];
    });
    return indexPromise;
  }

  function mount(container, articles) {
    const issueDate = document.querySelector('.date-nav time')?.dateTime;
    const sections = container.querySelectorAll('.related-slot');
    if (!issueDate || !sections.length) return;

    async function fill(slot) {
      const article = articles[Number(slot.dataset.article)];
      const matches = matchArticles(article, issueDate, await loadIndex());
      if (!matches.length || !slot.isConnected) return;
      slot.innerHTML = `
        <section class="related-articles" aria-labelledby="related-title-${slot.dataset.article}">
          <h3 id="related-title-${slot.dataset.article}">${mark('related')}</h3>
          <ul>${matches.map(({ article, date }) => `<li>
            <a href="${esc(site.articleLink(date, article.url))}">
              ${site.headline(article, { completeExcerpt: true })}
              <small>${esc(article.source)} · <time datetime="${esc(date)}">${esc(date.replaceAll('-', '.'))}</time></small>
            </a>
          </li>`).join('')}</ul>
        </section>`;
    }

    if (!('IntersectionObserver' in window)) {
      sections.forEach(fill);
      return;
    }
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        fill(entry.target);
      }
    }, { rootMargin: '0px 0px 220px' });
    sections.forEach(slot => observer.observe(slot));
  }

  return { mount };
})();
