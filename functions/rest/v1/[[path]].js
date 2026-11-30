// /rest/v1/* — 브라우저가 예전 Supabase REST와 같은 모양으로 부르는 공개 읽기 API(2026-10-20 Supabase 이탈).
// 실제 처리는 server/pgrest.js(화이트리스트·파라미터 바인딩)가 한다.
import { db, handleTable, handleRpc, errorResponse } from '../../../server/pgrest.js';

// 2026-11-30 Market Terminal(데스크톱 앱)이 뉴스를 읽도록 테이블 읽기(GET/HEAD)에만 CORS를 연다.
// 이미 누구나 curl로 읽는 공개 데이터이고 forced 조건·숨김 컬럼은 그대로다. 쓰기(rpc POST)는 열지 않는다.
// 허용 출처는 앱(Tauri: http(s)://tauri.localhost, tauri://localhost)과 로컬 개발(localhost·127.0.0.1)뿐 —
// 다른 웹사이트의 스크립트가 방문자 브라우저로 읽어 가는 것은 막는다(쿠키·자격 증명은 아예 허용 안 함).
function allowedOrigin(origin) {
  if (!origin) return null;
  try {
    const u = new URL(origin);
    const ok = u.protocol === 'tauri:' || ['tauri.localhost', 'localhost', '127.0.0.1'].includes(u.hostname);
    return ok ? origin : null;
  } catch {
    return null;
  }
}
const corsHeaders = (origin) => {
  const allow = allowedOrigin(origin);
  const h = { vary: 'Origin' };
  if (allow) {
    h['access-control-allow-origin'] = allow;
    h['access-control-allow-methods'] = 'GET, HEAD, OPTIONS';
    h['access-control-allow-headers'] = 'content-type, range, prefer';
    h['access-control-expose-headers'] = 'content-range';
    h['access-control-max-age'] = '86400';
  }
  return h;
};
const withCors = (res, origin) => {
  const h = new Headers(res.headers);
  for (const [k, v] of Object.entries(corsHeaders(origin))) h.set(k, v);
  return new Response(res.body, { status: res.status, headers: h });
};

export async function onRequest(context) {
  const { request, env, params } = context;
  const path = Array.isArray(params.path) ? params.path : [params.path];
  if (request.method === 'OPTIONS' && path[0] !== 'rpc') {
    return new Response(null, { status: 204, headers: corsHeaders(request.headers.get('origin')) });
  }
  const sql = db(env);
  try {
    if (path[0] === 'rpc' && path.length === 2) {
      if (request.method !== 'POST') return new Response(null, { status: 405 });
      const body = await request.json().catch(() => ({}));
      return await handleRpc(sql, path[1], body);
    }
    if (path.length !== 1 || !['GET', 'HEAD'].includes(request.method)) {
      return new Response(JSON.stringify({ message: 'read-only' }), { status: 405 });
    }
    return withCors(await handleTable(sql, path[0], new URL(request.url), request.headers), request.headers.get('origin'));
  } catch (e) {
    return errorResponse(e);
  } finally {
    context.waitUntil(sql.end());
  }
}
