# PRICE VERIFY 공개 사이트

GitHub Pages로 제공되는 정적 페이지만 있습니다. 비밀키는 없습니다(웹에 넣은 Supabase 키는 읽기 전용 공개 키).
원본은 비공개 저장소 `price-verify`의 `web/index.html` — 화면을 바꿀 땐 그쪽을 고친 뒤 이 저장소의 `index.html`로 복사합니다.

- 사이트: https://jslee1986.github.io/price-verify-site/
- 알리 앱 등록용 콜백: https://jslee1986.github.io/price-verify-site/ali/callback/

## 자동 빌드 (build/)
- `build/build_site.py` 가 하루 4번(.github/workflows/build.yml) Supabase 공개 키로 가격 기록을 읽어
  상품별 페이지(`p/`), 카테고리 페이지(`c/`), `sitemap.xml`, `robots.txt`, 대문용 `data/cards.json`을 만들어 배포합니다.
- 쿠팡 베스트 목록에서 빠진 상품도 60일 동안은 페이지를 유지합니다(`data/archive.json`).
- 도메인을 연결하면 저장소 Settings → Secrets and variables → Actions → Variables 에 `SITE_URL` 만 새 주소로 바꾸면 됩니다.
- 이 방식은 Settings → Pages → Source 가 **GitHub Actions** 여야 배포됩니다.
