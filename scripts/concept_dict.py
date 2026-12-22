"""언어 중립 개념 사전(2026-12-22 초안). 개념 하나에 여러 언어의 뉴스 단어를 묶어, 번역 없이 제목에 개념 태그를 붙인다.
라틴 문자는 앞 단어 경계 필요(접미사 허용), CJK·아랍·키릴은 부분문자열.
쓰임: (1) 번역 대상 선별(태그가 있는 외국어 제목만 번역) (2) 코너 매칭 (3) 교차언어 병합의 1차 신호(같은 태그+고유명사·숫자)."""
import re

CONCEPTS = {
    "hacking": ["hacker", "hacked", "hacking", "data breach", "data leak", "ransomware", "cyberattack", "cyber attack", "malware", "phishing",
        "해킹", "정보 유출", "개인정보 유출", "랜섬웨어", "사이버 공격",
        "vol de données", "fuite de données", "violation de données", "piratage", "cyberattaque", "attaque informatique", "rançongiciel",
        "hackerangriff", "cyberangriff", "datenleck", "datendiebstahl", "gehackt",
        "ciberataque", "filtración de datos", "robo de datos", "hackeo", "fuga de datos", "brecha de seguridad",
        "attacco hacker", "attacco informatico", "furto di dati", "violazione dei dati", "fuga di dati",
        "vazamento de dados", "ataque hacker", "roubo de dados", "datalek", "cyberaanval", "datadiefstal",
        "黑客", "网络攻击", "数据泄露", "勒索软件", "ハッキング", "サイバー攻撃", "情報漏洩", "ランサムウェア", "不正アクセス",
        "хакер", "кибератак", "утечка данных", "siber saldırı", "veri sızıntısı", "هجوم إلكتروني", "اختراق"],
    "ai": ["artificial intelligence", "openai", "chatgpt", "anthropic", "deepseek", "generative ai", "large language model",
        "인공지능", "생성형 ai", "intelligence artificielle", "künstliche intelligenz", "inteligencia artificial", "inteligência artificial",
        "intelligenza artificiale", "kunstmatige intelligentie", "人工智能", "人工知能", "생성형ai", "искусственный интеллект",
        "yapay zeka", "الذكاء الاصطناعي"],
    "earthquake": ["earthquake", "지진", "séisme", "tremblement de terre", "erdbeben", "terremoto", "sismo", "aardbeving",
        "地震", "землетрясение", "deprem", "زلزال"],
    "shooting": ["shooting", "gunman", "총격", "fusillade", "schüsse", "schießerei", "tiroteo", "sparatoria", "tiroteio",
        "schietpartij", "枪击", "銃撃", "стрельба", "silahlı saldırı", "إطلاق نار"],
    "war_strike": ["airstrike", "air strike", "missile", "drone attack", "공습", "미사일", "frappe aérienne", "frappes", "missile",
        "luftangriff", "raketen", "ataque aéreo", "bombardeo", "misil", "attacco aereo", "ataque aéreo", "luchtaanval",
        "空袭", "导弹", "空爆", "ミサイル", "авиаудар", "ракет", "hava saldırısı", "غارة"],
    "arrest": ["arrested", "arrest", "indicted", "체포", "구속", "기소", "arrêté", "arrestation", "mis en examen", "festgenommen", "verhaftet",
        "detenido", "arrestado", "arrestato", "preso", "aangehouden", "gearresteerd", "逮捕", "逮捕", "арест", "tutuklandı", "اعتقال"],
    "death": ["dies", "died", "killed", "death toll", "사망", "숨져", "mort", "décès", "tué", "gestorben", "getötet",
        "muere", "murió", "fallece", "muerto", "morto", "morre", "overleden", "doodgeschoten", "死亡", "去世", "死去", "погиб", "умер",
        "hayatını kaybetti", "وفاة", "مقتل"],
    "election": ["election", "선거", "élection", "wahl", "elecciones", "elezioni", "eleições", "verkiezing", "选举", "選挙", "выборы", "seçim", "انتخابات"],
    "merger_ipo": ["acquisition", "acquires", "takeover", "ipo ", "인수", "상장", "rachat", "rachète", "übernahme", "adquisición", "adquiere",
        "acquisizione", "aquisição", "overname", "收购", "上市", "買収", "上場", "поглощение", "satın alma"],
    "fire_disaster": ["wildfire", "flood", "hurricane", "typhoon", "화재", "홍수", "태풍", "incendie", "inondation", "ouragan", "überschwemmung",
        "incendio", "inundación", "inondazione", "incêndio", "enchente", "overstroming", "洪水", "火灾", "台风", "火事", "洪水",
        "пожар", "наводнение", "yangın", "حريق", "فيضان"],
    "crash": ["plane crash", "crash", "derailment", "추락", "충돌", "accident", "collision", "déraillement", "absturz", "unfall", "accidente",
        "incidente", "acidente", "ongeluk", "坠毁", "事故", "墜落", "авария", "крушение", "kaza ", "حادث"],
    "court": ["court rules", "verdict", "sentenced", "lawsuit", "판결", "재판", "tribunal", "condamné", "procès", "urteil", "verurteilt",
        "sentencia", "condenado", "sentenza", "condannato", "sentença", "vonnis", "判决", "裁判", "判決", "приговор", "mahkeme"],
    "summit": ["summit", "정상회담", "sommet", "gipfel", "cumbre", "vertice", "cimeira", "top ontmoet", "峰会", "首脑会谈", "サミット", "首脳会談", "саммит", "zirve"],
    "protest": ["protest", "시위", "manifestation", "demonstration", "protesta", "manifestazione", "manifestação", "betoging", "抗议", "示威", "デモ", "протест", "eylem"],
    "labor_strike": ["strike", "파업", "grève", "streik", "huelga", "sciopero", "greve", "staking", "罢工", "ストライキ", "забастовка", "grev "],
    "ceasefire": ["ceasefire", "휴전", "cessez-le-feu", "waffenstillstand", "alto el fuego", "cessate il fuoco", "cessar-fogo", "staakt-het-vuren", "停火", "停戦", "перемирие", "ateşkes", "وقف إطلاق النار"],
    "tariff_sanction": ["tariff", "sanction", "관세", "제재", "droits de douane", "sanctions", "zölle", "sanktionen", "aranceles", "sanciones", "dazi", "sanzioni", "tarifas", "invoerheffing", "关税", "制裁", "関税", "пошлин", "санкци", "gümrük vergisi"],
    "resignation": ["resigns", "resignation", "step down", "사임", "사퇴", "démission", "démissionne", "rücktritt", "renuncia", "dimissioni", "demissão", "ontslag", "辞职", "辞任", "отставка", "istifa", "استقالة"],
    "central_bank": ["interest rate", "rate cut", "rate hike", "central bank", "금리", "기준금리", "taux directeur", "banque centrale", "leitzins",
        "zentralbank", "tasa de interés", "banco central", "tassi", "banca centrale", "taxa de juros", "利率", "央行", "金利", "日銀",
        "ключевая ставка", "faiz"],
}
_LAT = re.compile(r"[a-z]")
_PATS = {}
for c, ws in CONCEPTS.items():
    pats = []
    for w in ws:
        lw = w.lower()
        pats.append(re.compile(r"(?<![a-z0-9])" + re.escape(lw)) if _LAT.search(lw) and lw.isascii() or re.match(r"^[a-zà-ÿ ]+$", lw) else re.compile(re.escape(lw)))
    _PATS[c] = pats


def concepts(title: str) -> set:
    t = (title or "").lower()
    return {c for c, ps in _PATS.items() if any(p.search(t) for p in ps)}
