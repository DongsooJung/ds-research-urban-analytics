# Seoul Real-time City Data Analytics · 서울 실시간 도시데이터 분석

> 서울 핫스팟·전역 생활인구·지하철·따릉이·시영주차장·교통통제 정보를 시민 행동 중심으로 보여주는 데이터 파이프라인

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![Data](https://img.shields.io/badge/data-Seoul%20Open%20Data-1E88E5?style=flat-square)](https://data.seoul.go.kr)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

## 개요 · Overview

서울시는 관광특구·발달상권·인구밀집지역·공원·고궁문화유산 등 **121개 주요 장소**의
실시간 도시데이터(인구 혼잡도, 12단계 인구 예보, 날씨·대기질, 도로 소통, 상권 결제)를
공개 API로 제공한다. 본 저장소는 이 데이터를 수집→평탄화→분석하는 재현 가능한
파이프라인을 제공한다.

Seoul provides real-time city data (crowd congestion, 12-step population forecast,
weather/air quality, road traffic, commercial activity) for 120 hotspots via an open API.
This repo collects, flattens, and analyzes it.

## 주요 기능 · Features

- **수집** (`api.py`): 지역별 `citydata` API 병렬 호출, 오류 지역 자동 스킵
- **파싱** (`parser.py`): 중첩 JSON → 분석용 평탄 레코드/DataFrame
  (혼잡도·인구·성별·연령·거주비율·날씨·PM10/PM2.5·도로속도·상권)
- **분석** (`analysis.py`): 혼잡 순위, 카테고리 요약, 인구통계 프로파일,
  성비, **혼잡–날씨/대기질 상관**, 스냅샷 요약통계
- **12단계 인구 예보** 파싱 (`parse_forecast`)
- **서울 전역 생활인구** (`population.py`): 최근 제공일의 행정동별 시간대·성별·연령별
  생활인구와 공식 행정동 코드 매핑을 수집·집계
- **외부 유입 생활인구** (`movement.py`): 대도시권 생활인구 최신 일별 원본을 하루 한 번
  처리해 08시·18시 서울 외 거주 생활인구의 출발 지역과 체류 행정동을 비교
- **지하철 실시간 도착** (`subway.py`): 8개 주요역의 노선·방향·행선·도착 메시지·수신시각 수집
- **시민 이동정보** (`mobility.py`): 서울 전역 따릉이 대여 가능 수, 실시간 연계 시영주차장
  여유면·요금, 주요 핫스팟 사고·통제 정보를 수집·중복 제거

## 데이터 소스 · Data Source

서울 열린데이터광장 「서울시 실시간 도시데이터」

```
http://openapi.seoul.go.kr:8088/{KEY}/json/citydata/1/5/{지역명}
```

서울 열린데이터광장 「서울시 지하철 실시간 도착정보」 (`realtimeStationArrival`)

```
http://swopenAPI.seoul.go.kr/api/subway/{KEY}/json/realtimeStationArrival/0/6/{역명}
```

지하철은 강남·잠실·홍대입구·서울·고속터미널·여의도·건대입구·명동 8개 표본역을 수집한다.

서울 열린데이터광장 「행정동 단위 서울 생활인구(내국인)」 (`SPOP_LOCAL_RESD_DONG`)

```
http://openapi.seoul.go.kr:8088/{KEY}/json/SPOP_LOCAL_RESD_DONG/1/1000/{기준일}/{시간대}
```

이 행정동 단위 내국인 생활인구는 서울시의 250m 격자 단위 전환에 따라 **2026년 7월 31일 이후 생산이 종료**됐다.
화면은 과거 기준일의 자료를 보존하며, 이후 수집 시각은 기존 자료의 재조회 시각이다.
9·10월 생활인구로 갱신된 것으로 해석하지 않는다. 새 격자 자료로 전환하려면 인구의 정의·외국인 포함 범위·비식별 기준·행정동 집계 호환성을 먼저 대조해야 한다.
공식 종료 안내: <https://data.seoul.go.kr/dataList/OA-14991/A/1/datasetView.do>

서울 열린데이터광장 「서울시 대도시권 생활인구(행정동별)」 (`se250mSpopOrgnCt`)

```
https://data.seoul.go.kr/dataList/OA-22850/A/1/datasetView.do
```

대도시권 자료는 최신 일별 ZIP을 기준일당 한 번 집계하며, 3명 이하 비식별 값은 합계에서 제외된다.
전체 서울 지하철 운행 상태로 해석하지 않으며, API의 `recptnDt`를 화면에 표시한다.

서울 열린데이터광장 「서울시 공공자전거 따릉이 실시간 대여정보」 (`bikeList`)

```
http://openapi.seoul.go.kr:8088/{KEY}/json/bikeList/1/1000/
```

서울 열린데이터광장 「서울시 시영주차장 실시간 주차대수 정보」 (`GetParkingInfo`)

```
http://openapi.seoul.go.kr:8088/{KEY}/json/GetParkingInfo/1/1000/
```

따릉이는 1회 최대 1,000건씩 페이징해 서울 전역 대여소를 수집한다. 주차 정보는
실시간 연계 상태인 시영주차장만 집계하며, 주차장 여건에 따라 실제 정보와 5분 이상 차이가 날 수 있다.
사고·통제는 `citydata.ACDNT_CNTRL_STTS`를 45개 대표 핫스팟에서 수집해 중복 제거한다.

### API 키 설정

```bash
# data.seoul.go.kr 에서 발급받은 인증키를 환경변수로 설정
export SEOUL_API_KEY="발급받은_인증키"      # Windows(PowerShell): $env:SEOUL_API_KEY="..."
export SEOUL_SUBWAY_API_KEY="발급받은_지하철_인증키"
```

- 키 **미설정 시** `sample` 키로 동작 → 지역과 무관하게 **동일한 고정 샘플**을 반환한다
  (구조 확인·파이프라인 점검용). 지역별 실데이터는 개인 키가 필요하다.

### 운영 대시보드 자동 갱신

`.github/workflows/refresh.yml`이 매시간 45개 대표 지역을 새로
수집해 `docs/data.json`과 `docs/index.html`을 갱신한다. 대시보드는 5분마다 최신 배포본을
자동 확인한다. API 키는 브라우저나 HTML에 넣지 않고 GitHub Actions 시크릿
`SEOUL_API_KEY`·`SEOUL_SUBWAY_API_KEY`로만 관리한다.

도시 수집 성공 지역이 40개 미만, 지하철 성공역이 6개 미만, 따릉이 대여소가 500개 미만,
시영주차장이 20곳 미만이거나 키가 없으면 작업은 실패하고 기존의 마지막 정상 대시보드를 보존한다.
단, 막차 종료~첫차 전 심야 시간대(`01:00~05:00 KST`)에 지하철 성공역이 6개 미만이면
워크플로를 실패시키지 않고 경고(`::warning::`)만 남긴 뒤 직전 대시보드의 지하철 정보를 유지하고
나머지 영역을 갱신한다(직전 지하철 정보가 없으면 일부 수집역으로 집계하고, 그것도 없으면 지하철 영역을 숨긴다).

1. 저장소 `Settings → Secrets and variables → Actions`에 `SEOUL_API_KEY`·`SEOUL_SUBWAY_API_KEY` 등록
2. `Actions → 서울 실시간 도시데이터 대시보드 갱신 → Run workflow`로 수동 실행

## 빠른 시작 · Quick Start

```bash
pip install -r requirements.txt

# 전체 지역 스냅샷 → CSV + 요약 출력
python scripts/snapshot.py

# 관광특구만
python scripts/snapshot.py --category 관광특구 --out tour.csv

# 특정 지역 (공백은 밑줄로)
python scripts/snapshot.py --areas 강남역 여의도 홍대_관광특구
```

### 라이브러리로 사용

```python
from seoul_citydata import fetch_many, to_dataframe, congestion_ranking, weather_congestion_corr
from seoul_citydata.areas import ALL_AREAS

raw = fetch_many(ALL_AREAS)              # SEOUL_API_KEY 사용
df = to_dataframe(raw)
print(congestion_ranking(df, top=10))    # 가장 붐비는 10곳
print(weather_congestion_corr(df))       # 혼잡 vs 날씨/대기질 상관
```

### 시각화 · Dashboard

`viz.py`가 스냅샷 DataFrame → 자기완결형 HTML 대시보드(혼잡 순위·연령분포·혼잡-환경 상관,
지하철 전광판, 따릉이·주차장·사고통제, Chart.js)를 생성한다.

```bash
# 라이브 수집 → 대시보드
python scripts/dashboard.py --out dashboard.html

# 저장된 스냅샷 CSV로부터
python scripts/dashboard.py --csv snapshot.csv --out dashboard.html

# 키 없이 차트 미리보기 (합성 데모 데이터)
python scripts/dashboard.py --demo --out demo.html
```

```python
from seoul_citydata.viz import generate_dashboard
generate_dashboard(df, "dashboard.html")
```

## 프로젝트 구조 · Structure

```
ds-research-urban-analytics/
├── src/seoul_citydata/
│   ├── api.py          # API 클라이언트 (병렬 수집)
│   ├── parser.py       # 중첩 JSON → 평탄 레코드/DataFrame
│   ├── analysis.py     # 순위·요약·상관·프로파일
│   ├── subway.py       # 주요역 지하철 실시간 도착정보
│   ├── mobility.py     # 따릉이·주차장·사고통제 수집 및 시민용 집계
│   ├── population.py   # 서울 전역 행정동 생활인구 수집·집계
│   ├── movement.py     # 수도권·전국 외부 유입 생활인구 집계
│   ├── viz.py          # 스냅샷 → HTML 대시보드 생성
│   └── areas.py        # 120개 지역 큐레이션 목록 + 혼잡도 상수
├── scripts/
│   ├── snapshot.py     # 스냅샷 수집 CLI (CSV)
│   ├── build_docs.py   # 도시+지하철 API 운영 대시보드 빌드
│   └── dashboard.py    # HTML 대시보드 생성 CLI
├── tests/              # fixture 기반 단위 테스트 (네트워크 불필요)
│   ├── fixtures/sample_citydata.json
│   ├── test_seoul_citydata.py
│   ├── test_subway.py
│   ├── test_mobility.py
│   ├── test_population.py
│   ├── test_movement.py
│   └── test_viz.py
├── requirements.txt
└── README.md
```

## 분석 지표 · Metrics

| 범주 | 지표 |
|---|---|
| 인구·혼잡 | 혼잡도(여유·보통·약간붐빔·붐빔), 인구 min/max, 12단계 예보 |
| 인구통계 | 성비, 연령대(0~70+) 분포, 거주/비거주 비율 |
| 전역 생활인구 | 행정동·자치구별 생활인구, 성비, 연령 구성, 기준일·시간 |
| 외부 유입 | 08시·18시 서울 외 거주 생활인구, 거주지·체류 행정동·자치구 |
| 날씨·대기질 | 기온·습도·강수, PM10·PM2.5, 통합대기지수, 자외선 |
| 교통 | 도로 소통(원활·서행·정체), 평균 속도 |
| 상권 | 상권 혼잡, 결제 건수 |
| 지하철 | 표본역·노선·방향·행선·도착 메시지·API 수신시각 |
| 따릉이 | 전역 대여 가능 수, 빈/부족 대여소, 대여 가능 상위 대여소 |
| 주차 | 실시간 연계 주차장 여유면, 기본요금, 갱신시각, 자치구별 집계 |
| 생활안전 | 대표 핫스팟 사고·공사·집회 통제, 영향 지역, 종료 예정시각 |

## 테스트 · Tests

```bash
pytest -q            # fixture 기반, 네트워크 불필요
```

## 라이선스 · License

MIT License

## 저자 · Author

**정동수 (Dongsoo Jung)** — 서울대학교 박사과정 · 공간계량 & 도시분석

---

*Last automated check: 2026-10-11 16:49 KST*


## 새 내국인 생활인구 10월 별도 스냅샷

`OA-23016`은 250m 격자를 서울시가 행정동별로 집계한 내국인 자료다. 공식 2026-10 ZIP(35,923,265바이트·일별 CSV 31개)의 31일·744개 일시·317,688행을 검사하고 마지막 10월31일23시의 427개 코드를 별도 공개한다. 시점 합계이며 월 누적/월평균이 아니다. 기존 7월 자료와 연결하거나 증감률을 만들지 않는다.

원본은 파일마다 구분자가 다르다. 2026-10 ZIP은 27개 파일이 세미콜론(`;`) 행, 10·11·13·14일 4개 파일이 쉼표(`,`) 행이며 코드 필드의 뒤 공백도 파일마다 다르다. importer는 헤더를 쉼표/세미콜론 양쪽으로 확인하고, 파일의 첫 데이터 행에서 32열 폭과 해당 일자가 함께 성립하는 구분자를 골라 파일별로 파싱한다. 구분자를 알 수 없으면 행 폭 오류로 중단하고 기존 공표본을 덮어쓰지 않는다.

기존 424개 명칭표는 사용하지 않는다. 별도 공식 전국 행정동 ZIP의 2026년 10월 코드표는 10월 원본 427개 코드와 집합이 정확히 일치한다. 이 코드표의 참고 동명을 원문 코드 옆에 표시하되 관측일의 명칭·경계 확인이나 구 7월 자료와의 연결 가능성을 주장하지 않는다. 코드표가 없거나 집합·기준월이 다르면 원문 코드만 표시한다. 선택 시점의 성·연령 비식별 9개(*)를 보존하며 성비·연령 비율은 계산하지 않는다. 기본 `data.json`의 도시·지하철·이동·7월 기록과 기준/수집/생성 시각은 변경하지 않는다.

재현: 공식 ZIP 다운로드 후 `python scripts/import_native_population.py <250_LOCAL_RESD_ADMDONG_202610.zip> --month 202610 --collected-at <실제수집UTC> --listed-file-modified-on 2026-11-05`. CP949·쉼표 헤더/파일별 구분자(세미콜론·쉼표), 32열, 날짜/시각/코드 유일성, 월 전체 커버리지, 유한/음수/비식별 값과 비식별 없는 행의 성·연령 합계를 검증한다. 실패하면 기존 출력은 유지한다. 새 월 반영은 해당 원본 검증 후 JSON/CSV와 화면의 명시 월·파일명을 함께 갱신한다. 자동 실시간 수집과 분리된 고정 공표본이다. 2026-09 스냅샷 파일은 이력으로 남기고 화면은 2026-10을 가리킨다.

원출처: https://data.seoul.go.kr/dataList/OA-23016/A/1/datasetView.do (서울특별시, 공공누리1유형).


코드표 재현: 서울시 생활인구 안내의 전국 행정동 코드정보 ZIP(POST infId=DOWNLOAD, infSeq=4, seq=18)을 실제 수집한 뒤 `python scripts/import_native_admin_names.py <ZIP> --month 202610 --snapshot docs/native-population-202610.json --collected-at <실제코드표수집UTC>`. 전국 행 중 서울 427행을 UTF-8 BOM CSV에서 읽고 월·8자리 코드·중복·명칭·코드 집합 완전 일치를 검증한다. 이름은 별도 `native-admin-names-202610.json/.csv`로만 기록하며 인구 원본·비식별·수집/생성일은 변경하지 않는다. 공개 셸 템플릿에도 동일 표시를 반영해 정기 생성 후 유지한다.
