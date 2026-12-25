"""임시: 새 fetch_cards 결과가 DB의 product_cards 뷰와 같은지 비교 (확인 뒤 지움)."""
import json, os, sys, time
sys.path.insert(0, "build")
import build_site as bs
base, key = os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
t = time.time(); new = {c["id"]: c for c in bs.fetch_cards(base, key)}
print(f"새 방식: {len(new)}개, {time.time() - t:.1f}초")
from urllib.parse import quote
old, fails = {}, 0
for part in ("id.not.like.ali-*", "id.like.ali-*"):
    last = ""
    while True:
        cond = f"{part},id.gt.{quote(last, safe='')}" if last else part
        for n in range(12):
            try:
                page = bs.http_json(f"{base}/rest/v1/product_cards?select=*&and=({cond})&order=id&limit=1000", bs._api_headers(key)); break
            except Exception as e:
                fails += 1; time.sleep(4); page = None
        if page is None:
            print("뷰가 끝내 응답하지 않음:", part, last); break
        for c in page: old[c["id"]] = c
        if len(page) < 1000: break
        last = page[-1]["id"]
print(f"뷰: {len(old)}개 (시간 초과로 다시 시도 {fails}번)")
norm = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else ({k: norm(x) for k, x in v.items()} if isinstance(v, dict) else [norm(x) for x in v] if isinstance(v, list) else v)
keys = ("title", "category", "image_url", "note", "current_best", "last_checked", "days_observed", "observed_since", "window_min", "window_avg", "window_max", "spark")
ofk = ("mall", "base_price", "aff_url", "is_affiliate", "in_stock", "checked_at", "vendor_item_id", "title_seen", "unit_qty", "is_fresh")
diff = {}
for i in set(old) & set(new):
    for k in keys:
        if norm(old[i].get(k)) != norm(new[i].get(k)): diff.setdefault(k, []).append((i, old[i].get(k), new[i].get(k)))
    a = [{k: norm(o.get(k)) for k in ofk} for o in old[i]["offers"]]; b = [{k: norm(o.get(k)) for k in ofk} for o in new[i]["offers"]]
    if a != b: diff.setdefault("offers", []).append((i, a, b))
print("뷰에만:", len(set(old) - set(new)), list(set(old) - set(new))[:3], "/ 새 방식에만:", len(set(new) - set(old)), list(set(new) - set(old))[:3])
print("비교한 상품", len(set(old) & set(new)), "/ 다른 항목:", {k: len(v) for k, v in diff.items()} or "없음")
for k, v in diff.items(): print(k, json.dumps(v[:2], ensure_ascii=False)[:600])
