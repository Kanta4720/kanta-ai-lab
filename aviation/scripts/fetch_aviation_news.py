#!/usr/bin/env python
# coding: utf-8

import os
import sys
import json
import requests
from openai import OpenAI

from ai_errors import CreditsExhausted, check_rate_limit
from sources import editorial_selection, fetch_from_rss, fetch_full_content, select_candidates
from datetime import datetime, timezone, timedelta
from threading import Event
from concurrent.futures import ThreadPoolExecutor, as_completed

# --- 設定 --- #

JST = timezone(timedelta(hours=9))

NEWS_API_KEY = os.environ.get("NEWS_API_KEY")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")

client = OpenAI()
credits_exhausted = Event()

CATEGORIES = ["Lease Market", "Fleet & Orders", "Airline Finance", "Regulations", "Geopolitics", "Sustainability"]

# NewsAPI クエリ（航空機リース業界に特化）
NEWSAPI_QUERIES = [
    {"q": "aircraft leasing lease rate",                                                              "category": "Lease Market"},
    {"q": 'AerCap OR "Air Lease" OR Avolon OR "SMBC Aviation" OR "BOC Aviation" OR "DAE Capital"',   "category": "Lease Market"},
    {"q": "Boeing 737 MAX OR Airbus A320neo OR aircraft delivery order backlog",                      "category": "Fleet & Orders"},
    {"q": "airline bankruptcy OR airline finance OR airline revenue OR airline earnings",              "category": "Airline Finance"},
    {"q": "EASA airworthiness directive OR FAA aircraft regulation OR aircraft safety recall",         "category": "Regulations"},
    {"q": "aviation sanctions OR airline geopolitics OR aircraft embargo OR airspace closure",        "category": "Geopolitics"},
    {"q": "sustainable aviation fuel SAF OR aviation carbon emissions OR airline net-zero",           "category": "Sustainability"},
]

def fetch_from_newsapi():
    """NewsAPI から航空業界ニュースを収集する"""
    if not NEWS_API_KEY:
        print("[NewsAPI] NEWS_API_KEY が設定されていません。スキップします。")
        return []

    from_date = (datetime.now(timezone.utc) - timedelta(hours=25)).strftime('%Y-%m-%dT%H:%M:%SZ')
    articles  = []

    for qconf in NEWSAPI_QUERIES:
        try:
            resp = requests.get(
                "https://newsapi.org/v2/everything",
                params={
                    "q":        qconf["q"],
                    "language": "en",
                    "sortBy":   "publishedAt",
                    "from":     from_date,
                    "pageSize": 5,
                },
                headers={"X-Api-Key": NEWS_API_KEY},
                timeout=15,
            )
            data = resp.json()
            if data.get("status") != "ok":
                print(f"[NewsAPI] エラー: {data.get('message', 'unknown')}")
                continue

            for art in data.get("articles", []):
                title = art.get("title") or ""
                url   = art.get("url")   or ""
                if not title or not url or url == "https://removed.com":
                    continue

                # publishedAt を JST に変換
                pub_date = None
                raw_dt = art.get("publishedAt")
                if raw_dt:
                    try:
                        dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).astimezone(JST)
                        pub_date = dt.strftime("%Y-%m-%d %H:%M")
                    except Exception:
                        pass

                # description + content を結合してコンテキストとして使用
                desc    = art.get("description") or ""
                content = art.get("content")     or ""
                combined = f"{desc}\n\n{content}".strip()

                articles.append({
                    "title":            title,
                    "url":              url,
                    "source":           art.get("source", {}).get("name", "NewsAPI"),
                    "default_category": qconf["category"],
                    "content":          combined,
                    "published_at":     pub_date,
                })

            print(f"[NewsAPI] '{qconf['q'][:40]}...' → {len(data.get('articles', []))} 件取得")

        except Exception as e:
            print(f"[NewsAPI] クエリ失敗 '{qconf['q'][:40]}': {e}")

    print(f"[NewsAPI] 合計 {len(articles)} 件収集")
    return articles

def analyze_with_ai(content, title):
    """AI で記事を分析・要約する"""
    if not content:
        return None

    prompt = f"""以下の航空業界ニュース記事を精読し、航空機リース業界のプロフェッショナル向けに詳細な分析レポートをJSON形式で出力してください。

記事タイトル: {title}
記事内容:
{content[:5000]}

【出力要件】
本文に根拠のある事実だけを要約し、企業が発表した計画と確定した契約・納入を区別する。
本文が短い場合は字数より正確さを優先し、確認できない数字・経緯を補わない。見通しは推測と明示する。原文の取得状況や本文にない情報を列挙する前置きは入れない。

出力形式:
{{
  "title_en": "原題が日本語なら英訳、英語なら空文字",
  "title_ja": "原文に沿った日本語見出し（45字以内）",
  "short_summary": "主語と結論が伝わる、途中で切れていない日本語1文",
  "short_lease_impact": "一覧だけで分かる具体的なリースへの影響を日本語1文で。推測は可能性として示す",
  "summary": "一覧にそのまま表示する日本語の要約。最初の文で何が起きたかを伝え、当事者・規模・時期のうち理解に必要な事実を2〜4文でまとめる。文は最後まで書き切る",
  "background": "【2〜3文】この事象が生まれた業界的背景・歴史的経緯。なぜ今このニュースが重要になっているのかの文脈（日本語）",
  "why_it_matters": "【3〜4文】航空業界全体への影響と重要性。今後起こりうる展開の予測、他社・他市場への波及効果、見落とされがちな論点を専門家視点で解説（日本語）",
  "lease_impact": "【2〜3文】航空機リース市場への具体的な影響。リース料率・機材価値・需給バランス・リース会社の経営への波及を定量的・定性的に分析（日本語）",
  "category": "Lease Market / Fleet & Orders / Airline Finance / Regulations / Geopolitics / Sustainability のいずれか1つ"
}}
"""
    try:
        resp = client.chat.completions.create(
            model=OPENAI_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a senior aviation industry analyst with 20+ years of experience covering "
                        "commercial aviation, aircraft leasing, airline finance, and global aviation markets "
                        "for institutional investors and leasing companies. "
                        "Your analysis is precise, data-driven, uses correct industry terminology, "
                        "and provides actionable insights beyond what is directly stated in the article. "
                        "Always write in fluent, professional Japanese suitable for C-suite business readers."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        )
        return json.loads(resp.choices[0].message.content)
    except Exception as e:
        try:
            check_rate_limit(e)
        except CreditsExhausted:
            credits_exhausted.set()
            raise
        print(f"[AI] 分析エラー '{title[:50]}': {e}")
        return None

def process_article(raw):
    """1記事を処理してAI分析済みの記事dictを返す"""
    if credits_exhausted.is_set():
        return None
    print(f"Processing: {raw['title'][:70]}")
    try:
        content = raw["content"]

        # trafilatura で常にフル本文取得を試みる（NewsAPI は本文が切り捨てられるため）
        full = fetch_full_content(raw["url"])
        if full and len(full) > len(content):
            content = full

        if len(content.strip()) < 150:
            print(f"  → コンテンツ取得失敗、スキップ")
            return None

        if credits_exhausted.is_set():
            return None
        analysis = analyze_with_ai(content, raw["title"])
        if not analysis or not analysis.get("summary"):
            return None

        if analysis.get("category") not in CATEGORIES:
            analysis["category"] = raw["default_category"]
        return {
            "title":          raw["title"],
            "title_en":       analysis.get("title_en", ""),
            "source_type":    raw.get("source_type", "media"),
            "title_ja":       analysis.get("title_ja", ""),
            "short_summary":  analysis.get("short_summary", ""),
            "short_lease_impact": analysis.get("short_lease_impact", ""),
            "summary":        analysis.get("summary", ""),
            "background":     analysis.get("background", ""),
            "why_it_matters": analysis.get("why_it_matters", ""),
            "lease_impact":   analysis.get("lease_impact", ""),
            "category":       analysis.get("category", raw["default_category"]),
            "source":         raw["source"],
            "url":            raw["url"],
            "published_at":   raw["published_at"],
        }
    except CreditsExhausted:
        raise
    except Exception as e:
        print(f"[処理エラー] '{raw['title'][:50]}': {e}")
        return None

def select_top5(articles):
    """AI で重要記事 TOP5 を選定する"""
    if not articles:
        return []

    listing = [f"{i}: [{a['source']} / {a['category']}] {a['title']} — {a.get('summary', '')[:80]}" for i, a in enumerate(articles)]
    prompt  = f"""以下の航空業界ニュースから、航空機リース業界の読者に価値のある独立した記事を最大5件選び、重要度順のインデックス番号をJSON配列で返してください。
リース取引・機材動向・航空会社財務・規制リスクを重視し、同じ出来事は言語や媒体が違っても1件とする。
同じ出来事であれば当事者や規制当局の原文を優先する。重要な独立した話題を選び、件数を埋めるためだけに追加しない。同じ記事が別の話題にも触れている場合、内容が重なる記事は1本にまとめる。
独立した重要ニュースが複数ある日は、1本だけに絞らず最大5件まで選ぶ。3件以上の候補がそれぞれ別の重要な動き（機材・路線・航空会社運営・安全や規制など）を伝えている場合は、原則として少なくとも3件を選ぶ。明らかに無関係、重複、または根拠が弱い候補は除外する。

ニュース一覧:
{json.dumps(listing, ensure_ascii=False, indent=2)}

出力形式: {{"top5_indices": [番号1, 番号2, 番号3, 番号4, 番号5]}}
"""
    try:
        resp = client.chat.completions.create(
            model=OPENAI_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "You are an expert editor for an aviation leasing industry news brief."},
                {"role": "user",   "content": prompt},
            ],
        )
        result  = json.loads(resp.choices[0].message.content)
        indices = result.get("top5_indices", [])
        selected = editorial_selection(articles, indices)
        if selected:
            return ensure_brief_coverage(articles, selected)
        # An empty or malformed model selection should not silently collapse a
        # multi-story issue to one article. All inputs have already passed the
        # relevance, freshness, duplicate, and source-quality filters above.
        return ensure_brief_coverage(articles, editorial_selection(articles, range(len(articles))))
    except Exception as e:
        check_rate_limit(e)
        print(f"[TOP5選定エラー] {e}")
        return ensure_brief_coverage(articles, editorial_selection(articles, range(len(articles))))


def ensure_brief_coverage(articles, selected, minimum=3):
    """Keep a short brief from collapsing to one story when other eligible items exist."""
    goal = min(minimum, len(articles))
    if len(selected) >= goal:
        return selected[:5]

    selected_ids = {id(item) for item in selected}
    indices = [i for i, item in enumerate(articles) if id(item) in selected_ids]
    categories = {item.get("category") for item in selected}

    # Prefer another subject area first, while retaining the editor's order and
    # the existing two-stories-per-source cap.
    remaining = [i for i, item in enumerate(articles) if id(item) not in selected_ids]
    remaining.sort(key=lambda i: articles[i].get("category") in categories)
    for index in remaining:
        proposed = editorial_selection(articles, [*indices, index])
        if len(proposed) == len(indices):
            continue
        indices.append(index)
        categories.add(articles[index].get("category"))
        if len(indices) >= goal:
            break
    return editorial_selection(articles, indices)

# --- メイン処理 --- #

def main():
    unique = select_candidates(fetch_from_rss() + fetch_from_newsapi())

    # Step 3: AI 並列処理
    processed = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(process_article, raw): raw["title"] for raw in unique}
        for future in as_completed(futures):
            try:
                result = future.result()
                if result:
                    processed.append(result)
            except CreditsExhausted:
                for pending in futures:
                    pending.cancel()
                raise
            except Exception as e:
                print(f"[並列処理エラー] {futures[future][:50]}: {e}")

    if not processed:
        print("ERROR: 記事を1件も取得できませんでした。")
        sys.exit(1)

    print(f"[INFO] 合計 {len(processed)} 件の記事を処理しました。")

    processed.sort(key=lambda article: article["published_at"], reverse=True)
    # 上部の重要記事と下部のカテゴリ別ニュースを生成する
    todays_brief = select_top5(processed)
    categories = {cat: [] for cat in CATEGORIES}
    for art in processed:
        if art["category"] in categories:
            categories[art["category"]].append(art)

    # Step 6: JSON 出力
    now = datetime.now(JST).strftime("%Y-%m-%d %H:%M")
    output = {
        "generated_at_jst": now,
        "todays_brief":     todays_brief,
        "categories":       categories,
    }

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_path  = os.path.join(project_root, "news.json")

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Successfully generated news.json at {output_path}")

if __name__ == "__main__":
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        print("Error: OPENAI_API_KEY environment variable not set or empty.")
        sys.exit(1)
    try:
        main()
    except CreditsExhausted as error:
        print(f"::error::{error}")
        sys.exit(42)
