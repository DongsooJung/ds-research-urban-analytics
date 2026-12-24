"""seoul_citydata.viz 단위 테스트 — HTML 대시보드 생성."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from seoul_citydata.viz import build_dashboard_data, generate_dashboard


@pytest.fixture
def df():
    rows = [
        dict(area="A", category="관광특구", congest_level="붐빔", congest_score=4,
             ppltn_min=90000, ppltn_max=100000, ppltn_mid=95000, male_rate=55, female_rate=45,
             temp=30, humidity=60, pm10=80, pm25=50, uv_index=5, road_spd=10,
             rate_0=1, rate_10=5, rate_20=30, rate_30=25, rate_40=20, rate_50=12, rate_60=5, rate_70=2),
        dict(area="B", category="공원", congest_level="여유", congest_score=1,
             ppltn_min=10000, ppltn_max=12000, ppltn_mid=11000, male_rate=48, female_rate=52,
             temp=22, humidity=70, pm10=20, pm25=10, uv_index=2, road_spd=40,
             rate_0=2, rate_10=8, rate_20=18, rate_30=22, rate_40=22, rate_50=16, rate_60=8, rate_70=4),
        dict(area="C", category="공원", congest_level="여유", congest_score=1,
             ppltn_min=8000, ppltn_max=9000, ppltn_mid=8500, male_rate=47, female_rate=53,
             temp=21, humidity=72, pm10=15, pm25=8, uv_index=1, road_spd=45,
             rate_0=3, rate_10=10, rate_20=16, rate_30=20, rate_40=22, rate_50=17, rate_60=8, rate_70=4),
    ]
    return pd.DataFrame(rows)


class TestBuildData:
    def test_keys(self, df):
        d = build_dashboard_data(df)
        assert set(d.keys()) >= {"meta", "stats", "ranking", "categories", "age", "age_labels", "corr"}

    def test_live_metadata(self, df):
        df["ppltn_time"] = ["2026-07-19 10:00", "2026-07-19 10:05", None]
        d = build_dashboard_data(df, source_mode="api")
        assert d["meta"]["source_mode"] == "api"
        assert d["meta"]["data_updated_at"] == "2026-07-19 10:05"
        assert "+09:00" in d["meta"]["generated_at"]

    def test_ranking_sorted(self, df):
        d = build_dashboard_data(df)
        ppltns = [r["ppltn"] for r in d["ranking"]]
        assert ppltns == sorted(ppltns, reverse=True)

    def test_areas_include_all(self, df):
        d = build_dashboard_data(df)
        assert {a["area"] for a in d["areas"]} == set(df["area"])
        assert d["areas"][0]["category"] == "관광특구"

    def test_age_length(self, df):
        d = build_dashboard_data(df)
        assert len(d["age"]) == 8
        assert len(d["age_labels"]) == 8

    def test_json_serializable(self, df):
        d = build_dashboard_data(df)
        # NaN → None 처리로 JSON 직렬화 가능해야 함
        s = json.dumps(d, ensure_ascii=False)
        assert "NaN" not in s

    def test_population_insights(self, df):
        df["resident_rate"] = [30, 40, 50]
        df["non_resident_rate"] = [70, 60, 50]
        df["forecast"] = [
            [{"fcst_time": "2026-07-26 10:00", "fcst_ppltn_min": 100000,
              "fcst_ppltn_max": 110000, "fcst_congest_level": "붐빔"}],
            [], [],
        ]
        insights = build_dashboard_data(df)["population_insights"]
        assert insights["non_resident_rate"] > insights["resident_rate"]
        assert insights["forecasts"][0]["area"] == "A"
        assert insights["forecasts"][0]["delta_rate"] > 0


class TestGenerate:
    def test_creates_html(self, df, tmp_path):
        out = tmp_path / "dash.html"
        generate_dashboard(df, str(out))
        assert out.exists()
        html = out.read_text(encoding="utf-8")
        assert "<!DOCTYPE html>" in html
        assert "Chart" in html
        assert "5 * 60 * 1000" in html
        assert "최신 데이터 확인" in html
        assert "__DATA__" not in html  # placeholder 치환됨
        assert "__TITLE__" not in html

    def test_embeds_data(self, df, tmp_path):
        out = tmp_path / "dash.html"
        generate_dashboard(df, str(out), title="테스트 대시보드")
        html = out.read_text(encoding="utf-8")
        assert "테스트 대시보드" in html
        assert "const D =" in html


class TestPagesDashboard:
    def test_writes_shell_and_data(self, df, tmp_path):
        from seoul_citydata.viz import write_pages_dashboard
        idx, data = write_pages_dashboard(df, str(tmp_path), generated_at="X")
        assert Path(idx).exists() and Path(data).exists()

    def test_shell_fetches_json(self, df, tmp_path):
        from seoul_citydata.viz import write_pages_dashboard
        idx, _ = write_pages_dashboard(df, str(tmp_path))
        html = Path(idx).read_text(encoding="utf-8")
        # 셸은 데이터를 인라인이 아니라 fetch로 로드
        assert "data.json" in html
        assert "loadData" in html
        assert "setInterval(()=>loadData(false),5*60*1000)" in html
        assert "갱신 지연 · 마지막 정상 데이터" in html
        assert "주요역 실시간 도착정보" in html
        assert "subwayBoard" in html
        assert "시민 이동·생활정보" in html
        assert "bikeBoard" in html
        assert "parkingBoard" in html
        assert "incidentBoard" in html
        assert "서울 전역 생활인구" in html
        assert "populationDongBoard" in html
        assert "populationForecastBoard" in html
        assert "서울 밖에서 유입된 생활인구" in html
        assert "movementOriginBoard" in html
        assert "movementDestinationBoard" in html
        assert "김포공항·교통거점 혼잡도" in html
        assert "hubBoard" in html
        assert "__ADMIN_URL__" not in html  # placeholder 치환됨
        assert "actions/workflows/refresh.yml" in html  # 관리자 링크

    def test_data_json_valid(self, df, tmp_path):
        from seoul_citydata.viz import write_pages_dashboard
        _, data = write_pages_dashboard(df, str(tmp_path), generated_at="2026 UTC")
        d = json.loads(Path(data).read_text(encoding="utf-8"))
        assert d["stats"]["n_areas"] == len(df)
        assert d["generated_at"] == "2026 UTC"
        assert "NaN" not in Path(data).read_text(encoding="utf-8")

    def test_data_json_includes_subway(self, df, tmp_path):
        from seoul_citydata.viz import write_pages_dashboard
        subway = {"station_count": 1, "board": []}
        _, data = write_pages_dashboard(df, str(tmp_path), subway_data=subway)
        payload = json.loads(Path(data).read_text(encoding="utf-8"))
        assert payload["subway"] == subway

    def test_data_json_includes_mobility(self, df, tmp_path):
        from seoul_citydata.viz import write_pages_dashboard
        mobility = {"bike": {"station_count": 3}, "parking": {"live_lot_count": 2}}
        _, data = write_pages_dashboard(df, str(tmp_path), mobility_data=mobility)
        payload = json.loads(Path(data).read_text(encoding="utf-8"))
        assert payload["mobility"] == mobility

    def test_data_json_includes_population(self, df, tmp_path):
        from seoul_citydata.viz import write_pages_dashboard
        population = {"dong_count": 424, "top_dongs": []}
        _, data = write_pages_dashboard(df, str(tmp_path), population_data=population)
        payload = json.loads(Path(data).read_text(encoding="utf-8"))
        assert payload["population"] == population

    def test_data_json_includes_movement(self, df, tmp_path):
        from seoul_citydata.viz import write_pages_dashboard
        movement = {"reference_date": "20260721", "periods": {}}
        _, data = write_pages_dashboard(df, str(tmp_path), movement_data=movement)
        payload = json.loads(Path(data).read_text(encoding="utf-8"))
        assert payload["movement"] == movement


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
