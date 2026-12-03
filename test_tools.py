"""tools.py 的单元测试：正常值、边界、错误路径各覆盖一遍。

运行：
    python -m pytest -q
"""
import pandas as pd
import pytest

from src import tools


@pytest.fixture
def real_data():
    """用仓库自带的 data/energy.csv，测完恢复默认路径。"""
    tools.set_data_path("data/energy.csv")
    yield
    tools.set_data_path("data/energy.csv")


def test_describe_stats_shape(real_data):
    res = tools.describe_stats()
    assert res["count"] == 270
    assert res["start"] == "2025-08-20"
    assert res["end"] == "2025-11-17"
    assert res["mean"] == pytest.approx(83.05, abs=0.05)
    # 三个区域都要出现
    assert set(res["mean_by_zone"]) == {"宿舍A", "教学楼B", "机房C"}


def test_describe_stats_bad_column(real_data):
    res = tools.describe_stats(column="不存在的列")
    assert "error" in res


def test_detect_outliers_per_zone_vs_global(real_data):
    """同样的 z，换基准会换掉命中区域 —— 这是对比实验的核心结论。"""
    per_zone = tools.detect_outliers(z=2.5, per_zone=True)
    glob = tools.detect_outliers(z=2.5, per_zone=False)

    zones_per_zone = {r["zone"] for r in per_zone["top_outliers"]}
    zones_global = {r["zone"] for r in glob["top_outliers"]}

    assert zones_per_zone == {"宿舍A"}
    assert zones_global == {"机房C"}
    assert zones_per_zone != zones_global


def test_detect_outliers_sorted_by_abs_z(real_data):
    rows = tools.detect_outliers(z=2.0, limit=10, per_zone=True)["top_outliers"]
    abs_z = [abs(r["z"]) for r in rows]
    assert abs_z == sorted(abs_z, reverse=True)


def test_detect_outliers_strict_threshold_can_be_empty(real_data):
    res = tools.detect_outliers(z=3.0, per_zone=False)
    assert res["outlier_count"] == 0
    assert res["top_outliers"] == []


def test_compare_period_structure(real_data):
    res = tools.compare_period(period_days=30)
    assert set(res["change_pct"]) == {"宿舍A", "教学楼B", "机房C"}
    # 三个区域环比都是下降的
    assert all(v < 0 for v in res["change_pct"].values())


def test_compare_period_window_too_long(real_data):
    """窗口比历史还长时，要返回可读的错误而不是崩溃。"""
    res = tools.compare_period(period_days=9999)
    assert "error" in res


def test_trend_forecast_length(real_data):
    res = tools.trend_forecast(days=3, window=7)
    for zone, info in res["by_zone"].items():
        assert len(info["forecast_next_days"]) == 3
        assert isinstance(info["daily_slope"], float)


def test_trend_forecast_bad_column(real_data):
    res = tools.trend_forecast(column="xxx")
    assert "error" in res


def test_empty_csv_does_not_crash(tmp_path):
    """只有表头的空数据，允许报错，但不许抛异常。"""
    empty = tmp_path / "empty.csv"
    pd.DataFrame(columns=["date", "zone", "kwh"]).to_csv(empty, index=False)
    tools.set_data_path(str(empty))
    try:
        res = tools.describe_stats()
        assert res.get("count", 0) == 0 or "error" in res
    finally:
        tools.set_data_path("data/energy.csv")


def test_tool_registry_matches_schemas():
    """模型能看到几个工具，就必须有几个能执行 —— 漏注册是常见 bug。"""
    schema_names = {s["function"]["name"] for s in tools.TOOL_SCHEMAS}
    assert schema_names == set(tools.TOOL_FUNCS)
