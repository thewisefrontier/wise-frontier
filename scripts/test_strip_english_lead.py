from gemini_writer import strip_english_lead as f
assert f("England vs South Africa: 템바 바부마 버팀목 속 남아공, 322점 남겨") == "템바 바부마 버팀목 속 남아공, 322점 남겨"
assert f("Real Madrid: 레알 마드리드 승리") == "레알 마드리드 승리"
assert f("AI 열풍: 엔비디아 급등") == "AI 열풍: 엔비디아 급등"       # 한글이 섞인 앞부분은 건드리지 않는다
assert f("England vs South Africa") == "England vs South Africa"      # 뒤에 한글 제목이 없으면 그대로
import kr_coverage
assert "한글 표기" in kr_coverage.demand_prompt_suffix({"keyword": "england vs south africa", "traffic": 100})
print("strip_english_lead ok")
