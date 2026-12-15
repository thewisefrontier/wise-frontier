"""343337 오늘의 영화 듄: 파트 2 — 개봉연도 2023(위키데이터 min) 오표기, 제작국을 촬영지로 서술. 12/15 정정."""
import movie_writer as mw
assert mw.lead_year("《듄: 파트 2》는 2024년 미국의 SF 영화로") == 2024
assert mw.lead_year("Dune: Part Two is a 2024 American epic space opera film") == 2024
assert mw.lead_year("") is None
c = ["미국", "캐나다", "아랍에미리트", "헝가리", "뉴질랜드", "이탈리아", "요르단", "감비아"]
b = "첫 문단이다.\n\n미국, 캐나다, 헝가리, 뉴질랜드 등 다채로운 로케이션 촬영을 했다. 다른 문장이다."
o = mw.drop_country_location_sentences(b, c)
assert "로케이션" not in o and "다른 문장이다" in o and "첫 문단" in o
assert mw.drop_country_location_sentences("요르단과 헝가리에서 촬영했다.", c) == "요르단과 헝가리에서 촬영했다."
print("ok")
