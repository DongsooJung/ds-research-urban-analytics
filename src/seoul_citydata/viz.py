"""
서울 실시간 도시데이터 시각화

스냅샷 DataFrame → 자기완결형 HTML 대시보드 생성.
혼잡 순위·카테고리 요약·연령 분포·날씨/대기질·혼잡-환경 상관을 한 페이지에.

Chart.js(CDN)를 사용하며, 데이터는 placeholder 치환 방식으로 주입한다
(f-string 중괄호 escape 문제 회피).
"""
from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

import numpy as np
import pandas as pd

from .analysis import (
    congestion_ranking, category_summary, demographic_profile,
    weather_congestion_corr, summary_stats,
)

AGE_LABELS = ["0대", "10대", "20대", "30대", "40대", "50대", "60대", "70+"]


def _population_insights(df: pd.DataFrame) -> dict[str, Any]:
    """주요 장소의 거주비율과 가장 가까운 인구 예보를 대시보드용으로 집계."""
    records = df.to_dict("records")
    weighted_resident = 0.0
    weighted_non_resident = 0.0
    weight_total = 0.0
    forecasts: list[dict[str, Any]] = []
    for row in records:
        raw_population = row.get("ppltn_mid")
        population = (
            float(raw_population)
            if raw_population is not None and pd.notna(raw_population)
            else 0.0
        )
        resident = row.get("resident_rate")
        non_resident = row.get("non_resident_rate")
        if (
            population
            and resident is not None
            and non_resident is not None
            and pd.notna(resident)
            and pd.notna(non_resident)
        ):
            weighted_resident += float(resident) * population
            weighted_non_resident += float(non_resident) * population
            weight_total += population

        area_forecasts = row.get("forecast")
        if not isinstance(area_forecasts, list) or not area_forecasts:
            continue
        nearest = area_forecasts[0]
        predicted_min = nearest.get("fcst_ppltn_min")
        predicted_max = nearest.get("fcst_ppltn_max")
        if (
            predicted_min is None
            or predicted_max is None
            or pd.isna(predicted_min)
            or pd.isna(predicted_max)
        ):
            continue
        predicted = (float(predicted_min) + float(predicted_max)) / 2
        delta_rate = ((predicted - population) / population * 100) if population else None
        forecasts.append(
            {
                "area": row.get("area"),
                "current_population": round(population),
                "forecast_time": nearest.get("fcst_time"),
                "forecast_population": round(predicted),
                "delta_rate": round(delta_rate, 1) if delta_rate is not None else None,
                "congest_level": nearest.get("fcst_congest_level"),
            }
        )

    forecasts.sort(key=lambda item: item["current_population"], reverse=True)
    return {
        "resident_rate": round(weighted_resident / weight_total, 1)
        if weight_total
        else None,
        "non_resident_rate": round(weighted_non_resident / weight_total, 1)
        if weight_total
        else None,
        "forecasts": forecasts[:10],
    }


def build_dashboard_data(
    df: pd.DataFrame,
    source_mode: str = "unknown",
) -> dict[str, Any]:
    """DataFrame → 대시보드용 JSON 직렬화 가능 dict."""
    stats = summary_stats(df)

    data_updated_at = None
    if "ppltn_time" in df.columns:
        timestamps = pd.to_datetime(df["ppltn_time"], errors="coerce")
        if timestamps.notna().any():
            data_updated_at = timestamps.max().strftime("%Y-%m-%d %H:%M")

    ranking = congestion_ranking(df, top=15)
    rank_data = [
        {"area": r["area"], "ppltn": r.get("ppltn_mid"),
         "level": r.get("congest_level"), "score": r.get("congest_score")}
        for _, r in ranking.iterrows()
    ]

    # 전체 지역 compact 목록 — 상위 15곳 밖(예: 김포공항)도 화면에서 조회하도록 저장
    all_ranked = congestion_ranking(df)
    area_data = [
        {"area": r["area"], "category": r.get("category"),
         "ppltn": None if pd.isna(r.get("ppltn_mid")) else r.get("ppltn_mid"),
         "level": r.get("congest_level"), "score": r.get("congest_score")}
        for _, r in all_ranked.iterrows()
    ]

    try:
        cat = category_summary(df).reset_index()
        cat_data = [
            {"category": r["category"], "ppltn": r.get("ppltn_mid"),
             "congest": r.get("congest_score"), "count": int(r.get("area_count", 0))}
            for _, r in cat.iterrows()
        ]
    except Exception:
        cat_data = []

    prof = demographic_profile(df)
    age_data = [float(prof.get(f"rate_{d}", 0.0)) for d in (0, 10, 20, 30, 40, 50, 60, 70)]

    corr = weather_congestion_corr(df)
    corr_data = [
        {"metric": k, "corr": (None if pd.isna(v) else float(v))}
        for k, v in corr.items()
    ]

    snapshot_time = ""
    if "ppltn_time" in df.columns and df["ppltn_time"].notna().any():
        snapshot_time = str(df["ppltn_time"].dropna().iloc[0])

    return {
        "meta": {
            "source_mode": source_mode,
            "generated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="minutes"),
            "data_updated_at": data_updated_at,
        },
        "stats": stats,
        "ranking": rank_data,
        "areas": area_data,
        "categories": cat_data,
        "age": age_data,
        "age_labels": AGE_LABELS,
        "corr": corr_data,
        "population_insights": _population_insights(df),
        "snapshot_time": snapshot_time,
    }


def write_pages_dashboard(
    df: pd.DataFrame,
    docs_dir: str = "docs",
    generated_at: str = "",
    subway_data: dict[str, Any] | None = None,
    mobility_data: dict[str, Any] | None = None,
    population_data: dict[str, Any] | None = None,
    movement_data: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """GitHub Pages용 셸+데이터 분리 배포 파일 생성.

    data.json(집계 데이터) + index.html(셸)을 docs_dir에 쓴다.
    셸은 로드 시 data.json을 fetch해 렌더하며, 새로고침 버튼으로 재요청한다.

    Returns:
        (index_path, data_path)
    """
    import os

    os.makedirs(docs_dir, exist_ok=True)
    data = build_dashboard_data(df, source_mode="api")
    if generated_at:
        data["generated_at"] = generated_at
    if subway_data is not None:
        data["subway"] = subway_data
    if mobility_data is not None:
        data["mobility"] = mobility_data
    if population_data is not None:
        data["population"] = population_data
    if movement_data is not None:
        data["movement"] = movement_data

    data_path = os.path.join(docs_dir, "data.json")
    with open(data_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)

    index_path = os.path.join(docs_dir, "index.html")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(_SHELL_TEMPLATE)

    return index_path, data_path


def generate_dashboard(
    df: pd.DataFrame,
    out_path: str = "dashboard.html",
    title: str = "서울 실시간 도시데이터",
    source_mode: str = "unknown",
) -> str:
    """스냅샷 DataFrame → HTML 대시보드 파일 생성. 경로 반환."""
    data = build_dashboard_data(df, source_mode=source_mode)
    # HTML script 태그 종료 문자열이 데이터에 있어도 안전하게 임베드한다.
    serialized = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    html = (
        _TEMPLATE
        .replace("__TITLE__", title)
        .replace("__DATA__", serialized)
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


_TEMPLATE = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<meta name="description" content="서울 실시간 도시데이터 스냅샷 대시보드 — 혼잡·인구·날씨·상관 분석">
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
  *{margin:0;padding:0;box-sizing:border-box}
  body{font-family:'Malgun Gothic','Apple SD Gothic Neo','Segoe UI',sans-serif;
    background:#0a0e27;color:#e0e6f0;padding:24px;line-height:1.5}
  h1{font-size:24px;color:#8ab4f8;margin-bottom:4px}
  .status-row{display:flex;align-items:center;gap:9px;flex-wrap:wrap;margin:8px 0 20px}
  .sub{color:#8892b0;font-size:13px}
  .status{display:inline-flex;align-items:center;gap:6px;border:1px solid #2a3354;
    border-radius:999px;padding:4px 9px;font-size:12px;color:#c7d2e5;background:#151933}
  .status::before{content:'';width:7px;height:7px;border-radius:50%;background:#4ecca3;
    box-shadow:0 0 10px rgba(78,204,163,.75)}
  .status.stale::before{background:#f2b84b;box-shadow:0 0 10px rgba(242,184,75,.7)}
  .refresh{border:1px solid #2a3354;border-radius:8px;background:#151933;color:#8ab4f8;
    padding:5px 9px;cursor:pointer;font-size:12px}
  .refresh:hover{border-color:#4a6fdc}
  .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin-bottom:22px}
  .kpi{background:#151933;border:1px solid #2a3354;border-radius:12px;padding:18px}
  .kpi .label{font-size:12px;color:#8892b0;margin-bottom:6px}
  .kpi .value{font-size:26px;font-weight:700;color:#8ab4f8}
  .grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-bottom:18px}
  .panel{background:#151933;border:1px solid #2a3354;border-radius:12px;padding:20px}
  .panel h2{font-size:15px;color:#e0e6f0;margin-bottom:14px}
  .panel.full{grid-column:1/-1}
  .chart-box{position:relative;height:300px}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th{text-align:left;color:#8892b0;padding:8px;border-bottom:1px solid #2a3354}
  td{padding:8px;border-bottom:1px solid #1e2547}
  .corr-pos{color:#4ecca3}.corr-neg{color:#e94560}
  @media(max-width:768px){.grid{grid-template-columns:1fr}}
</style>
</head>
<body>
  <h1>🏙️ __TITLE__</h1>
  <div class="status-row">
    <span class="status" id="status">서울 API 자동 갱신</span>
    <span class="sub" id="sub"></span>
    <button class="refresh" id="refresh" type="button">최신 데이터 확인</button>
  </div>
  <div class="kpis" id="kpis"></div>
  <div class="grid">
    <div class="panel"><h2>📊 혼잡 순위 (인구 추정 중앙값)</h2><div class="chart-box"><canvas id="rankChart"></canvas></div></div>
    <div class="panel"><h2>🏷️ 카테고리별 평균 인구</h2><div class="chart-box"><canvas id="catChart"></canvas></div></div>
  </div>
  <div class="grid">
    <div class="panel"><h2>👥 연령대 분포 (인구 가중)</h2><div class="chart-box"><canvas id="ageChart"></canvas></div></div>
    <div class="panel"><h2>🔗 혼잡–환경 상관</h2><table id="corrTable"><thead><tr><th>지표</th><th>상관계수</th></tr></thead><tbody></tbody></table></div>
  </div>

<script>
const D = __DATA__;

// KPI
const s = D.stats;
const meta = D.meta || {};
const updatedAt = meta.data_updated_at || meta.generated_at || '확인 불가';
document.getElementById('sub').textContent =
  `데이터 기준 ${updatedAt} (KST) · ${s.n_areas}곳 · 총 인구(추정) ${Math.round(s.total_ppltn_min).toLocaleString()}~${Math.round(s.total_ppltn_max).toLocaleString()}명`;

const status = document.getElementById('status');
if (meta.data_updated_at) {
  const parsed = new Date(meta.data_updated_at.replace(' ', 'T') + ':00+09:00');
  const ageMinutes = (Date.now() - parsed.getTime()) / 60000;
  if (!Number.isFinite(ageMinutes) || ageMinutes > 130) {
    status.classList.add('stale');
    status.textContent = '갱신 지연 · 마지막 정상 데이터';
  }
}

function requestLatest() {
  const next = new URL(window.location.href);
  next.searchParams.set('refresh', Date.now().toString());
  window.location.replace(next.toString());
}
document.getElementById('refresh').addEventListener('click', requestLatest);
setInterval(requestLatest, 5 * 60 * 1000);
const kpis = [
  ['지역 수', s.n_areas],
  ['평균 혼잡점수', (s.mean_congest_score||0).toFixed(2)+' / 4'],
  ['붐빔 지역', s.n_crowded+'곳'],
  ['평균 PM10', s.mean_pm10==null?'—':s.mean_pm10.toFixed(0)],
];
document.getElementById('kpis').innerHTML = kpis.map(k=>
  `<div class="kpi"><div class="label">${k[0]}</div><div class="value">${k[1]}</div></div>`).join('');

const gridColor='#2a3354', tick='#8892b0';
const axis=(extra={})=>Object.assign({ticks:{color:tick},grid:{color:gridColor}},extra);

// 혼잡 순위 (수평 막대)
new Chart(document.getElementById('rankChart'),{
  type:'bar',
  data:{labels:D.ranking.map(r=>r.area),
    datasets:[{label:'인구(중앙값)',data:D.ranking.map(r=>r.ppltn),
      backgroundColor:'#4a6fdc',borderRadius:4}]},
  options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:axis(),y:{ticks:{color:tick,font:{size:10}},grid:{display:false}}}}
});

// 카테고리별 평균 인구
new Chart(document.getElementById('catChart'),{
  type:'bar',
  data:{labels:D.categories.map(c=>c.category),
    datasets:[{label:'평균 인구',data:D.categories.map(c=>c.ppltn),
      backgroundColor:'#8b5cf6',borderRadius:4}]},
  options:{responsive:true,maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:{ticks:{color:tick,font:{size:10}},grid:{display:false}},y:axis()}}
});

// 연령대 분포
new Chart(document.getElementById('ageChart'),{
  type:'bar',
  data:{labels:D.age_labels,
    datasets:[{label:'비율(%)',data:D.age,
      backgroundColor:'#4ecca3',borderRadius:4}]},
  options:{responsive:true,maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{x:{ticks:{color:tick},grid:{display:false}},y:axis()}}
});

// 상관 테이블
const NAMES={temp:'기온',humidity:'습도',pm10:'PM10',pm25:'PM2.5',uv_index:'자외선',road_spd:'도로속도'};
document.querySelector('#corrTable tbody').innerHTML = D.corr.map(c=>{
  const v=c.corr;
  const cls=v==null?'':(v>=0?'corr-pos':'corr-neg');
  const txt=v==null?'—':v.toFixed(3);
  return `<tr><td>${NAMES[c.metric]||c.metric}</td><td class="${cls}">${txt}</td></tr>`;
}).join('');
</script>
</body>
</html>"""


# GitHub Pages 셸 — data.json을 fetch해 렌더 + 수동 새로고침 버튼
_ADMIN_WORKFLOW_URL = (
    "https://github.com/DongsooJung/ds-research-urban-analytics/"
    "actions/workflows/refresh.yml"
)

_SHELL_TEMPLATE = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>서울 실시간 도시데이터 대시보드</title>
<meta name="description" content="서울 실시간 시민 대시보드 — 혼잡·생활인구·날씨·지하철·따릉이·주차장·교통통제 자동 갱신">
<meta property="og:title" content="서울 실시간 도시데이터 대시보드">
<meta property="og:description" content="서울시 혼잡·생활인구·날씨·지하철·따릉이·주차장·교통통제를 한눈에">
<meta property="og:type" content="website">
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
  *{margin:0;padding:0;box-sizing:border-box}
  body{font-family:'Malgun Gothic','Apple SD Gothic Neo','Segoe UI',sans-serif;
    background:#0a0e27;color:#e0e6f0;padding:24px;line-height:1.5}
  h1{font-size:24px;color:#8ab4f8;margin-bottom:4px}
  .bar{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:20px}
  .sub{color:#8892b0;font-size:13px}
  .status{display:inline-flex;align-items:center;gap:6px;margin-top:6px;border:1px solid #2a3354;
    border-radius:999px;padding:4px 9px;font-size:12px;color:#c7d2e5;background:#151933}
  .status::before{content:'';width:7px;height:7px;border-radius:50%;background:#4ecca3;
    box-shadow:0 0 10px rgba(78,204,163,.75)}
  .status.stale::before{background:#f2b84b;box-shadow:0 0 10px rgba(242,184,75,.7)}
  .btn{background:#1e2547;border:1px solid #2a3354;color:#b4c2f5;font-size:13px;font-family:inherit;
    padding:9px 14px;border-radius:8px;cursor:pointer;transition:.15s}
  .btn:hover{border-color:#8ab4f8;background:#243060}
  .btn:disabled{opacity:.6;cursor:default}
  .btn.ghost{background:transparent}
  .actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  a{color:#8ab4f8;text-decoration:none}
  .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin-bottom:22px}
  .kpi{background:#151933;border:1px solid #2a3354;border-radius:12px;padding:18px}
  .kpi .label{font-size:12px;color:#8892b0;margin-bottom:6px}
  .kpi .value{font-size:24px;font-weight:700;color:#8ab4f8}
  .section-head{display:flex;justify-content:space-between;align-items:end;gap:14px;flex-wrap:wrap;
    margin:34px 0 14px;padding-top:24px;border-top:1px solid #1e2547}
  .section-head h2{font-size:20px;color:#e0e6f0}
  .source{font-size:12px;color:#8892b0}
  .grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-bottom:18px}
  .panel{background:#151933;border:1px solid #2a3354;border-radius:12px;padding:20px}
  .panel h2{font-size:15px;color:#e0e6f0;margin-bottom:6px}
  .panel .cap{font-size:12px;color:#8892b0;margin-bottom:12px}
  .panel.full{grid-column:1/-1}
  .chart-box{position:relative;width:100%}
  .legend{display:flex;gap:12px;font-size:12px;color:#8892b0;flex-wrap:wrap;margin-bottom:10px}
  .legend span{display:inline-flex;align-items:center;gap:5px}
  .dot{width:10px;height:10px;border-radius:2px;display:inline-block}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th{text-align:left;color:#8892b0;padding:8px;border-bottom:1px solid #2a3354}
  td{padding:8px;border-bottom:1px solid #1e2547}
  .table-wrap{overflow-x:auto}
  .line-pill{display:inline-flex;align-items:center;white-space:nowrap;border-radius:999px;
    padding:3px 8px;color:#fff;font-size:11px;font-weight:700}
  .arrival.near td{background:rgba(78,204,163,.045)}
  .arrival-message{font-weight:650;color:#dce7f9;white-space:nowrap}
  .muted{color:#8892b0;font-size:12px}
  .positive{color:#4ecca3;font-weight:700}
  .warning{color:#f2b84b;font-weight:700}
  .danger{color:#ff7189;font-weight:700}
  .watch-list{display:flex;gap:7px;flex-wrap:wrap;margin-top:12px}
  .watch-item{display:inline-flex;gap:5px;align-items:center;border:1px solid #3a2f45;
    background:#21182b;border-radius:999px;padding:5px 9px;color:#e6b8c5;font-size:11px}
  .source-list{display:flex;gap:9px;flex-wrap:wrap;justify-content:flex-end}
  .footnote{font-size:11px;color:#8892b0;margin:-4px 0 20px}
  .incident-info{min-width:280px;white-space:normal}
  .corr-pos{color:#4ecca3}.corr-neg{color:#e94560}
  .chip{display:inline-flex;align-items:center;gap:6px;font-size:13px;padding:6px 12px;border-radius:8px}
  .freshness{display:inline-flex;align-items:center;border:1px solid #61522b;background:#28230f;
    color:#f2c96d;border-radius:999px;padding:3px 8px;font-size:11px;font-weight:700}
  .subsection-head{display:flex;justify-content:space-between;align-items:end;gap:12px;flex-wrap:wrap;
    margin:28px 0 14px;padding-top:20px;border-top:1px dashed #2a3354}
  .subsection-head h3{font-size:17px;color:#dce7f9}
  #err{color:#e94560;font-size:13px;margin:8px 0}
  @media(max-width:768px){.grid{grid-template-columns:1fr}}
</style>
</head>
<body>
  <div class="bar">
    <div>
      <h1>🏙️ 서울 실시간 도시데이터 대시보드</h1>
      <div class="sub" id="sub">불러오는 중…</div>
      <div class="status" id="status">서울 API 자동 갱신</div>
    </div>
    <div class="actions">
      <button class="btn" id="refresh" onclick="loadData(true)">🔄 새로고침</button>
      <a class="btn ghost" href="__ADMIN_URL__" target="_blank" rel="noopener" title="관리자: 서울 API에서 최신 데이터 재수집 (GitHub Actions 수동 실행)">⚙ 지금 수집</a>
    </div>
  </div>
  <div id="err"></div>

  <div class="kpis" id="kpis"></div>

  <section class="panel" id="nativePopulationRoot" aria-labelledby="nativePopulationTitle" style="margin-bottom:24px">
    <h2 id="nativePopulationTitle">새 250m 기반 내국인 생활인구 · 10월 별도 스냅샷</h2>
    <p class="cap">서울시의 새 행정동 집계 원본입니다. 기존 7월 자료와 정의·코드 체계의 연속성이 확인되지 않아 증감 비교나 연결 시계열을 만들지 않습니다.</p>
    <p class="cap" id="nativePopulationStatus">10월 공식 스냅샷을 읽는 중입니다.</p>
    <div class="kpis" id="nativePopulationKpis"></div>
    <p class="cap">아래는 시점별 추정 인구 상위 10개 코드입니다. 동명은 같은 달 공식 2026년 10월 코드표의 명칭이며 관측일의 명칭·경계 확정을 뜻하지 않습니다. 성·연령의 비식별 값(*)은 0으로 바꾸지 않으며 비율을 계산하지 않습니다.</p>
    <p class="cap" id="nativeNameStatus">참고 동명 코드표를 확인하는 중입니다.</p>
    <div class="table-wrap"><table aria-label="10월 새 생활인구 원문 코드별 시점 인구"><thead><tr><th>행정동 코드 · 10월 참고 동명</th><th>추정 인구(명)</th></tr></thead><tbody id="nativePopulationTable"></tbody></table></div>
    <p class="cap" style="margin-top:12px"><a class="source" href="native-population-202610.json" download>427개 코드·시각·검증 범위 JSON</a> · <a class="source" href="native-population-202610.csv" download>원값 CSV · 비식별(*) 보존</a> · <a class="source" href="https://data.seoul.go.kr/dataList/OA-23016/A/1/datasetView.do" target="_blank" rel="noopener">서울시 새 원출처 ↗</a></p>
    <p class="cap"><a class="source" id="nativeNamesJson" href="native-admin-names-202610.json" download>10월 코드표 참고 명칭·대조 범위 JSON</a> · <a class="source" id="nativeNamesCsv" href="native-admin-names-202610.csv" download>공식 10월 코드표의 서울 427행 CSV</a> · <a class="source" href="https://data.seoul.go.kr/dataVisual/seoul/seoulLivingPopulation.do" target="_blank" rel="noopener">서울시 코드정보 다운로드 안내 ↗</a></p>
  </section>

  <section id="populationRoot" hidden>
    <div class="section-head">
      <div>
        <h2>👥 서울 전역 생활인구</h2>
        <div class="sub" id="populationSub"></div>
      </div>
      <div class="source-list">
        <span class="freshness">행정동 자료 생산 종료 · 2026-07-31</span>
        <span id="populationSource"></span>
      </div>
    </div>
    <div class="kpis" id="populationKpis"></div>
    <div class="grid">
      <div class="panel">
        <h2>생활인구가 많은 행정동</h2>
        <div class="cap">최근 제공일의 선택 시간대 기준 · 내국인 추정 생활인구</div>
        <div class="table-wrap">
          <table><thead><tr><th>행정동</th><th>자치구</th><th>생활인구</th><th>서울 비중</th></tr></thead>
            <tbody id="populationDongBoard"></tbody></table>
        </div>
      </div>
      <div class="panel">
        <h2>자치구별 생활인구</h2>
        <div class="cap">행정동 생활인구를 자치구 단위로 합산한 상위 10곳</div>
        <div class="chart-box" style="height:350px"><canvas id="populationDistrictChart" role="img" aria-label="자치구별 생활인구 상위 10곳"></canvas></div>
      </div>
    </div>
    <div class="grid">
      <div class="panel">
        <h2>서울 전역 연령 구성</h2>
        <div class="cap">최근 제공일 선택 시간대의 연령대별 생활인구 비율</div>
        <div class="chart-box" style="height:280px"><canvas id="populationAgeChart" role="img" aria-label="서울 전역 생활인구 연령 구성"></canvas></div>
      </div>
      <div class="panel">
        <h2>주요 장소 다음 인구 예보</h2>
        <div class="cap">실시간 도시데이터의 가장 가까운 예보 시점과 현재 대비 증감</div>
        <div class="table-wrap">
          <table><thead><tr><th>장소</th><th>예보시각</th><th>예상인구</th><th>증감</th><th>혼잡</th></tr></thead>
            <tbody id="populationForecastBoard"></tbody></table>
        </div>
      </div>
    </div>
    <div id="movementRoot" hidden>
      <div class="subsection-head">
        <div>
          <h3>서울 밖에서 유입된 생활인구</h3>
          <div class="sub" id="movementSub"></div>
        </div>
        <span id="movementSource"></span>
      </div>
      <div class="kpis" id="movementKpis"></div>
      <div class="grid">
        <div class="panel">
          <h2>08시 외부 거주지 상위</h2>
          <div class="cap">서울에서 생활 중인 인구의 추정 거주지 기준</div>
          <div class="table-wrap">
            <table><thead><tr><th>거주 지역</th><th>생활인구</th></tr></thead>
              <tbody id="movementOriginBoard"></tbody></table>
          </div>
        </div>
        <div class="panel">
          <h2>08시 유입 집중 행정동</h2>
          <div class="cap">서울 외 거주 생활인구가 많이 체류한 행정동</div>
          <div class="table-wrap">
            <table><thead><tr><th>행정동</th><th>자치구</th><th>외부 생활인구</th></tr></thead>
              <tbody id="movementDestinationBoard"></tbody></table>
          </div>
        </div>
      </div>
      <div class="panel" style="margin-bottom:18px">
        <h2>자치구별 오전·저녁 외부 생활인구</h2>
        <div class="cap">08시와 18시를 비교해 출퇴근 시간대의 체류 분포를 확인합니다.</div>
        <div class="chart-box" style="height:360px"><canvas id="movementDistrictChart" role="img" aria-label="자치구별 오전 8시와 오후 6시 외부 거주 생활인구 비교"></canvas></div>
      </div>
      <div class="footnote" id="movementNote"></div>
    </div>
    <div class="footnote" id="populationNote"></div>
  </section>

  <section id="mobilityRoot" hidden>
    <div class="section-head">
      <div>
        <h2>🚲 시민 이동·생활정보</h2>
        <div class="sub" id="mobilitySub"></div>
      </div>
      <div class="source-list" id="mobilitySources"></div>
    </div>
    <div class="kpis" id="mobilityKpis"></div>
    <div class="grid">
      <div class="panel">
        <h2>따릉이 바로 빌리기</h2>
        <div class="cap">서울 전역에서 대여 가능 자전거가 많은 대여소</div>
        <div class="table-wrap">
          <table><thead><tr><th>대여소</th><th>대여 가능</th><th>거치율</th></tr></thead>
            <tbody id="bikeBoard"></tbody></table>
        </div>
        <div class="watch-list" id="bikeWarnings"></div>
      </div>
      <div class="panel">
        <h2>시영주차장 여유 공간</h2>
        <div class="cap">실시간 연계 주차장 중 현재 여유면이 많은 곳</div>
        <div class="table-wrap">
          <table><thead><tr><th>주차장</th><th>여유</th><th>기본요금</th><th>갱신</th></tr></thead>
            <tbody id="parkingBoard"></tbody></table>
        </div>
      </div>
    </div>
    <div class="panel" style="margin-bottom:18px">
      <h2>도로 사고·통제</h2>
      <div class="cap">수집 중인 주요 핫스팟 주변의 현재 사고·공사·집회 통제</div>
      <div class="table-wrap">
        <table><thead><tr><th>유형</th><th>내용</th><th>영향 지역</th><th>종료 예정</th></tr></thead>
          <tbody id="incidentBoard"></tbody></table>
      </div>
    </div>
    <div class="footnote" id="mobilityNote"></div>
  </section>

  <section id="subwayRoot" hidden>
    <div class="section-head">
      <div>
        <h2>🚇 주요역 실시간 도착정보</h2>
        <div class="sub" id="subwaySub"></div>
      </div>
      <div class="source" id="subwaySource"></div>
    </div>
    <div class="kpis" id="subwayKpis"></div>
    <div class="grid">
      <div class="panel">
        <h2>노선별 도착예보 열차</h2>
        <div class="cap">8개 표본역 API 응답에 포함된 고유 열차 수</div>
        <div class="chart-box" id="subwayChartBox"><canvas id="subwayChart" role="img" aria-label="노선별 실시간 도착예보 열차 수"></canvas></div>
      </div>
      <div class="panel">
        <h2>수집 범위·해석 안내</h2>
        <div class="cap">전체 서울 지하철이 아닌 주요 환승·상권·관광역 표본입니다.</div>
        <div id="subwayCoverage" class="muted"></div>
      </div>
    </div>
    <div class="panel" style="margin-bottom:18px">
      <h2>실시간 도착 전광판</h2>
      <div class="cap">API 도착 메시지·수신시각 기준 · 역당 최대 2건</div>
      <div class="table-wrap">
        <table><thead><tr><th>역</th><th>노선</th><th>방향·행선</th><th>도착 상태</th><th>수신</th></tr></thead>
          <tbody id="subwayBoard"></tbody></table>
      </div>
    </div>
  </section>

  <div class="grid">
    <div class="panel full">
      <h2>혼잡 순위</h2>
      <div class="cap">막대 = 인구 추정 중앙값(명) · 색 = 혼잡 등급</div>
      <div class="legend" id="legend"></div>
      <div class="chart-box" id="rankBox"><canvas id="rankChart" role="img" aria-label="지역별 인구 가로 막대, 색은 혼잡 등급"></canvas></div>
    </div>
  </div>
  <div class="grid">
    <div class="panel full" id="hubRoot">
      <h2>✈️ 김포공항·교통거점 혼잡도</h2>
      <div class="cap">김포공항 국내선 혼잡도를 찾는 분을 위한 서울시 실시간 도시데이터 '김포공항' 권역(공항 일대 추정 유동인구) 기준입니다. 국내선 출국장 보안검색 대기시간(한국공항공사)과는 다른 지표이며, 추정 인구는 중앙값(명)입니다. 상위 15곳 밖에 있어도 여기에 표시합니다.</div>
      <div class="table-wrap"><table>
        <thead><tr><th>지역</th><th>혼잡도</th><th>추정 인구(명)</th><th>갱신 시각</th></tr></thead>
        <tbody id="hubBoard"></tbody></table></div>
    </div>
  </div>
  <div class="grid">
    <div class="panel"><h2>연령대 분포</h2><div class="cap">인구 가중 평균(%)</div>
      <div class="chart-box" style="height:260px"><canvas id="ageChart" role="img" aria-label="연령대별 유동인구 비율"></canvas></div></div>
    <div class="panel"><h2>혼잡–환경 상관</h2><div class="cap">혼잡 점수와 환경 지표의 상관계수</div>
      <div id="corr" style="display:flex;flex-wrap:wrap;gap:10px"></div></div>
  </div>

<script>
const LVL={"여유":"#0ca30c","보통":"#fab219","약간 붐빔":"#ec835a","붐빔":"#d03b3b"};
const fmt=n=>Math.round(n).toLocaleString();
const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const shortTime=value=>value?value.split(' ').pop():'—';
let charts={};

function loadData(manual){
  const btn=document.getElementById('refresh');
  if(manual){btn.disabled=true;btn.textContent='불러오는 중…';}
  fetch('./data.json?t='+Date.now(),{cache:'no-store'})
    .then(r=>{if(!r.ok)throw new Error('data.json '+r.status);return r.json();})
    .then(D=>{render(D);document.getElementById('err').textContent='';})
    .catch(e=>{document.getElementById('err').textContent='데이터 로드 실패: '+e.message;})
    .finally(()=>{if(manual){btn.disabled=false;btn.textContent='🔄 새로고침';}});
}

function render(D){
  const now=new Date().toLocaleString('ko-KR',{hour12:false});
  const snap=D.snapshot_time||'';
  const gen=D.generated_at?(' · 생성 '+D.generated_at):'';
  document.getElementById('sub').textContent=
    `데이터 기준 ${snap}${gen} · 지역 ${D.stats.n_areas}곳 · 마지막 확인 ${now}`;
  const status=document.getElementById('status');
  const stamp=(D.meta&&D.meta.data_updated_at)||snap;
  const parsed=stamp?new Date(stamp.replace(' ','T')+':00+09:00'):null;
  const ageMinutes=parsed?(Date.now()-parsed.getTime())/60000:Infinity;
  status.classList.toggle('stale',!Number.isFinite(ageMinutes)||ageMinutes>130);
  status.textContent=status.classList.contains('stale')
    ? '갱신 지연 · 마지막 정상 데이터'
    : '서울 API 자동 갱신';

  const s=D.stats;
  const kpis=[['지역 수',s.n_areas],
    ['총 인구(추정)',fmt(s.total_ppltn_min)+'~'+fmt(s.total_ppltn_max)],
    ['평균 혼잡점수',(s.mean_congest_score||0).toFixed(2)+' / 4'],
    ['평균 기온',s.mean_temp==null?'—':s.mean_temp.toFixed(1)+'°C']];
  document.getElementById('kpis').innerHTML=kpis.map(k=>
    `<div class="kpi"><div class="label">${k[0]}</div><div class="value">${k[1]}</div></div>`).join('');

  document.getElementById('legend').innerHTML=Object.entries(LVL).map(([k,v])=>
    `<span><span class="dot" style="background:${v}"></span>${k}</span>`).join('');

  const R=D.ranking;
  document.getElementById('rankBox').style.height=(R.length*34+60)+'px';
  Object.values(charts).forEach(c=>c&&c.destroy());
  charts.rank=new Chart(document.getElementById('rankChart'),{
    type:'bar',
    data:{labels:R.map(d=>d.area),datasets:[{data:R.map(d=>d.ppltn),
      backgroundColor:R.map(d=>LVL[d.level]||'#888'),borderRadius:4,barThickness:20}]},
    options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,
      plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>fmt(c.raw)+'명 · '+R[c.dataIndex].level}}},
      scales:{x:{ticks:{color:'#8892b0',callback:v=>fmt(v)},grid:{color:'#1e2547'}},
        y:{ticks:{color:'#b4c2f5',font:{size:11}},grid:{display:false}}}}
  });

  const hubRows=(D.areas||[]).filter(x=>x.category==='교통거점').sort((a,b)=>
    (b.area==='김포공항')-(a.area==='김포공항')||(b.ppltn||0)-(a.ppltn||0));
  const hubStamp=(D.meta&&D.meta.data_updated_at)||snap||'—';
  document.getElementById('hubBoard').innerHTML=hubRows.length
    ? hubRows.map(x=>`<tr><td><b>${x.area==='김포공항'?'✈️ ':''}${esc(x.area)}</b></td>`+
        `<td><span class="dot" style="background:${LVL[x.level]||'#888'}"></span> ${esc(x.level||'—')}</td>`+
        `<td>${x.ppltn==null?'—':fmt(x.ppltn)}</td><td>${esc(hubStamp)}</td></tr>`).join('')
    : '<tr><td colspan="4" class="muted">교통거점 데이터는 다음 자동 갱신부터 표시됩니다.</td></tr>';

  charts.age=new Chart(document.getElementById('ageChart'),{
    type:'bar',
    data:{labels:D.age_labels,datasets:[{data:D.age,backgroundColor:'#4a6fdc',borderRadius:4}]},
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>c.raw.toFixed(1)+'%'}}},
      scales:{x:{ticks:{color:'#8892b0'},grid:{display:false}},
        y:{ticks:{color:'#8892b0',callback:v=>v+'%'},grid:{color:'#1e2547'}}}}
  });

  const NAMES={temp:'기온',humidity:'습도',pm10:'PM10',pm25:'PM2.5',uv_index:'자외선',road_spd:'도로속도'};
  document.getElementById('corr').innerHTML=D.corr.map(c=>{
    if(c.corr==null)return '';
    const pos=c.corr>=0,bg=pos?'#12294a':'#3a1520',fg=pos?'#8ab4f8':'#e98aa0';
    return `<span class="chip" style="background:${bg};color:${fg}">${NAMES[c.metric]||c.metric} <b>${pos?'+':''}${c.corr.toFixed(2)}</b></span>`;
  }).join('');

  renderPopulation(D.population,D.population_insights,D.movement);
  renderMobility(D.mobility);
  renderSubway(D.subway);
}

function loadNativeSnapshot(){
  fetch('./native-population-202610.json',{cache:'no-cache'})
    .then(r=>{if(!r.ok)throw new Error('snapshot unavailable');return r.json();})
    .then(async N=>{
      if(N.month!=='202610'||!Array.isArray(N.rows)||N.rows.length!==N.dong_count||!Number.isFinite(Number(N.total_population_exact)))throw new Error('snapshot schema');
      const date=N.reference_date.slice(0,4)+'-'+N.reference_date.slice(4,6)+'-'+N.reference_date.slice(6,8);
      document.getElementById('nativePopulationStatus').textContent=`자료 기준 ${date} ${N.reference_hour}시(KST) · 월 누적·평균이 아닌 한 시점 합계 · 원파일 수집 ${N.collected_at} · 스냅샷 생성 ${N.snapshot_built_at}`;
      const kpis=[['시점 추정 합계',Number(N.total_population_exact).toLocaleString('ko-KR',{maximumFractionDigits:2})+'명'],['원문 행정동 코드',N.dong_count+'개'],['선택 시점 비식별 성·연령 값',N.validation.selected_masked_cells+'개 · 비율 미계산']];
      document.getElementById('nativePopulationKpis').innerHTML=kpis.map(x=>`<div class="kpi"><div class="label">${esc(x[0])}</div><div class="value">${esc(x[1])}</div></div>`).join('');
      let names=new Map();
      try{
        const r=await fetch('./native-admin-names-202610.json',{cache:'no-cache'});
        if(!r.ok)throw new Error('name reference unavailable');
        const M=await r.json(),codes=new Set(N.rows.map(x=>x['행정동코드']));
        if(M.reference_month!=='2026-10'||M.for_snapshot?.month!==N.month||M.for_snapshot?.date!==N.reference_date||M.for_snapshot?.hour!==N.reference_hour||M.names_effective_at_observation!=='not_verified'||!Array.isArray(M.rows)||M.rows.length!==codes.size||M.code_count!==codes.size)throw new Error('name reference scope');
        for(const x of M.rows){if(!codes.has(x.ADMI_CD)||names.has(x.ADMI_CD)||!x.SGG_NM||!x.ADMI_NM||x.BASE_YM!=='202610')throw new Error('name reference codes');names.set(x.ADMI_CD,x);}
        document.getElementById('nativeNameStatus').textContent=`참고 동명: 공식 ${M.reference_month} 코드표 · ${names.size}/${codes.size}개 코드 일치 · 코드표 수집 ${M.collected_at} · 10월 명칭·경계 및 구 7월과의 연속성은 미확인`;
      }catch{
        names=new Map();
        document.getElementById('nativeNameStatus').textContent='10월 참고 동명 코드표를 확인하지 못해 원문 코드만 표시합니다. 인구 수치는 10월 원본 그대로입니다.';
      }
      document.getElementById('nativePopulationTable').innerHTML=N.rows.slice().sort((a,b)=>Number(b['생활인구합계'])-Number(a['생활인구합계'])||a['행정동코드'].localeCompare(b['행정동코드'])).slice(0,10).map(x=>`<tr><td>${esc(x['행정동코드'])}${names.has(x['행정동코드'])?'<br><span class="cap">'+esc(names.get(x['행정동코드']).SGG_NM+' '+names.get(x['행정동코드']).ADMI_NM)+'</span>':''}</td><td>${esc(Number(x['생활인구합계']).toLocaleString('ko-KR',{maximumFractionDigits:2}))}</td></tr>`).join('');
    }).catch(()=>{document.getElementById('nativePopulationStatus').textContent='10월 별도 스냅샷을 불러오지 못했습니다. 기존 7월 자료를 새 원본 대신 표시하지 않습니다.';});
}

function renderPopulation(P,insights,movement){
  const root=document.getElementById('populationRoot');
  if(!P||!Array.isArray(P.top_dongs)){root.hidden=true;return;}
  root.hidden=false;
  const src=P.source||{},I=insights||{};
  const date=P.reference_date&&P.reference_date.length===8
    ? `${P.reference_date.slice(0,4)}-${P.reference_date.slice(4,6)}-${P.reference_date.slice(6,8)}`
    : (P.reference_date||'—');
  document.getElementById('populationSub').textContent=
    `기준 ${date} ${P.reference_hour||'—'}시 · ${P.dong_count}개 행정동 · 수집 ${P.collected_at||'—'}`;
  document.getElementById('populationSource').innerHTML=src.url
    ? `<a class="source" href="${esc(src.url)}" target="_blank" rel="noopener">${esc(src.dataset)} ↗</a>`
    : '';

  const populationKpis=[
    ['서울 생활인구',fmt(P.total_population)+'명'],
    ['행정동 범위',fmt(P.dong_count)+'곳'],
    ['남성·여성 비율',`${P.male_rate??'—'}% · ${P.female_rate??'—'}%`],
    ['주요 장소 비거주자',I.non_resident_rate==null?'—':I.non_resident_rate.toFixed(1)+'%']
  ];
  document.getElementById('populationKpis').innerHTML=populationKpis.map(k=>
    `<div class="kpi"><div class="label">${k[0]}</div><div class="value">${k[1]}</div></div>`).join('');

  document.getElementById('populationDongBoard').innerHTML=P.top_dongs.map(row=>
    `<tr><td><b>${esc(row.dong)}</b></td><td>${esc(row.district)}</td>`+
    `<td class="positive">${fmt(row.population)}명</td><td>${Number(row.share).toFixed(2)}%</td></tr>`
  ).join('');

  const districts=(P.by_district||[]).slice(0,10);
  charts.populationDistrict=new Chart(document.getElementById('populationDistrictChart'),{
    type:'bar',data:{labels:districts.map(x=>x.district),datasets:[{
      data:districts.map(x=>x.population),backgroundColor:'#4e8fd8',borderRadius:4,barThickness:20}]},
    options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,
      plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>fmt(c.raw)+'명'}}},
      scales:{x:{ticks:{color:'#8892b0',callback:v=>fmt(v)},grid:{color:'#1e2547'}},
        y:{ticks:{color:'#b4c2f5'},grid:{display:false}}}}
  });

  charts.populationAge=new Chart(document.getElementById('populationAgeChart'),{
    type:'bar',data:{labels:P.age_labels||[],datasets:[{
      data:P.age_rates||[],backgroundColor:['#5f8fe8','#4ecca3','#f2b84b','#c989e8'],borderRadius:5}]},
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>Number(c.raw).toFixed(1)+'%'}}},
      scales:{x:{ticks:{color:'#b4c2f5'},grid:{display:false}},
        y:{beginAtZero:true,ticks:{color:'#8892b0',callback:v=>v+'%'},grid:{color:'#1e2547'}}}}
  });

  const forecasts=I.forecasts||[];
  document.getElementById('populationForecastBoard').innerHTML=forecasts.length
    ? forecasts.map(row=>{
        const delta=row.delta_rate;
        const cls=delta==null?'muted':delta>0?'warning':delta<0?'positive':'muted';
        const deltaText=delta==null?'—':`${delta>0?'+':''}${Number(delta).toFixed(1)}%`;
        return `<tr><td><b>${esc(row.area)}</b></td><td class="muted">${esc(shortTime(row.forecast_time))}</td>`+
          `<td>${fmt(row.forecast_population)}명</td><td class="${cls}">${deltaText}</td>`+
          `<td>${esc(row.congest_level||'—')}</td></tr>`;
      }).join('')
    : '<tr><td colspan="5" class="muted">현재 제공된 인구 예보가 없습니다.</td></tr>';
  document.getElementById('populationNote').textContent=
    `${src.freshness_note||''} 주요 장소 거주자 ${I.resident_rate??'—'}% · 비거주자 ${I.non_resident_rate??'—'}%는 실시간 도시데이터의 인구 가중 평균입니다.`;
  renderMovement(movement);
}

function renderMovement(M){
  const root=document.getElementById('movementRoot');
  const morning=M&&M.periods&&M.periods['08'];
  const evening=M&&M.periods&&M.periods['18'];
  if(!morning||!evening){root.hidden=true;return;}
  root.hidden=false;
  const src=M.source||{};
  const date=M.reference_date&&M.reference_date.length===8
    ? `${M.reference_date.slice(0,4)}-${M.reference_date.slice(4,6)}-${M.reference_date.slice(6,8)}`
    : (M.reference_date||'—');
  document.getElementById('movementSub').textContent=
    `기준 ${date} · 오전 08시와 저녁 18시 비교`;
  document.getElementById('movementSource').innerHTML=src.url
    ? `<a class="source" href="${esc(src.url)}" target="_blank" rel="noopener">${esc(src.dataset)} ↗</a>`
    : '';
  const movementKpis=[
    ['08시 외부 거주 생활인구',fmt(morning.external_population)+'명'],
    ['08시 외부 거주 비율',Number(morning.external_rate).toFixed(1)+'%'],
    ['18시 외부 거주 생활인구',fmt(evening.external_population)+'명'],
    ['18시 외부 거주 비율',Number(evening.external_rate).toFixed(1)+'%']
  ];
  document.getElementById('movementKpis').innerHTML=movementKpis.map(k=>
    `<div class="kpi"><div class="label">${k[0]}</div><div class="value">${k[1]}</div></div>`).join('');

  document.getElementById('movementOriginBoard').innerHTML=(morning.top_origins||[]).map(row=>
    `<tr><td><b>${esc(row.origin)}</b></td><td class="positive">${fmt(row.population)}명</td></tr>`
  ).join('');
  document.getElementById('movementDestinationBoard').innerHTML=(morning.top_destinations||[]).map(row=>
    `<tr><td><b>${esc(row.dong)}</b></td><td>${esc(row.district)}</td>`+
    `<td class="positive">${fmt(row.population)}명</td></tr>`
  ).join('');

  const morningMap=Object.fromEntries((morning.by_destination_district||[]).map(x=>[x.district,x.population]));
  const eveningMap=Object.fromEntries((evening.by_destination_district||[]).map(x=>[x.district,x.population]));
  const districts=[...new Set([...Object.keys(morningMap),...Object.keys(eveningMap)])]
    .sort((a,b)=>(morningMap[b]||0)+(eveningMap[b]||0)-(morningMap[a]||0)-(eveningMap[a]||0))
    .slice(0,12);
  charts.movementDistrict=new Chart(document.getElementById('movementDistrictChart'),{
    type:'bar',
    data:{labels:districts,datasets:[
      {label:'08시',data:districts.map(x=>morningMap[x]||0),backgroundColor:'#4ecca3',borderRadius:3},
      {label:'18시',data:districts.map(x=>eveningMap[x]||0),backgroundColor:'#8a6fe8',borderRadius:3}
    ]},
    options:{responsive:true,maintainAspectRatio:false,
      plugins:{legend:{labels:{color:'#b4c2f5'}},tooltip:{callbacks:{label:c=>c.dataset.label+' '+fmt(c.raw)+'명'}}},
      scales:{x:{ticks:{color:'#b4c2f5'},grid:{display:false}},
        y:{ticks:{color:'#8892b0',callback:v=>fmt(v)},grid:{color:'#1e2547'}}}}
  });
  document.getElementById('movementNote').textContent=
    `${src.freshness_note||''} 기준일 원본 생성일 ${M.generated_on||'—'}.`;
}

function renderMobility(M){
  const root=document.getElementById('mobilityRoot');
  if(!M||!M.bike||!M.parking){root.hidden=true;return;}
  root.hidden=false;
  const B=M.bike,P=M.parking,I=M.incidents||{},sources=M.sources||{};
  document.getElementById('mobilitySub').textContent=
    `수집 ${M.collected_at||'—'} · 주차 정보 ${P.updated_at||'—'}`;
  document.getElementById('mobilitySources').innerHTML=['bike','parking','incidents']
    .map(key=>sources[key]&&sources[key].url
      ? `<a class="source" href="${esc(sources[key].url)}" target="_blank" rel="noopener">${esc(sources[key].dataset)} ↗</a>`
      : '').join('');

  const mobilityKpis=[
    ['대여 가능 따릉이',fmt(B.available_bikes)+'대'],
    ['빈 따릉이 대여소',fmt(B.empty_station_count)+'곳'],
    ['시영주차장 여유면',fmt(P.available_spaces)+'면'],
    ['사고·통제',fmt(I.incident_count||0)+'건']
  ];
  document.getElementById('mobilityKpis').innerHTML=mobilityKpis.map(k=>
    `<div class="kpi"><div class="label">${k[0]}</div><div class="value">${k[1]}</div></div>`).join('');

  document.getElementById('bikeBoard').innerHTML=(B.top_available||[]).map(row=>{
    const mapUrl=row.latitude!=null&&row.longitude!=null
      ? `https://map.kakao.com/link/map/${encodeURIComponent(row.name)},${row.latitude},${row.longitude}`
      : '';
    const name=mapUrl
      ? `<a href="${esc(mapUrl)}" target="_blank" rel="noopener">${esc(row.name)} ↗</a>`
      : esc(row.name);
    return `<tr><td>${name}</td><td class="positive">${fmt(row.bikes)}대</td>`+
      `<td>${row.ratio==null?'—':esc(row.ratio)+'%'}</td></tr>`;
  }).join('');
  const lows=B.low_availability||[];
  document.getElementById('bikeWarnings').innerHTML=lows.length
    ? `<span class="muted">대여 주의</span>`+lows.map(row=>
        `<span class="watch-item">${esc(row.name)} · ${fmt(row.bikes)}대</span>`).join('')
    : '<span class="muted">대여 가능 2대 이하 대여소가 없습니다.</span>';

  document.getElementById('parkingBoard').innerHTML=(P.top_available||[]).map(row=>
    `<tr><td><b>${esc(row.name)}</b><div class="muted">${esc(row.address)}</div></td>`+
      `<td class="${row.available>0?'positive':'danger'}">${fmt(row.available)}면`+
        `<div class="muted">총 ${fmt(row.capacity)}면</div></td>`+
      `<td>${esc(row.fee)}</td><td class="muted">${esc(shortTime(row.updated_at))}</td></tr>`
  ).join('');

  const incidents=I.items||[];
  document.getElementById('incidentBoard').innerHTML=incidents.length
    ? incidents.map(row=>
        `<tr><td><b class="warning">${esc(row.type)}</b><div class="muted">${esc(row.detail)}</div></td>`+
        `<td class="incident-info">${esc(row.info)}</td>`+
        `<td>${esc((row.areas||[]).join(' · '))}</td>`+
        `<td class="muted">${esc(row.expected_clear_at||'확인 필요')}</td></tr>`).join('')
    : '<tr><td colspan="4" class="muted">현재 수집 범위에서 확인된 사고·통제가 없습니다.</td></tr>';

  const parkingNote=sources.parking&&sources.parking.freshness_note
    ? sources.parking.freshness_note : '';
  document.getElementById('mobilityNote').textContent=
    `${parkingNote} 따릉이는 API 수집시각 기준이며, 사고·통제는 ${sources.incidents?.coverage||'주요 핫스팟'} 범위입니다.`;
}

function renderSubway(S){
  const root=document.getElementById('subwayRoot');
  if(!S||!Array.isArray(S.board)){root.hidden=true;return;}
  root.hidden=false;
  document.getElementById('subwaySub').textContent=
    `API 수신 ${S.updated_at||'—'} · ${S.station_count}/${S.requested_station_count}개 역 수집`;
  const src=S.source||{};
  document.getElementById('subwaySource').innerHTML=src.url
    ? `<a href="${esc(src.url)}" target="_blank" rel="noopener">${esc(src.portal)} · ${esc(src.dataset)} ↗</a>`
    : '';
  const subwayKpis=[
    ['표본역',S.station_count+'곳'],
    ['포착 노선',S.line_count+'개'],
    ['도착 예보',S.arrival_count+'건'],
    ['진입·도착 임박',S.near_count+'건']
  ];
  document.getElementById('subwayKpis').innerHTML=subwayKpis.map(k=>
    `<div class="kpi"><div class="label">${k[0]}</div><div class="value">${k[1]}</div></div>`).join('');

  const L=S.lines||[];
  document.getElementById('subwayChartBox').style.height=Math.max(230,L.length*34+55)+'px';
  charts.subway=new Chart(document.getElementById('subwayChart'),{
    type:'bar',data:{labels:L.map(x=>x.line),datasets:[{data:L.map(x=>x.train_count),
      backgroundColor:L.map(x=>x.color),borderRadius:4,barThickness:19}]},
    options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,
      plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>c.raw+'개 열차'}}},
      scales:{x:{beginAtZero:true,ticks:{color:'#8892b0',precision:0},grid:{color:'#1e2547'}},
        y:{ticks:{color:'#b4c2f5'},grid:{display:false}}}}
  });

  document.getElementById('subwayCoverage').innerHTML=
    `<p><b style="color:#dce7f9">${esc(src.coverage||'')}</b></p>`+
    `<p style="margin-top:8px">수집역: ${S.stations.map(esc).join(' · ')}</p>`+
    `<p style="margin-top:8px">도착정보는 원천 수집·가공 시차가 있을 수 있어 <code>recptnDt</code> 수신시각을 함께 표시합니다.</p>`;

  document.getElementById('subwayBoard').innerHTML=S.board.map(row=>
    `<tr class="arrival ${row.near?'near':''}">`+
      `<td><b>${esc(row.station)}</b></td>`+
      `<td><span class="line-pill" style="background:${esc(row.color)}">${esc(row.line)}</span></td>`+
      `<td>${esc(row.direction)}<div class="muted">${esc(row.destination)}</div></td>`+
      `<td class="arrival-message">${esc(row.message)}${row.train_type&&row.train_type!=='일반'?` <span class="muted">${esc(row.train_type)}</span>`:''}</td>`+
      `<td class="muted">${esc(shortTime(row.received_at))}</td></tr>`
  ).join('');
}

loadData(false);
loadNativeSnapshot();
setInterval(()=>loadData(false),5*60*1000);
</script>
</body>
</html>""".replace("__ADMIN_URL__", _ADMIN_WORKFLOW_URL)
