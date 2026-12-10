// 검색 색인 허용 기사(2026-12-10). 구글이 8월부터 기사를 거의 색인하지 않음(서치콘솔: 사이트맵 3535건 중 색인 0) —
// 해외 뉴스 자동 재작성(solo·cluster)이 사이트 품질 평가를 끌어내린 것으로 보고, 우리만의 코너만 색인시킨다.
// 같은 목록이 scripts/export_articles.py INDEXABLE_PREFIXES(사이트맵)에 있다 — 바꿀 땐 둘 다.
// 되돌리기: 이 함수가 항상 true를 반환하게 하고 사이트맵 필터를 빼면 된다.
export const INDEXABLE_PREFIXES = [
  'art_weekly_', 'literature_', 'movie_', 'explainer_', 'company_analysis_',
  'ai_digest_', 'startup_digest_', 'newtech_digest_', 'hacking_digest_', 'topnews_digest_', 'weekly_recap_',
];
export const isIndexableUrl = (url) =>
  typeof url === 'string' && INDEXABLE_PREFIXES.some((p) => url.startsWith('internal://' + p));
