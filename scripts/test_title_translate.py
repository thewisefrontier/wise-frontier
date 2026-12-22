import json
from datetime import datetime
import title_translate as tt

rows = [
 {"id": 1, "title_en": "Rolex, dernière victime d'une vague de vol de données"},
 {"id": 2, "title_en": "Neymar extends Santos contract"},                 # 영어 -> 제외
 {"id": 3, "title_en": "Murió el cantante tras un accidente", "title_tr": "x"},  # 이미 번역 -> 제외
 {"id": 4, "title_en": "Fête du village à Lyon"},                         # 외국어지만 태그 없음 -> 제외
 {"id": 5, "title_en": "وفاة الفنان المصري"},
]
t = tt.pick_targets(rows)
assert [r["id"] for r in t] == [1, 5], t
assert len(tt.pick_targets(rows * 100, limit=7)) == 7
assert tt.time_gate(datetime(2026, 12, 23, 5, 10)) and not tt.time_gate(datetime(2026, 12, 23, 5, 40)) and not tt.time_gate(datetime(2026, 12, 23, 6, 0))

ok = lambda p: json.dumps({"1": " Rolex, latest victim of data theft wave ", "5": "Death of Egyptian artist", "99": "bogus"})
r = tt.translate_titles(ok, t)
assert r == {1: "Rolex, latest victim of data theft wave", 5: "Death of Egyptian artist"}, r
assert tt.translate_titles(lambda p: None, t) == {} and tt.translate_titles(lambda p: "not json {", t) == {}
assert tt.translate_titles(ok, []) == {}

class C:  # budget
    def __init__(s, v=None, boom=False): s.v, s.boom = v, boom
    def execute(s, *a):
        if s.boom: raise RuntimeError
    def fetchone(s): return (s.v,)
assert tt.budget_ok(C(300), "2026-12-22") and not tt.budget_ok(C(450), "2026-12-22") and not tt.budget_ok(C(boom=True), "2026-12-22")
print("title_translate ok")
