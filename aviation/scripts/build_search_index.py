#!/usr/bin/env python3
"""Build a deduplicated client-side search index from archived aviation news."""

import json
import os
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


ARCHIVE_FILE_RE = re.compile(r"^news_(\d{4}-\d{2}-\d{2})\.json$")
TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref"}


def canonical_url(url):
    """Remove harmless URL differences so repeated archive entries collapse."""
    parts = urlsplit(url.strip())
    query = [(key, value) for key, value in parse_qsl(parts.query) if key.lower() not in TRACKING_PARAMS]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def write_related_index(aviation_dir, articles):
    """Share article headlines and just enough context to rank related coverage."""
    path = os.path.join(aviation_dir, "related-index.json")
    keys = ("title", "title_ja", "title_en", "source", "url", "dates")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("[\n")
        for index, article in enumerate(articles):
            entry = {key: article[key] for key in keys if article.get(key)}
            summary = article.get("short_summary") or article.get("summary") or ""
            if summary:
                first_sentence, end, _ = summary.partition("。")
                entry["summary"] = summary[:max(140, min(220, len(first_sentence + end)))]
            if index:
                handle.write(",\n")
            handle.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")))
        handle.write("\n]\n")


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    aviation_dir = os.path.dirname(script_dir)
    archive_dir = os.path.join(aviation_dir, "archive")
    articles_by_url = {}
    latest_generated_at = ""

    filenames = sorted(os.listdir(archive_dir), reverse=True)
    for filename in filenames:
        match = ARCHIVE_FILE_RE.match(filename)
        if not match:
            continue
        date = match.group(1)
        with open(os.path.join(archive_dir, filename), encoding="utf-8") as handle:
            data = json.load(handle)
        if not latest_generated_at:
            latest_generated_at = data.get("generated_at_jst", "")

        collections = [data.get("todays_brief", []), *data.get("categories", {}).values()]
        for articles in collections:
            for article in articles:
                url = article.get("url", "").strip()
                if not url:
                    continue
                key = canonical_url(url)
                if key not in articles_by_url:
                    record = dict(article)
                    record["url"] = url
                    record["dates"] = []
                    articles_by_url[key] = record
                record = articles_by_url[key]
                if date not in record["dates"]:
                    record["dates"].append(date)

    articles = list(articles_by_url.values())
    articles.sort(key=lambda article: (article["dates"][0], article.get("published_at", "")), reverse=True)
    output = {
        "generated_at_jst": latest_generated_at,
        "article_count": len(articles),
        "articles": articles,
    }
    output_path = os.path.join(aviation_dir, "search-index.json")
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(output, handle, ensure_ascii=False, indent=2)
    write_related_index(aviation_dir, articles)
    print(f"Search index built: {len(articles)} unique articles")


if __name__ == "__main__":
    main()
