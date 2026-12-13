import retry_example_images as r
assert r.tries_and_last([]) == (0, "")
assert r.tries_and_last([{"note": "최초 게시", "timestamp": "2026-12-13 09:00"},
                         {"note": "예시 이미지 재시도 1/6: 적합한 인물 사진 없음", "timestamp": "2026-12-14 06:00"}]) == (1, "2026-12-14")
# 인물이 없거나 위키 사진이 없으면 교체하지 않는다
assert r.find_photo("가격 인상", "본문", lambda *a, **k: "인물: 없음") is None
print("ok")
