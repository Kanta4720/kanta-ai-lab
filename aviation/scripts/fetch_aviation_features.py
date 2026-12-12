#!/usr/bin/env python
# coding: utf-8

import os
import json
import sys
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


def select_and_summarize(candidates):
    """AI で面白い記事を3〜5本選び、日本語要約を生成する"""
    if not candidates:
        return []

    # 候補リストを AI に渡して選定
    listing = [f"{i}: [{c['source']}] {c['title']}" for i, c in enumerate(candidates)]
    select_prompt = f"""以下の航空業界ニュース候補から、航空業界に興味を持つ読者にとって「面白い・知識が深まる・驚きがある」記事を最大5本選んでください。
航空機リース・機材価値・航空会社の経営や技術の背景を掘り下げた記事を優先し、同じ話題の重複を避けてください。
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
        indices = result.get("selected_indices", [])[:5]
        selected = editorial_selection(candidates, indices)
    except Exception as e:
        check_rate_limit(e)
        print(f"[選定エラー] {e}")
        selected = editorial_selection(candidates, range(len(candidates)))

    print(f"[選定] {len(selected)} 本を選択")

    # 各記事を要約
    features = []
    for art in selected:
        content = art["content"]
        full = fetch_full_content(art["url"])
        if full and len(full) > len(content):
            content = full

        if len(content.strip()) < 200:
            continue

        summary_prompt = f"""以下の航空業界記事を、日本語の雑誌特集記事として書き直し、JSON形式で出力してください。

記事タイトル: {art['title']}
記事内容:
{content[:6000]}

【出力要件】
本文にある情報を根拠にし、情報が足りない場合は指定の文字数より正確さを優先。企業発表や予測は事実と区別する。
数字・企業名・日付・固有名詞・技術用語を積極的に使い、表面的な言い換えは不可。
記事の取得状況や「原文からは分からない」といった執筆過程の説明は書かない。
未公表の条件が読者の判断を左右する場合は、何を注視すべきかとその理由を具体的に述べる。根拠のある見通しがなければ outlook は空文字にする。
同じ説明を見出し、リード、本文、要点で繰り返さない。独立した記事を構成できる材料がなければ publishable を false にする。

出力形式:
{{
  "publishable": true,
  "title_en": "原題が日本語なら英訳、英語なら空文字",
  "title_ja": "読者が思わず読みたくなる日本語見出し（35文字以内、数字や驚きのある表現を使う）",
  "lead": "【2〜3文】記事の核心を伝える導入文。何が起きたか・なぜ重要かを端的に示し、読者を引き込むリード文（日本語）",
  "body": "読み手の理解に必要な具体的な事実・背景を段落ごとに整理した本文。文数を埋めるために一般論を追加しない。段落は改行（\\n）で区切ること（日本語）",
  "analysis": "本文の事実から導ける具体的な業界への影響（日本語）。新しい論点がなければ空文字",
  "outlook": "【2〜3文】今後の見通し。今後起こりうる展開・注目すべきマイルストーン・読者が何に注目すべきかを具体的に書く（日本語）",
  "key_points": ["要点が複数ある場合のみ、短い日本語で記載。本文が短い場合は配列を空にする"],
  "category": "Industry Analysis / Future of Aviation / Airline Strategy / Aircraft Technology / Airport & Infrastructure / People & Culture のいずれか1つ",
  "reading_minutes": 記事全体を読むのにかかる推定分数（整数）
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
            if result.get("publishable") is False or not result.get("body", "").strip():
                continue
            features.append({
                "title":           result.get("title_ja", art["title"]),
                "publishable": true,
  "title_en":        result.get("title_en", ""),
                "source_type":     art.get("source_type", "media"),
                "original_title":  art["title"],
                "source":          art["source"],
                "url":             art["url"],
                "published_at":    art["published_at"],
                "category":        result.get("category", "Industry Analysis"),
                "reading_minutes": result.get("reading_minutes", 5),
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
