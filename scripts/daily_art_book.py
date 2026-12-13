# -*- coding: utf-8 -*-
"""오늘의 그림·책·영화를 스레드에 올린다. 요약=본문 앞 문장(기사에 있는 말만).
2026-12-13 D:\\thewise\\hacking-social(PC 전용, git 아님)에서 이 저장소로 이식(사용자 승인) — 문장 분리 수정(#341773) 포함.
토큰·상태 파일은 코드에 두지 않는다: THREADS_HOME(기본 D:\\thewise\\hacking-social)의 .env(THREADS_USER_ID/THREADS_TOKEN)와 art_book_state.json·post_log.txt를 읽고 쓴다.
DB는 저장소 .env의 AIVEN_SERVICE_URI. 사용: python daily_art_book.py [--dry] [art|book|movie] [기사id]"""
import os, re, sys, json, time, datetime, psycopg2
from dotenv import dotenv_values
sys.stdout.reconfigure(encoding="utf-8")
import threads_digest as td   # 같은 폴더(저장소) 버전 — api()·LIMIT만 쓴다
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = os.environ.get("THREADS_HOME", r"D:\thewise\hacking-social"); ST = os.path.join(H, "art_book_state.json")
KIND = {"art": ("internal://art_weekly%%", True), "book": ("internal://literature_%%", False),
        "movie": ("internal://movie_%%", True)}  # 2026-12-10 오늘의 영화, 포스터 첨부(공정이용 — 사용자 판단)

def _env(path, key):
    return os.environ.get(key) or dotenv_values(path).get(key)

def lead(body, n=3, budget=300):
    # 2026-12-13 #341773: "(?<=[.다])"는 "캐나다 뉴브런즈윅"처럼 낱말 끝 '다'에서도 쪼갰다 — 마침표·문단 끝에서만 자른다.
    ss = [x.strip() for para in body.split("\n") for x in re.split(r"(?<=[.!?])\s+", para) if 15 < len(x.strip()) < 160]
    out, tot = [], 0
    for x in ss:
        if len(out) == n or tot + len(x) > budget: break
        out.append(x); tot += len(x)
    return out

def build(aid, title, body, credit, with_img):
    ls = lead(body)
    t = f"■ {title.strip()}\n\n" + "\n".join(f"• {l}" for l in ls)
    if with_img and credit: t += f"\n\n{credit}"
    return t + f"\n\nhttps://newsfinal.co.kr/article?id={aid}"

def main():
    dry = "--dry" in sys.argv
    kinds = [a for a in sys.argv[1:] if a in KIND] or list(KIND)
    only = [int(a) for a in sys.argv[1:] if a.isdigit()]
    try: s = json.load(open(ST, encoding="utf-8"))
    except Exception: s = {"posted": []}
    c = psycopg2.connect(_env(os.path.join(REPO, ".env"), "AIVEN_SERVICE_URI")).cursor()
    uid, tok = _env(os.path.join(H, ".env"), "THREADS_USER_ID"), _env(os.path.join(H, ".env"), "THREADS_TOKEN")
    for k in kinds:
        pat, img = KIND[k]
        c.execute("select id,title_ko,summary_ko,image_credit,image_url from articles where is_published and url like %s order by id desc limit 1", (pat,))
        row = c.fetchone()
        if not row and not only: continue  # 아직 발행분 없음(예: 오늘의 영화 첫날 전)
        aid, t, body, cr, iu = row or (None,) * 5
        if only: aid = only[0]; c.execute("select id,title_ko,summary_ko,image_credit,image_url from articles where id=%s", (aid,)); aid, t, body, cr, iu = c.fetchone()
        if aid in s["posted"] and not only: continue
        img = img and bool(iu)  # 포스터를 못 구한 영화는 글만
        text = build(aid, t, body, cr, img)
        assert len(text) <= td.LIMIT and (not img or iu), (aid, len(text))
        if dry: print(f"--- {k} {aid} ({len(text)}자){' +이미지 '+iu if img else ''}\n{text}\n"); continue
        kw = dict(media_type="IMAGE", image_url=iu) if img else dict(media_type="TEXT")
        cid = td.api(f"{uid}/threads", text=text, access_token=tok, **kw)["id"]
        time.sleep(30)
        pid = td.api(f"{uid}/threads_publish", creation_id=cid, access_token=tok)["id"]
        s["posted"].append(aid); json.dump(s, open(ST, "w"))
        open(os.path.join(H, "post_log.txt"), "a", encoding="utf-8").write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {k} 기사 {aid} 게시 {pid}\n")
        print(k, aid, "게시", pid, flush=True)

if __name__ == "__main__":
    main()
