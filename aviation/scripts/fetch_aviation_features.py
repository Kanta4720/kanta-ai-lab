#!/usr/bin/env python
# coding: utf-8

import os
import json
import sys
import re
import math
from concurrent.futures import ThreadPoolExecutor
import requests
from openai import OpenAI

from ai_errors import CreditsExhausted, check_rate_limit
from sources import editorial_selection, fetch_from_rss, fetch_full_content, select_candidates
from datetime import datetime, timezone, timedelta

JST          = timezone(timedelta(hours=9))
NEWS_API_KEY = os.environ.get("NEWS_API_KEY")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")

client = OpenAI()

# 深掘り・特集系の記事を探すクエリ（直近3日間）
FEATURE_QUERIES = [
    "aviation industry analysis future",
    "aircraft technology innovation explainer",
    "airline strategy business model",
    "airport infrastructure development",
    "aviation history record milestone",
    "pilot shortage crew training aviation",
    "space aviation supersonic electric aircraft",
]

CATEGORIES = [
    "Industry Analysis", "Future of Aviation", "Airline Strategy",
    "Aircraft Technology", "Airport & Infrastructure", "People & Culture"
]


def fetch_candidates():
    """NewsAPI から特集候補記事を収集する（直近3日間）"""
    if not NEWS_API_KEY:
        print("[NewsAPI] NEWS_API_KEY が未設定。スキップ。")
        return []

    from_date = (datetime.now(timezone.utc) - timedelta(days=3)).strftime('%Y-%m-%dT%H:%M:%SZ')
    candidates = []

    for q in FEATURE_QUERIES:
        try:
            resp = requests.get(
                "https://newsapi.org/v2/everything",
                params={
                    "q":        q,
                    "language": "en",
                    "sortBy":   "relevancy",
                    "from":     from_date,
                    "pageSize": 5,
                },
                headers={"X-Api-Key": NEWS_API_KEY},
                timeout=15,
            )
            data = resp.json()
            if data.get("status") != "ok":
                continue
            for art in data.get("articles", []):
                title = art.get("title") or ""
                url   = art.get("url")   or ""
                if not title or not url or url == "https://removed.com":
                    continue

                pub_date = None
                raw_dt = art.get("publishedAt")
                if raw_dt:
                    try:
                        dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).astimezone(JST)
                        pub_date = dt.strftime("%Y-%m-%d %H:%M")
                    except Exception:
                        pass

                desc    = art.get("description") or ""
                content = art.get("content")     or ""
                combined = f"{desc}\n\n{content}".strip()

                candidates.append({
                    "title":       title,
                    "url":         url,
                    "source":      art.get("source", {}).get("name", ""),
                    "content":     combined,
                    "published_at": pub_date,
                })
        except Exception as e:
            print(f"[NewsAPI] クエリ失敗 '{q}': {e}")

    print(f"[候補] {len(candidates)} 件収集")
    return candidates


def prepare_feature(candidate):
    """Only use substantial article text that is available to the reader."""
    content = fetch_full_content(candidate["url"]) or ""
    if re.search(r"subscribe to continue reading|subscription required|会員限定記事|続きを読むには会員登録", content, re.I):
        print(f"[特集対象外] 本文の購読が必要: {candidate['title']}")
        return None
    # Japanese text carries more information per character than English text.
    japanese = len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", content)) > len(content) / 4
    if len(content.strip()) < (600 if japanese else 1000):
        print(f"[特集対象外] 詳細な本文が不足: {candidate['title']}")
        return None
    return {**candidate, "content": content}


def select_and_summarize(candidates):
    """本文を検証した候補から最大3本の読み応えある特集を作る"""
    if not candidates:
        return []

    with ThreadPoolExecutor(max_workers=5) as pool:
        candidates = [article for article in pool.map(prepare_feature, candidates) if article]
    if not candidates:
        return []
    # Select from article text, so titles and teasers alone cannot drive selection.
    listing = [
        f"{i}: [{article['source']}] {article['title']}\n{article['content'][:1800]}"
        for i, article in enumerate(candidates)
    ]
    select_prompt = f"""以下の航空業界ニュース候補から、航空業界に興味を持つ読者にとって「面白い・知識が深まる・驚きがある」記事を最大3本選んでください。
航空技術、機体設計、航空史、人材、航空会社の戦略、機材市場から、読後に新しい知識が得られる解説を選ぶ。
具体的な事例や数字、仕組みを説明できる材料のある記事を優先する。速報や短い企業発表だけで構成しない。
リース以外のテーマも含め、同じ話題の重複は避ける。
結果はJSON形式で返してください。

候補リスト:
{json.dumps(listing, ensure_ascii=False, indent=2)}

出力形式: {{"selected_indices": [番号1, 番号2, ...]}}
"""
    try:
        resp = client.chat.completions.create(
            model=OPENAI_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "You are a curator for an aviation industry magazine. Respond in JSON format."},
                {"role": "user",   "content": select_prompt},
            ],
        )
        result  = json.loads(resp.choices[0].message.content)
        indices = result.get("selected_indices", [])
        selected = editorial_selection(candidates, indices)[:3]
    except Exception as e:
        check_rate_limit(e)
        print(f"[選定エラー] {e}")
        selected = editorial_selection(candidates, range(len(candidates)))[:3]

    print(f"[選定] {len(selected)} 本を選択")

    # 各記事を要約
    features = []
    for art in selected:
        content = art["content"]

        summary_prompt = f"""以下の航空業界記事を、日本語の雑誌特集記事として書き直し、JSON形式で出力してください。

記事タイトル: {art['title']}
記事内容:
{content[:16000]}

【出力要件】
読者が何が起きたかに加え、仕組み・背景・業界への意味を理解できる特集にする。
本文・分析・見通しを合わせて目安900〜1400字。具体例や数字を読み解き、因果関係と比較を説明する。根拠に乏しい場合は publishable を false にする。
原文で確認できた事実と、そこから導く独自分析は区別する。企業発表や予測を実績として書かない。
数字・企業名・日付・固有名詞・技術用語を積極的に使い、表面的な言い換えは不可。
記事の取得状況や「原文からは分からない」といった執筆過程の説明は書かない。
未公表の条件が読者の判断を左右する場合は、何を注視すべきかとその理由を具体的に述べる。根拠のある見通しがなければ outlook は空文字にする。
同じ説明を見出し、リード、本文、要点で繰り返さない。独立した記事を構成できる材料がなければ publishable を false にする。

出力形式:
{{
  "publishable": true,
  "title_en": "原題が日本語なら英訳、英語なら空文字",
  "title_ja": "何が読み解けるかが伝わる日本語見出し（35文字以内、誇張はしない）",
  "lead": "【2〜3文】記事の核心を伝える導入文。何が起きたか・なぜ重要かを端的に示し、読者を引き込むリード文（日本語）",
  "body": "600〜900字を目安に、3〜5段落。固有の事例・技術・数字を用い、何が変わり、なぜそうなるかを説明する。リードの言い換えや原文の逐語訳を避ける。段落は改行（\\n）で区切ること（日本語）",
  "analysis": "200〜350字を目安に、本文の事実から読み解ける業界への影響、比較、利害関係を説明する（日本語）。推測は可能性と明示",
  "outlook": "【2〜3文】今後の見通し。今後起こりうる展開・注目すべきマイルストーン・読者が何に注目すべきかを具体的に書く（日本語）",
  "key_points": ["要点が複数ある場合のみ、短い日本語で記載。本文が短い場合は配列を空にする"],
  "category": "Industry Analysis / Future of Aviation / Airline Strategy / Aircraft Technology / Airport & Infrastructure / People & Culture のいずれか1つ",
  "reading_minutes": 3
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
                            "You are a senior aviation journalist with 15+ years of experience writing "
                            "in-depth feature articles for Japanese aviation and business magazines. "
                            "Your writing is precise, engaging, rich with facts and context, and assumes "
                            "a professional readership. You never summarize superficially — you explain "
                            "the 'why' and 'so what' behind every development. Always write in fluent, "
                            "natural Japanese suitable for a business magazine. Respond in JSON format."
                        ),
                    },
                    {"role": "user", "content": summary_prompt},
                ],
            )
            result = json.loads(resp.choices[0].message.content)
            if result.get("publishable") is not True or len(result.get("body", "").strip()) < 450:
                continue
            features.append({
                "title":           result.get("title_ja", art["title"]),
                "title_en":        result.get("title_en", ""),
                "source_type":     art.get("source_type", "media"),
                "original_title":  art["title"],
                "source":          art["source"],
                "url":             art["url"],
                "published_at":    art["published_at"],
                "category":        result.get("category", "Industry Analysis"),
                "reading_minutes": max(1, math.ceil(sum(len(result.get(key, "")) for key in ("lead", "body", "analysis", "outlook")) / 500)),
                "lead":            result.get("lead", ""),
                "body":            result.get("body", ""),
                "analysis":        result.get("analysis", ""),
                "outlook":         result.get("outlook", ""),
                "key_points":      result.get("key_points", []),
            })
            print(f"  ✓ 執筆完了: {result.get('title_ja', '')[:40]}")
        except Exception as e:
            check_rate_limit(e)
            print(f"  ✗ 執筆失敗 '{art['title'][:50]}': {e}")

    return features


def main():
    print("航空特集記事を収集・要約中...")

    candidates = select_candidates(fetch_from_rss() + fetch_candidates(), features=True)
    if not candidates:
        print("ERROR: 候補記事を取得できませんでした。")
        sys.exit(1)

    features = select_and_summarize(candidates)
    if not features:
        print("ERROR: 特集記事の生成に失敗しました。")
        sys.exit(1)

    now = datetime.now(JST).strftime("%Y-%m-%d %H:%M")
    output = {
        "generated_at_jst": now,
        "features": features,
    }

    script_dir  = os.path.dirname(os.path.abspath(__file__))
    output_path = os.path.join(os.path.dirname(script_dir), "features.json")

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Successfully generated features.json ({len(features)} 本) at {output_path}")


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
