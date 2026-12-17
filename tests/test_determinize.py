import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import determinize as dz  # noqa: E402


def test_selftest_passes():
    r = subprocess.run([sys.executable, str(HERE / "determinize.py"), "--selftest"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "selftest PASS" in r.stdout


def test_fixture_report_has_flows(tmp_path):
    r = subprocess.run(
        [sys.executable, str(HERE / "determinize.py"),
         str(HERE / "examples" / "fixture_session.jsonl"), "--out", str(tmp_path)],
        capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    for kind in ("retry_loop", "repeat_read", "readonly_rerun", "env_preamble"):
        assert f"`{kind}`" in report, f"{kind} missing from report"


def _session(tmp_path, commands):
    """Synthetic pi-shaped transcript: one bash call + one ok result per command."""
    lines = []
    for i, cmd in enumerate(commands, 1):
        lines.append(json.dumps({"type": "message", "message": {"role": "assistant",
            "content": [{"type": "toolCall", "id": str(i), "name": "bash",
                         "arguments": {"command": cmd}}]}}))
        lines.append(json.dumps({"type": "message", "message": {"role": "toolResult",
            "toolCallId": str(i), "content": [{"type": "text", "text": "ok"}]}}))
    p = tmp_path / "session.jsonl"
    p.write_text("\n".join(lines), encoding="utf-8")
    return dz.parse_session(p)


def test_hanging_git_detected(tmp_path):
    calls = _session(tmp_path, ["git fetch origin main",
                                "git clone https://example.com/x.git",
                                "git pull --ff-only",
                                "git ls-remote origin"])
    flows = {f.kind: f for f in dz.detect(calls)}
    f = flows.get("hanging_git")
    assert f is not None, f"hanging_git missing; got {sorted(flows)}"
    assert f.occurrences == 4
    assert "gitwrap" in f.spec


def test_wrapped_git_not_flagged(tmp_path):
    wrapped = ("python -c \"import subprocess; "
               "subprocess.run(['git', 'fetch', 'origin', 'main'], timeout=100)\"")
    calls = _session(tmp_path, [wrapped, "git status", "git log -1"])
    kinds = [f.kind for f in dz.detect(calls)]
    assert "hanging_git" not in kinds, f"hanging_git wrongly flagged; got {kinds}"


def test_gitwrap_scaffold_runs(tmp_path):
    dz.scaffold(tmp_path)
    r = subprocess.run([sys.executable, str(tmp_path / "flows" / "gitwrap.py"), "--version"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().startswith("git version")
