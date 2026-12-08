# -*- coding: utf-8 -*-
"""팩트체크용 뉴스 검색(구글 뉴스 RSS, 키·비용 없음). 웹 검색 도구가 당일 국내 속보를 못 잡을 때 먼저 쓴다.
사용: python scripts/news_search.py "인터넷우체국 해킹" [--en] [--days 7] [--n 15]
출력: 발행시각(KST) | 매체 | 제목 | 링크(구글 뉴스 경유 — 브라우저 패널로 열면 원문으로 이동).
2026-12-08 신설(사용자: 웹 검색이 안 돼 오류를 못 고친다). PC에서만 확인됨 — Cloudflare Workers에선 503."""
import sys, urllib.request, urllib.parse, email.utils, datetime, xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
KST = datetime.timezone(datetime.timedelta(hours=9))


def search(q, en=False, days=7, n=15):
    loc = "hl=en-US&gl=US&ceid=US:en" if en else "hl=ko&gl=KR&ceid=KR:ko"
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q + f' when:{days}d')}&{loc}"
    xml = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20).read()
    out = []
    for it in ET.fromstring(xml).iter("item"):
        when = email.utils.parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST)
        out.append((when, it.findtext("source") or "", it.findtext("title") or "", it.findtext("link") or ""))
    return out[:n]  # 구글 관련도 순서 유지(날짜순으로 정렬하면 다른 사건이 앞에 온다)


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda k, d: int(a[a.index(k) + 1]) if k in a else d  # noqa: E731
    q = " ".join(x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in ("--days", "--n")))
    if not q:
        raise SystemExit(__doc__)
    rows = search(q, "--en" in a, opt("--days", 7), opt("--n", 15))
    print(f"[{q}] {len(rows)}건")  # 0건도 건수로 남긴다
    for when, src, title, link in rows:
        print(f"{when:%m-%d %H:%M} | {src} | {title}\n    {link}")
