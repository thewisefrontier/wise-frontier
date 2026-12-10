# -*- coding: utf-8 -*-
"""매시간 자동 실행(GitHub Actions): 최신 '오늘의 해킹' 기사를 스레드에 한 줄기(첫 글 + 사건별 댓글)로 올린다.
이미 올린 기사면 바로 종료(매시간 불러도 안전). 상태는 data/threads_hacking_state.json(커밋해 다음 실행에서도 유지).
2026-12-05: PC 작업 스케줄러(D:\\thewise\\hacking-social)에서 이 저장소로 이식 — 이 기사 자체가
ai_digest.py hacking(이 저장소)에서 나와 분리할 이유가 없었다. 토큰 자동갱신은 Actions가 자기
GitHub Secret을 못 고쳐 뺐다 — scripts/threads_token_refresh.py로 로컬에서 월 1회 수동(또는 PC
작업 스케줄러로) 갱신한다."""
import os, re, sys, json, subprocess
sys.stdout.reconfigure(encoding="utf-8")
import threads_digest as td
from db import now_kst  # Actions 러너는 UTC라 KST 기준 "오늘"/"몇시"는 이걸로 계산해야 한다

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
STATE = os.path.join(REPO_ROOT, "data", "threads_hacking_state.json")

STOP = {"해킹", "해킹으로", "유출", "개인정보", "정보", "고객", "회원", "서비스", "시스템", "사고", "공격", "홈페이지", "피해", "이용자"}


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def save_state(s):
    json.dump(s, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def drop_covered(secs, aid):
    """이전 연재(최근 3일)에서 이미 다룬 사건(소제목 고유어 2개 이상 겹침)은 스레드에서 뺀다."""
    import psycopg2
    cur = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15).cursor()
    cur.execute("select summary_ko from articles where url like 'internal://hacking_digest_%%' and id<>%s order by url desc limit 3", (aid,))
    kw = lambda h: {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", h) if not w.isdigit() and w not in STOP}
    prev = [kw(h) for (b,) in cur.fetchall() for h, _ in td.sections(b or "")]
    out = [(h, b) for h, b in secs if not any(len(kw(h) & k) >= 2 for k in prev)]
    if len(out) < len(secs):
        print("이미 다룬 사건 제외:", [h[:20] for h, _ in secs if (h, _) not in out])
    return out


def is_verified(aid):
    import psycopg2
    cur = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15).cursor()
    cur.execute("select update_log::text like '%%교차 확인%%' from articles where id=%s", (aid,))
    r = cur.fetchone()
    return bool(r and r[0])


def main():
    s = load_state()
    aid, body = td.load_article()
    kst = now_kst()
    today = kst.strftime("%Y%m%d")
    if not td.article_url(aid).endswith(today) and kst.hour >= 9 and s.get("gen_tried") != today:
        # 새벽 자동 생성이 실패해 오늘 기사가 없으면 이 실행에서 한 번 직접 만든다(하루 1회)
        s["gen_tried"] = today
        save_state(s)
        print("오늘 기사 없음 → ai_digest.py hacking 직접 실행")
        subprocess.run([sys.executable, "scripts/ai_digest.py", "hacking"], cwd=REPO_ROOT, timeout=1500,
                        env={**os.environ, "PYTHONIOENCODING": "utf-8"}, check=False)
        aid, body = td.load_article()
    if s.get("article") == aid and s.get("finished"):
        return  # 이미 올림
    # 12/8 사용자 지시: 스레드는 팩트체크(웹 검색 교차 확인, update_log에 기록) 뒤에 올린다 — 12/8 기사 339757은 정정 전 문장이 그대로 올라갔다.
    if not is_verified(aid) and "--dry" not in sys.argv:
        print("팩트체크 전이라 게시 보류", aid)
        return
    secs = drop_covered(td.sections(body), aid)
    # 날짜 구절이 깨진 문장("지난 도", "경으로", "부터 사이")이 든 사건은 올리지 않는다(12/8 기사 339757 사고 — 이미 올라간 글은 수정 불가)
    import ai_digest
    broken = lambda b: ai_digest.has_dangling_date(" ".join(b))
    bad = [h[:25] for h, b in secs if broken(b)]
    if bad:
        print("깨진 날짜 문장 사건 제외:", bad)
        secs = [(h, b) for h, b in secs if not broken(b)]
    if not secs:
        print("기사에 사건 없음, 건너뜀", aid)
        return
    if s.get("article") != aid:  # 새 기사: 처음부터
        s = {"article": aid, "done": 0, "prev": None, "gen_tried": s.get("gen_tried")}
    m = re.search(r"hacking_digest_(\d{4})(\d{2})(\d{2})", td.article_url(aid))
    day = f"{int(m.group(2))}월 {int(m.group(3))}일" if m else "오늘"
    lim = td.room()
    posts = [f"■ 오늘의 해킹 ({day}) — 사건 {len(secs)}건을 이어서 전합니다.\n\n전체 기사: https://newsfinal.co.kr/article?id={aid}\n\n{td.TAG}"]  # 12/10 사용자 지시: 첫 글에만 기사 링크
    # 12/7부터 기사 자체가 스레드처럼 문단으로 쓰여(ai_digest.bullets_to_prose) 요약 Gemini 없이 기사 문장을 그대로 쓴다.
    posts += [td.frame(td.extend("", b, lim)) for h, b in secs]
    assert all(len(p) <= td.LIMIT for p in posts) and all("http" not in p for p in posts[1:])
    if "--dry" in sys.argv:  # 게시·상태 저장 없이 만들어진 글만 확인
        print(f"[dry] {len(posts)}개, 최대 {max(map(len, posts))}자\n\n" + "\n---\n".join(posts[:3]))
        return
    uid, tok = os.environ["THREADS_USER_ID"], os.environ["THREADS_TOKEN"]
    for k in range(s["done"], len(posts)):
        s["prev"] = td.publish(uid, tok, posts[k], s["prev"])
        s["done"] = k + 1
        save_state(s)  # 중간에 실패해도 다음 실행이 이어서 올림
        print(f"기사 {aid} {k + 1}/{len(posts)} 게시", s["prev"])
    s["finished"] = True
    save_state(s)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("실패:", type(e).__name__, str(e)[:300])
        sys.exit(1)
