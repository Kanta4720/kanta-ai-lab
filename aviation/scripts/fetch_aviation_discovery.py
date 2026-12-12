"""Publish one sourced aviation discovery per JST day, when evidence is sufficient."""

import json
import os
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from openai import OpenAI
from ai_errors import CreditsExhausted, check_rate_limit
from build_search_index import canonical_url
from fetch_aviation_features import prepare_feature
from sources import JST, fetch_from_rss, select_candidates

GENRES = ["機体の仕組み", "歴史", "航空会社の戦略", "空港", "パイロット・整備", "事故と安全", "ニュース", "小ネタ"]
MODEL = os.environ.get("OPENAI_MODEL", "gpt-6-luna")

RULES = """
毎日の「航空へぇネタ」を1本作る。
タイトルはひと目で気になる短い一文。1本1テーマ。
ジャンルは機体の仕組み／歴史／航空会社の戦略／空港／パイロット・整備／事故と安全／ニュース／小ネタのどれか1つ。
短い話は3〜5文、合計250文字以内。なぜおもしろいかは1〜2文。明日話せる一言は、誰かにそのまま言える一文。
日本語カジュアル、短く、ちょっと熱く。飛行機好きの友達が話してる感じ。
専門用語はその場で一言で言い換える。数字や事実は提示された原文で確認できるものだけ。
原文に書かれた企業の提案・開発・試験と、すでに普及した事実を区別する。
同じテーマは繰り返さない。過去のタイトルやtopic_keyを確認し、言い換えによる再掲載も避ける。
仕事（リースや機体価値）につながる視点は一言だけならOK。主役にはしない。
投資や売買のアドバイス、説教、勉強の押しつけ、長い講義は禁止。
事故を扱う場合は被害を面白がらず、安全の仕組みや改善に焦点を置く。
薄い材料しかない日、事実を確認できない日、過去のテーマしかない日は publish=false にする。
"""

def valid_story(story, history):
    if not isinstance(story, dict) or story.get("publish") is not True:
        return False
    limits = {"title": 60, "topic_key": 100, "why_interesting": 200, "takeaway": 100}
    for key, limit in limits.items():
        if not isinstance(story.get(key), str) or not 1 <= len(story[key].strip()) <= limit:
            return False
    if story.get("genre") not in GENRES:
        return False
    sentences = story.get("story")
    if not isinstance(sentences, list) or not 3 <= len(sentences) <= 5:
        return False
    if any(not isinstance(s, str) or not s.strip() or len(s) > 150 for s in sentences):
        return False
    if sum(len(sentence) for sentence in sentences) > 350:
        return False
    topic = unicodedata.normalize("NFKC", story["topic_key"]).strip()
    for old in history:
        if unicodedata.normalize("NFKC", old["topic_key"]).strip() == topic:
            return False
        if SequenceMatcher(None, old["title"], story["title"]).ratio() >= .8:
            return False
    return True


def generate(candidates, history, client):
    if not candidates:
        return None
    sources = [
        {"index": index, "title": article["title"], "text": article["content"][:6000]}
        for index, article in enumerate(candidates)
    ]
    prompt = RULES + "\n過去の掲載テーマ:\n" + json.dumps(history, ensure_ascii=False) + """
出力はJSON。publish=falseだけでもよい。掲載できる場合は以下の形式。
{"publish":true,"title":"短いタイトル","topic_key":"テーマを具体的かつ簡潔に示す日本語",
"genre":"ジャンル","story":["1文目。","2文目。","3文目。"],
"why_interesting":"意外なポイント1〜2文。","takeaway":"明日話せる一言。",
"source_index":0}
出典は候補から1つだけ選ぶ。
候補原文:
""" + json.dumps(sources, ensure_ascii=False)

    response = client.chat.completions.create(
        model=MODEL, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": "You edit a short, factual aviation story. Return JSON."},
                  {"role": "user", "content": prompt}],
    )
    story = json.loads(response.choices[0].message.content)
    if not valid_story(story, history):
        return None
    index = story.get("source_index")
    if type(index) is not int or not 0 <= index < len(candidates):
        return None
    source = candidates[index]
    review = client.chat.completions.create(
        model=MODEL, response_format={"type": "json_object"},
        messages=[{"role": "system", "content":
                   "あなたは事実確認の編集者。本文の主張と出典を照合し、数字・固有名詞・時期・因果関係・一般化・試験段階の扱い・"
                   "明日話せる一言の正確さを確認する。原文だけで裏付けられない主張や過去テーマとの重複、"
                   "専門用語の未説明、投資助言があればapproved=false。問題なければtrue。JSONで返す。"},
                  {"role": "user", "content": json.dumps({
                      "story": story, "source": source["content"][:6000], "history": history,
                  }, ensure_ascii=False)}],
    )
    if json.loads(review.choices[0].message.content).get("approved") is not True:
        return None
    return {key: story[key] for key in ("title", "topic_key", "genre", "story", "why_interesting", "takeaway")} | {
        "source": source["source"], "source_url": source["url"],
    }


def main():
    root = Path(__file__).resolve().parents[1]
    day = str(datetime.now(JST).date())
    archive = root / "archive"
    target = archive / f"discovery_{day}.json"
    current = root / "discovery.json"
    if target.exists():
        current.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
        print("今日の航空へぇネタは生成済みです。")
        return 0
    history = []
    used_urls = set()
    for path in sorted(archive.glob("discovery_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        article = data.get("article")
        if article:
            history.append({"title": article["title"], "topic_key": article["topic_key"]})
            used_urls.add(canonical_url(article["source_url"]))
    candidates = [
        article for article in select_candidates(fetch_from_rss(), features=True)
        if canonical_url(article["url"]) not in used_urls
    ][:8]
    with ThreadPoolExecutor(max_workers=4) as pool:
        prepared = [article for article in pool.map(prepare_feature, candidates) if article][:4]
    article = generate(prepared, history, OpenAI())
    payload = json.dumps({"date": day, "article": article}, ensure_ascii=False, indent=2) + "\n"
    archive.mkdir(exist_ok=True)
    target.write_text(payload, encoding="utf-8")
    current.write_text(payload, encoding="utf-8")
    print("航空へぇネタを1本掲載します。" if article else "今日は十分な新しいネタがないため掲載を見送ります。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CreditsExhausted as quota:
        print(f"::warning::{quota}")
        raise SystemExit(42)
    except Exception as error:
        try:
            check_rate_limit(error)
        except CreditsExhausted as quota:
            print(f"::warning::{quota}")
            raise SystemExit(42)
        print(f"::warning::航空へぇネタを更新できませんでした: {type(error).__name__}")
        raise SystemExit(1)
