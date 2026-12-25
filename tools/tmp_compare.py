"""임시: 알리 상품을 뽑아 새 fetch_cards 결과와 DB 뷰(상품 하나씩 조회)를 비교 (확인 뒤 지움)."""
import json, os, random, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "build")
import build_site as bs
base, key = os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]
t = time.time(); new = {c["id"]: c for c in bs.fetch_cards(base, key)}
print(f"새 방식: {len(new)}개, {time.time() - t:.1f}초")
ids = random.Random(7).sample([i for i in new if i.startswith("ali-")], 120)
def one(i):
    for _ in range(4):
        try:
            r = bs.http_json(f"{base}/rest/v1/product_cards?select=*&id=eq.{i}", bs._api_headers(key)); return i, (r[0] if r else None)
        except Exception as e: time.sleep(2); err = str(e)
    return i, err
t = time.time()
with ThreadPoolExecutor(3) as ex: old = dict(ex.map(one, ids))
print(f"뷰 하나씩: {sum(isinstance(v, dict) for v in old.values())}/{len(ids)}개 응답, {time.time() - t:.1f}초")
norm = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else ({k: norm(x) for k, x in v.items()} if isinstance(v, dict) else [norm(x) for x in v] if isinstance(v, list) else v)
keys = ("title", "category", "image_url", "note", "current_best", "last_checked", "days_observed", "observed_since", "window_min", "window_avg", "window_max", "spark")
ofk = ("mall", "base_price", "aff_url", "is_affiliate", "in_stock", "checked_at", "vendor_item_id", "title_seen", "unit_qty", "is_fresh")
diff, n = {}, 0
for i, o in old.items():
    if not isinstance(o, dict): continue
    n += 1
    for k in keys:
        if norm(o.get(k)) != norm(new[i].get(k)): diff.setdefault(k, []).append((i, o.get(k), new[i].get(k)))
    a = [{k: norm(x.get(k)) for k in ofk} for x in o["offers"]]; b = [{k: norm(x.get(k)) for k in ofk} for x in new[i]["offers"]]
    if a != b: diff.setdefault("offers", []).append((i, a, b))
print("비교한 알리 상품", n, "/ 다른 항목:", {k: len(v) for k, v in diff.items()} or "없음")
for k, v in diff.items(): print(k, json.dumps(v[:2], ensure_ascii=False)[:600])
