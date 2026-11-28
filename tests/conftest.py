"""Keep automatically generated case artifacts inside pytest's temporary workspace."""
import pytest


@pytest.fixture(autouse=True)
def temporary_reports(monkeypatch, tmp_path):
    monkeypatch.setattr("tracex.registry.DEFAULT_HOST_RUNS", tmp_path / "host-runs")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr("tracex.cli.DEFAULT_REPORT_DIR", tmp_path / "reports")
