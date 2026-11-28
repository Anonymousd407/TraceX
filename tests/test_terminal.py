"""Terminal presentation and the provenance of the release coverage counts."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from tracex.cli import main
from tracex.registry import matrix, release_checks
from tracex.terminal import AIDERS, TECH, Terminal


ROOT = Path(__file__).resolve().parents[1]


class Tty(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture
def terminal(monkeypatch):
    stdout, stderr = Tty(), Tty()
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.delenv("NO_COLOR", raising=False)
    return stdout, stderr


def invoke(terminal, args):
    stdout, stderr = terminal
    with redirect_stdout(stdout), redirect_stderr(stderr):
        return main(args)


def test_startup_displays_brand_counts_and_commands(terminal):
    stdout, _ = terminal
    assert invoke(terminal, []) == 0
    text = stdout.getvalue()
    assert "\x1b[1;36m" in text and AIDERS[0] in text and TECH[0] in text
    for field in ("TraceX v0.4.0", "TraceX | Advanced OSINT Intelligence Engine", "Developed by Shadrack Musa Nzowa",
                  "Technical Assessment for AidersTech", "Every digital footprint tells a story.",
                  "Cataloged platforms 217", "Implemented providers 59", "Tested providers 59",
                  "Live-verified providers 27", "search", "doctor", "providers", "serve"):
        assert field in text


@pytest.mark.parametrize("options", [
    ["--no-color", "doctor"], ["providers", "--implemented", "--no-color"],
    ["--no-color", "--help"], ["search", "--help", "--no-color"], ["--no-color", "--version"],
])
def test_color_opt_out_on_a_terminal(terminal, options):
    if "--help" in options or "--version" in options:
        with pytest.raises(SystemExit) as done:
            invoke(terminal, options)
        assert done.value.code == 0
    else:
        assert invoke(terminal, options) == 0
    stdout, stderr = terminal
    assert stdout.getvalue().count("TraceX v0.4.0") == 1
    assert "\x1b" not in stdout.getvalue() + stderr.getvalue()


def test_environment_color_opt_out(terminal, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert invoke(terminal, []) == 0
    assert "\x1b" not in terminal[0].getvalue()


@pytest.mark.parametrize("columns", [24, 42, 80])
def test_responsive_banner_and_tables(columns, monkeypatch):
    monkeypatch.setenv("COLUMNS", str(columns))
    plain = io.StringIO()
    output = Terminal(plain)
    output.banner(matrix()["stats"])
    output.table(["PROVIDER", "OUTCOME", "DETAIL"], [["email-dns", "PROVIDER_UNAVAILABLE", "A DNS lookup failed."]])
    lines = plain.getvalue().splitlines()
    assert max(map(len, lines)) <= columns
    assert "\x1b" not in plain.getvalue()
    assert (AIDERS[0] in lines) == (columns == 42)
    assert ("AIDERS TECH" in lines) == (columns == 24)


@pytest.mark.parametrize("command", ["providers", "catalog"])
def test_catalog_json_is_plain_even_on_tty(terminal, command):
    assert invoke(terminal, [command, "--json", "--implemented"]) == 0
    stdout, stderr = terminal
    data = json.loads(stdout.getvalue())
    assert data["stats"]["live_verified"] == 27 and len(data["catalog"]) == 59
    assert "\x1b" not in stdout.getvalue() and not stderr.getvalue()


def test_search_json_matches_all_exports_on_tty(terminal, tmp_path):
    files = [tmp_path / ("case." + ext) for ext in ["json", "csv", "pdf"]]
    args = ["search", "--phone", "+12025550142", "--json"]
    for path in files:
        args.extend(["--export", str(path)])
    assert invoke(terminal, args) == 0
    stdout, stderr = terminal
    assert stdout.getvalue() == files[0].read_text() and not stderr.getvalue()
    assert json.loads(stdout.getvalue())["state"] == "complete"
    assert "\x1b" not in stdout.getvalue() and b"TraceX v0.4.0" not in files[1].read_bytes()
    assert files[2].read_bytes().startswith(b"%PDF-")


def test_failed_json_lookup_keeps_exit_code(terminal):
    assert invoke(terminal, ["search", "--phone", "+12025550142", "--provider", "github", "--json"]) == 3
    report = json.loads(terminal[0].getvalue())
    assert report["operations"][-1]["outcome"] == "UNSUPPORTED_IDENTIFIER" and not terminal[1].getvalue()


def test_receipt_provenance_and_scope():
    original = json.loads((ROOT / "kali-live-checks.json").read_bytes())
    sandbox = json.loads((ROOT / "Docs/CLI-LIVE-CHECKS.json").read_bytes())
    assert not release_checks(sandbox)
    verified = {row["platform_id"]: row["live_verified_at"] for row in matrix()["catalog"] if row["live_verified"]}
    historical = {c["provider"] for c in original["checks"] if c["verified"]}
    index = json.loads((ROOT / "tracex/data/host-checks.json").read_bytes())
    assert historical.issubset(verified)
    latest = json.loads((ROOT / "tracex/data/host-health.json").read_bytes())
    current = json.loads((ROOT / "tracex/data/host-health-20261127T151106Z.json").read_bytes())
    targeted = json.loads((ROOT / "tracex/data/host-health-20261128T195054Z.json").read_bytes())
    assert targeted["health"] == {"linkedin-search": {"name": "VERIFIED"}}
    checks = index["checks"] + latest["checks"] + current["checks"] + targeted["checks"]
    assert verified == {pid: max(c["finished_at"] for c in checks if c["provider"] == pid)
                        for pid in {c["provider"] for c in checks}}
    assert len(current["checks"]) == 30 and len(verified) == 27 and len(index["checks"]) == 28 and len(latest["checks"]) == 16



@pytest.mark.parametrize("fault", ["version", "digest", "outcome", "verified", "empty", "reference", "release"])
def test_stale_or_unsupported_attestation_is_excluded(fault):
    receipt = json.loads((ROOT / "kali-live-checks.json").read_bytes())
    check = receipt["checks"][0]
    if fault == "version":
        check["operations"][0]["version"] = "0"
    elif fault == "digest":
        check["evidence"][0]["fields"]["handle"] = "changed"
    elif fault == "outcome":
        check["operations"][-1]["outcome"] = "TIMEOUT"
    elif fault == "verified":
        check["verified"] = False
    elif fault == "empty":
        check["operations"] = []
    elif fault == "reference":
        check["operations"][0]["evidence_ids"] = ["missing"]
    else:
        receipt["tool_version"] = "old"
    assert check["provider"] not in release_checks(receipt)
