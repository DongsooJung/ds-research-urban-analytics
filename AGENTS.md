# AGENTS.md — ds-research-urban-analytics

이 저장소에서 작업하는 모든 AI 에이전트(Claude Code, Codex, Gemini CLI, Cursor, OpenCode 등)와 외부 위임(Manus)은 이 파일의 규칙을 따른다.
상위 공용 원칙(역할 분담·안전 규칙)은 공용 멀티 에이전트 규칙서(Orca + Manus v2)를 압축해 아래 "멀티 에이전트 작업 규칙"에 실었고, **저장소 고유 규칙이 우선한다.**

## 저장소 한 줄 요약
- 서울 실시간 도시데이터(혼잡도·생활인구·지하철·따릉이·주차장·교통통제) 수집 → 파싱 → 분석 → **GitHub Pages 대시보드** 파이프라인.
- Python 3.11+ · 패키지 `seoul_citydata` (`src/seoul_citydata/`, `pyproject.toml` 없음, CI는 `PYTHONPATH=src`) · 공개 저장소 · 기본 브랜치 `main`.
- **매시간 자동 갱신**: `.github/workflows/refresh.yml`(cron `17 * * * *`)이 `docs/`를 봇 커밋·push한다.

## 디렉터리 지도
| 경로 | 역할 | 수정 |
|---|---|---|
| `src/seoul_citydata/` | `api`, `parser`, `analysis`, `population`, `movement`, `subway`, `mobility`, `native_population`, `admin_names`, `areas`, `viz` | 허용 |
| `tests/` | pytest — `fixtures/sample_citydata.json` 기반 오프라인 테스트 | 허용 (동작 변경 시 필수) |
| `scripts/` | `build_docs.py`, `dashboard.py`, `snapshot.py`, `import_native_admin_names.py`, `import_native_population.py` | 허용 |
| `docs/data.json`, `docs/index.html` | **매시간 봇이 재생성하는 대시보드 산출물** | 직접 편집 금지 — `scripts/build_docs.py`로 재생성 |
| `docs/native-admin-names-*.csv|json`, `docs/native-population-*.csv|json` | `scripts/import_*.py`가 만든 보조 데이터 | 직접 편집 금지 |
| `docs/.nojekyll` | Pages 설정 | 수정 금지 |
| `README.md`, `CONTRIBUTING.md`, `CITATION.cff` | 문서·인용 | 허용 (동작 변경 시 함께 갱신) |
| `.github/workflows/` | CI·매시간 갱신 | **변경은 제안만** (사용자 승인) |
| `.env`, `data/*.csv|parquet`, `snapshot*.csv`, `*.dashboard.html`, `dashboard.html` | gitignored 수집 산출물·비밀값 | 커밋 금지 |

## 실행 · 검증 명령
```bash
pip install -r requirements.txt         # pandas, numpy, pytest (API 호출은 표준 라이브러리 urllib만 사용)
PYTHONPATH=src pytest tests/ -v         # CI와 동일
PYTHONPATH=src python scripts/snapshot.py --areas 강남역 여의도   # 키 미설정 시 sample 키로 동작
SEOUL_API_KEY=... SEOUL_SUBWAY_API_KEY=... python scripts/build_docs.py --min-areas 40 \
    --generated-at "$(date -u '+%Y-%m-%d %H:%M UTC')"   # 실데이터 대시보드 빌드
```
- CI(`.github/workflows/ci.yml`): Python 3.11·3.12 매트릭스에서 `pip install -r requirements.txt` → `pytest tests/ -v` (`PYTHONPATH: src`). **린트·커버리지 게이트는 없다**(ruff 설정 없음 — 필요하면 별도 제안).
- `refresh.yml`: 매시간 17분에 `build_docs.py`로 대시보드를 갱신하고 `docs/`를 봇 커밋·push. **자동 갱신과 같은 파일(`docs/`)을 건드리지 않는다.** 필요하면 스크립트를 고쳐 봇이 재생성하게 한다.
- 테스트는 네트워크 없이 통과해야 한다(`tests/fixtures/sample_citydata.json`, 인라인 픽스처).

## 코드 규칙
- Python ≥ 3.11. 새 코드는 타입 힌트와 `from __future__ import annotations` 관행을 따른다.
- 의존성: `requirements.txt`는 pandas·numpy·pytest만. **새 외부 의존성 추가 금지** — HTTP는 표준 라이브러리(urllib)만 쓴다. 시각화는 선택 사항(주석 처리된 matplotlib/plotly).
- `src/seoul_citydata`는 `sys.path.insert` 없이도 import돼야 한다. 스크립트는 `scripts/`에서 `src`를 경로에 넣는 기존 패턴을 따른다.
- 공개 함수 시그니처·CLI 옵션 변경은 제안 후 사용자 확인. 기존 `snapshot.py`·`dashboard.py` 동작을 깨지 않는다.

## 데이터 · 시크릿
- 환경변수: `SEOUL_API_KEY`(서울 열린데이터광장 citydata·bikeList·GetParkingInfo·생활인구), `SEOUL_SUBWAY_API_KEY`(지하철 실시간 도착). 미설정 시 코드가 `"sample"` 키로 떨어진다 — **이 상태의 결과를 실데이터로 쓰지 않는다.** `build_docs.py`는 키가 없으면 오류로 멈춘다.
- 자동 갱신은 GitHub Actions Secret을 쓴다. 키를 코드·로그·`docs/data.json`·보고에 남기지 않는다. 존재 여부는 `[ -n "$VAR" ]`로만 확인.
- 수집 산출물(`snapshot*.csv`, `data/*.csv`)은 gitignored다. 대시보드에 넣지 않은 임시 수집 파일을 커밋하지 않는다.

## 데이터 해석 규율 (README의 공개 한계 — 지우지 말 것)
- 행정동 단위 서울 생활인구(`SPOP_LOCAL_RESD_DONG`)는 **2026-07-31 이후 생산 종료**됐다. 화면은 과거 기준일 자료를 보존하며 이후 수집 시각은 재조회 시각이다. 9·10월 생활인구로 갱신된 것처럼 해석·문구 변경하지 않는다.
- 대도시권 생활인구(`se250mSpopOrgnCt`)는 최신 일별 ZIP을 기준일당 한 번 집계하고 **3명 이하 비식별 값은 합계에서 제외**한다. 서울 전체 지하철 운행 상태로 해석하지 않으며 API `recptnDt`를 표시한다.
- 지하철은 8개 표본역(강남·잠실·홍대입구·서울·고속터미널·여의도·건대입구·명동)만 수집한다.
- 표·본문 수치가 어긋나면 고치지 말고 "표 N vs 본문 M"으로 보고한다. 출처가 확인되지 않은 수치·문헌은 지어내지 않는다. 화면 시각은 `generated_at`(UTC)과 함께 제시한다.

## Git · PR
- 기본 브랜치 `main`. 브랜치 이름은 `docs/…`, `feat/…`, `fix/…` 형식. 커밋은 Conventional Commits(`feat:`, `fix:`, `docs:`, `chore:`, 자동 갱신은 `chore: 대시보드 자동 갱신 <UTC ISO>`).
- 봇이 매시간 `main`에 push하므로 작업 시작 전 `git pull`로 최신화하고, `docs/` 자동 갱신 커밋을 되돌리거나 force push하지 않는다.
- **사용자 승인 없이 `git push`, PR 생성·머지, Actions 스케줄 변경, 배포 금지.**
- PR 본문에는 변경 요약 / 검증(명령과 결과, 미실행은 "미실행") / 남은 리스크를 적는다.

## 멀티 에이전트 작업 규칙 (Orca)
| 에이전트 (Orca ID) | 이 저장소에서 맡기는 일 |
|---|---|
| Claude Code (`claude`) — 조정자 | 작업 분해, 최종 리뷰, 머지 판단, 커밋·PR 준비(사용자 승인 후) |
| Codex (`codex`) — 분석 워커 | 수집·파싱·분석 구현, 테스트, 디버깅, 리팩터링 |
| Gemini CLI (`gemini`) — 문서 워커 | README·문서 정합성 대조, 긴 문서 요약·교정 |
| Grok·Cursor·OpenCode | 트렌드 검토(Grok), 빠른 패치(Cursor/OpenCode). 민감 계정·결제·외부 발신 금지 |
| Manus (MCP `manus`, `target=sandbox`) | 외부 자료·동향 조사만. 저장소 내 검색·수정·라이브 API 호출에는 쓰지 않는다(크레딧 보호) |

- 동시 작업 시 워커마다 **별도 `git worktree`**를 쓰고, 같은 파일을 두 워커가 동시에 고치지 않는다. 봇이 커밋하는 `docs/`·`data/`와 겹치지 않게 한다.
- 위임 양식: `[목표]` / `[범위]` / `[금지]` / `[검증]` / `[종료 조건]`. 보고 양식: `결론` / `수정 파일` / `실행한 검증: 명령 → 결과` / `남은 리스크·확인 필요`.
- 권한 프롬프트·결제·본인인증을 에이전트가 대신 승인하지 않는다. `MANUS.md`·`AGENTS.md`는 위임 시 첨부될 수 있으므로 비밀값을 적지 않는다.

## 참고 문서
- `README.md` — 데이터 소스, API 한계, 대시보드 구성
- `CONTRIBUTING.md` — 기여 절차
- `SECURITY.md` — 취약점 신고 절차(공개 이슈 금지)
