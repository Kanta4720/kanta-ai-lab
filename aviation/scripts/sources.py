"""Collect dated aviation sources and balance candidates before AI analysis."""

import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

import feedparser
import requests
import trafilatura

from build_search_index import canonical_url

JST = timezone(timedelta(hours=9))
FEEDS = [
    ("AerCap", "company", "Lease Market", "https://www.aercap.com/news-media/press-releases/rss"),
    ("EASA", "regulator", "Regulations", "https://www.easa.europa.eu/en/newsroom-and-events/news/feed.xml"),
    ("Boeing", "company", "Fleet & Orders", "https://boeing.mediaroom.com/news-releases-statements?pagetemplate=rss"),
    ("Air Cargo News", "trade", "Fleet & Orders", "https://www.aircargonews.net/feed/"),
    ("Aviation Wire", "trade", "Fleet & Orders", "https://www.aviationwire.jp/feed"),
    ("TRAICY", "trade", "Fleet & Orders", "https://www.traicy.com/feed/"),
    ("AirInsight", "trade", "Fleet & Orders", "https://airinsight.com/feed/"),
    ("AirlineGeeks", "trade", "Airline Finance", "https://www.airlinegeeks.com/feed/"),
    ("The Air Current", "trade", "Fleet & Orders", "https://theaircurrent.com/feed/"),
    ("Leeham News", "trade", "Fleet & Orders", "https://leehamnews.com/feed/"),
    ("AeroTime", "trade", "Airline Finance", "https://www.aerotime.aero/feed"),
    ("Simple Flying", "trade", "Fleet & Orders", "https://simpleflying.com/feed/"),
]

LEASE = re.compile(r"\b(?:lessors?|leas(?:e|es|ing|ed|eback)|aercap|avolon|aircraft financ\w*)\b|リース|航空機金融", re.I)
BUSINESS = re.compile(
    r"\b(?:fleet|orders?|deliver\w*|backlog|freighters?|conversion|production|airworthiness|"
    r"certification|engines?|maintenance|MRO|bankruptcy|insolvency|restructuring|earnings|"
    r"financing|debt|profits?|losses|grounding|grounded|sanctions|airspace|emissions|SAF|"
    r"directives?|safety bulletin|regulations?|rulemaking|operating results|revenues?|liquidity|"
    r"acquisition|merger|retire\w*|aircraft sales?|supply chain|tariffs?|expan\w*|network|routes?|"
    r"cyberattacks?|cybersecurity|data breach|outage|system failure|service disruption|"
    r"assembly line|final assembly|new plant|supplier base)\b|"
    r"導入|退役|発注|受注|契約|納入|引き渡し|引渡し|決算|増資|経営破綻|整備|耐空性|貨物機|資金調達|運航停止|"
    r"路線|就航|拡大|増便|不正アクセス|サイバー攻撃|システム障害|サービス停止|情報漏えい|"
    r"組立工場|最終組立|サプライヤー", re.I)
EXCLUDE = re.compile(
    r"\b(?:military|fighter|missiles?|warplanes?|bombers?|b-\s?52|combat|USAF|NATO|army|navy|air force|"
    r"sponsored|advertorial|giveaway|credit cards?|points and miles)\b|戦闘機|軍用機|ミサイル|航空券セール|キャンペーン", re.I)


def fetch_full_content(url):
    try:
        response = requests.get(url, timeout=12)
        response.raise_for_status()
        return trafilatura.extract(response.content, include_comments=False, include_tables=False, deduplicate=True)
    except (requests.RequestException, ValueError, TypeError) as error:
        print(f"[本文] {urlsplit(url).hostname}: {error}")
        return None


def previous_urls(now, features):
    archive = Path(__file__).resolve().parents[1] / "archive"
    prefix = "features" if features else "news"
    urls = set()
    for days in range(1, 8):
        day = (now - timedelta(days=days)).date()
        path = archive / f"{prefix}_{day}.json"
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        groups = [data.get("features", []), data.get("todays_brief", []), *data.get("categories", {}).values()]
        urls.update(canonical_url(item["url"]) for group in groups for item in group if item.get("url"))
    return urls


def read_feed(feed):
    source, kind, category, url = feed
    articles = []
    try:
        response = requests.get(url, timeout=12)
        response.raise_for_status()
        entries = feedparser.parse(response.content).entries
        for entry in entries[:30]:
            published = entry.get("published_parsed") or entry.get("updated_parsed")
            if not published or not entry.get("link") or not entry.get("title"):
                continue
            date = datetime(*published[:6], tzinfo=timezone.utc).astimezone(JST)
            content = unescape(re.sub(r"<[^>]+>", " ", entry.get("summary", ""))).strip()
            articles.append({
                "title": entry.title.strip(), "url": entry.link, "source": source,
                "source_type": kind, "default_category": category, "content": content,
                "published_at": date.strftime("%Y-%m-%d %H:%M"),
            })
        print(f"[RSS] {source}: {len(articles)} dated entries")
    except (requests.RequestException, ValueError, TypeError) as error:
        print(f"[RSS] {source}: {error}")
    return articles


def fetch_from_rss():
    with ThreadPoolExecutor(max_workers=6) as pool:
        return [item for group in pool.map(read_feed, FEEDS) for item in group]


def select_candidates(articles, *, features=False):
    now = datetime.now(JST)
    ranked = []
    for item in articles:
        try:
            parts = urlsplit(item["url"])
            date = datetime.strptime(item["published_at"], "%Y-%m-%d %H:%M").replace(tzinfo=JST)
        except (ValueError, TypeError):
            continue
        if parts.scheme not in ("http", "https") or not parts.hostname:
            continue
        official = item.get("source_type") in ("company", "regulator")
        if not timedelta(0) <= now - date <= timedelta(days=7 if official else 3):
            continue
        title = item["title"]
        if EXCLUDE.search(title) or "/partner-content/" in parts.path:
            continue
        if item.get("source_type") is None and not re.search(
            r"airline|aircraft|aviation|airbus|boeing|aercap|avolon|airway|airport|airspace|airworthiness", title, re.I
        ):
            continue
        if features:
            score = 3 if re.search(
                r"\b(?:why|how|analysis|explainer|history|design|technology|strategy|economics)\b|なぜ|仕組み|歴史|設計|技術|戦略",
                title, re.I
            ) else 1
        else:
            score = 3 if LEASE.search(title) else 2 if BUSINESS.search(title) else 0
        if not features and not score:
            continue
        ranked.append((score, official, date, item))

    seen_urls = previous_urls(now, features)
    seen_titles = []
    counts = Counter()
    selected = []
    for _, _, _, item in sorted(ranked, key=lambda row: row[:3], reverse=True):
        source = item["source"]
        url = canonical_url(item["url"])
        title = re.sub(r"[^\w]+", " ", item["title"].casefold()).strip()
        if not title or url in seen_urls or counts[source] >= (3 if features else 2):
            continue
        if any(SequenceMatcher(None, title, previous).ratio() >= 0.85
               and re.findall(r"\d+", title) == re.findall(r"\d+", previous) for previous in seen_titles):
            continue
        selected.append(item)
        counts[source] += 1
        seen_urls.add(url)
        seen_titles.append(title)
        if len(selected) >= (30 if features else 12):
            break
    print(f"[候補] {dict(counts)}")
    return selected


def editorial_selection(articles, indices):
    """Keep the editor's ordering, with at most two stories per publisher."""
    selected = []
    counts = Counter()
    seen = set()
    for index in indices:
        if type(index) is not int or not 0 <= index < len(articles) or index in seen:
            continue
        item = articles[index]
        if counts[item["source"]] == 2:
            continue
        seen.add(index)
        counts[item["source"]] += 1
        selected.append(item)
        if len(selected) == 5:
            break
    return selected
