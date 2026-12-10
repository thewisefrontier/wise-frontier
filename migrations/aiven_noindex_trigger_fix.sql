-- 2026-12-10 noindex 판정 트리거 수정(사용자 승인 "1번 진행해").
-- 버그: 1000자 미만으로 처음 발행된 solo/cluster 기사가 나중에 보강돼 1000자를 넘어도 noindex가 true로 남았다
-- (트리거가 true로만 바꾸고 false로 되돌리지 않음 — 2026-12-10 기준 187건 갇힘).
-- 수정: solo/cluster는 저장할 때마다 길이로 다시 판정(양방향). 트렌드 3종은 "같은 주제 구버전 noindex"
-- (article_store.insert_final_article)가 따로 걸어서 기존처럼 true로만 바꾼다. 다이제스트·날씨·유가·복권 규칙은 그대로.
CREATE OR REPLACE FUNCTION public.articles_set_noindex()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
begin
  if new.source <> 'NewsFinal' then
    return new;
  end if;
  -- 다이제스트: 자체 기사를 다시 묶은 페이지라 구글엔 중복 콘텐츠(2026-09-24)
  if new.category in ('날씨', '다이제스트')
    or coalesce(new.subcategory,'') ~ '^weather_'
    or coalesce(new.subcategory,'') in ('국내유가','국제유가','복권당첨정보')
    or (coalesce(new.subcategory,'') ~ '^(trend|realtrend|extrend)_'
        and length(coalesce(new.summary_ko,'')) < 1000) then
    new.noindex := true;
  elsif coalesce(new.subcategory,'') ~ '^(solo|cluster)_' then
    new.noindex := length(coalesce(new.summary_ko,'')) < 1000;
  end if;
  return new;
end $function$;
