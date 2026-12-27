"""scripts/build_docs.py 의 심야 지하철 품질 검증 처리 테스트.

네트워크 없이 돈다: 수집 함수와 대시보드 작성 함수를 모두 monkeypatch 한다.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

SCRIPT = ROOT / "scripts" / "build_docs.py"
spec = importlib.util.spec_from_file_location("build_docs", SCRIPT)
build_docs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_docs)

FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "sample_citydata.json").read_text(encoding="utf-8"))
PREVIOUS_SUBWAY = {
    "updated_at": "2026-12-26 23:52:00",
    "station_count": 8,
    "requested_station_count": 8,
    "board": [{"station": "강남", "line": "2호선"}],
}


def one_station_responses():
    return {
        "강남": [
            {
                "subwayId": "1002",
                "updnLine": "상행",
                "trainLineNm": "성수행 - 강남방면",
                "statnNm": "강남",
                "btrainSttus": "일반",
                "barvlDt": "120",
                "btrainNo": "2001",
                "recptnDt": "2026-12-27 04:10:00",
                "arvlCd": "3",
                "arvlMsg2": "2분 후",
                "arvlMsg3": "역삼",
            }
        ]
    }


@pytest.fixture
def wired(monkeypatch, tmp_path):
    """main() 이 지하철 품질 검증까지 도달하도록 수집·집계 함수를 모두 대체한다."""
    docs = tmp_path / "docs"
    docs.mkdir()
    captured = {}

    monkeypatch.setenv("SEOUL_API_KEY", "test-key")
    monkeypatch.setenv("SEOUL_SUBWAY_API_KEY", "test-subway-key")
    monkeypatch.setattr(build_docs, "ALL_AREAS", ["광화문·덕수궁"])
    monkeypatch.setattr(build_docs, "fetch", lambda area, key: FIXTURE)
    monkeypatch.setattr(build_docs, "fetch_bike_status", lambda key: [{}] * 500)
    monkeypatch.setattr(build_docs, "fetch_parking_status", lambda key: [{}] * 20)
    monkeypatch.setattr(build_docs, "build_mobility_dashboard_data", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        build_docs,
        "fetch_population_rows",
        lambda key: ([{}] * 400, {"reference_date": "2026-10-31", "reference_hour": "12"}),
    )
    monkeypatch.setattr(
        build_docs,
        "fetch_population_code_mappings",
        lambda: ({"1111": {"name": "광화문동"}}, {"2222": {"name": "유입지"}}),
    )
    monkeypatch.setattr(build_docs, "build_population_dashboard_data", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(
        build_docs,
        "fetch_movement_dashboard_data",
        lambda *a, **k: (
            {"reference_date": "2026-11-01", "periods": {"08": {"row_count": 10001}, "18": {"row_count": 10001}}},
            True,
        ),
    )

    def fake_write(df, docs_dir, **kwargs):
        captured["subway_data"] = kwargs.get("subway_data")
        captured["generated_at"] = kwargs.get("generated_at")
        return "index.html", "data.json"

    monkeypatch.setattr(build_docs, "write_pages_dashboard", fake_write)
    captured["docs"] = docs
    return captured


def write_previous(docs: Path, payload: dict) -> None:
    (docs / "data.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def run_main(docs: Path) -> int:
    return build_docs.main(["--docs", str(docs), "--min-areas", "1", "--generated-at", "2026-12-26 18:02 UTC"])


def test_night_subway_shortfall_keeps_previous_data_and_continues(wired, monkeypatch, capsys):
    write_previous(wired["docs"], {"subway": PREVIOUS_SUBWAY})
    monkeypatch.setattr(build_docs, "in_subway_night_gap", lambda: True)
    monkeypatch.setattr(build_docs, "fetch_many_station_arrivals", lambda stations, key: one_station_responses())

    assert run_main(wired["docs"]) == 0

    out = capsys.readouterr().out
    assert "::warning::지하철 수집 품질 미달: 1/8개 역" in out
    assert "심야" in out
    assert "직전 대시보드 지하철 정보 유지" in out
    assert wired["subway_data"] == PREVIOUS_SUBWAY
    assert "심야 유지" in out


def test_night_without_previous_subway_hides_section_but_continues(wired, monkeypatch, capsys):
    monkeypatch.setattr(build_docs, "in_subway_night_gap", lambda: True)
    monkeypatch.setattr(build_docs, "fetch_many_station_arrivals", lambda stations, key: {})

    assert run_main(wired["docs"]) == 0

    out = capsys.readouterr().out
    assert "::warning::지하철 수집 품질 미달: 0/8개 역" in out
    assert "유지할 지하철 정보 없음" in out
    assert wired["subway_data"] is None


def test_night_partial_responses_are_used_when_no_previous_data(wired, monkeypatch):
    monkeypatch.setattr(build_docs, "in_subway_night_gap", lambda: True)
    monkeypatch.setattr(build_docs, "fetch_many_station_arrivals", lambda stations, key: one_station_responses())

    assert run_main(wired["docs"]) == 0
    assert wired["subway_data"]["station_count"] == 1


def test_daytime_subway_shortfall_still_fails(wired, monkeypatch, capsys):
    write_previous(wired["docs"], {"subway": PREVIOUS_SUBWAY})
    monkeypatch.setattr(build_docs, "in_subway_night_gap", lambda: False)
    monkeypatch.setattr(build_docs, "fetch_many_station_arrivals", lambda stations, key: one_station_responses())

    assert run_main(wired["docs"]) == 1

    out = capsys.readouterr().out
    assert "::error::지하철 수집 품질 검증 실패: 1/8개 역" in out
    assert "subway_data" not in wired
