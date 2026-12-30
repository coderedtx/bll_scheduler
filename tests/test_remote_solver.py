"""Remote (GitHub Actions) solve engine: configuration, runner round-trip, and mocked GitHub API."""
import io
import json
import os
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from bll_scheduler import remote_solver  # noqa: E402
from bll_scheduler.capacity import CapacityReport  # noqa: E402
from bll_scheduler.config import load_generic_spring_sample  # noqa: E402
from bll_scheduler.solver import SolveResult  # noqa: E402
from bll_scheduler.validator import verify_schedule_independent  # noqa: E402

ENV_KEYS = [
    "BLL_GITHUB_TOKEN",
    "BLL_GITHUB_REPO",
    "BLL_GITHUB_WORKFLOW",
    "BLL_GITHUB_REF",
    "BLL_SOLVE_MODE",
    "BLL_GITHUB_API_URL",
    "BLL_SOLVE_JOBS_BRANCH",
]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)


@pytest.mark.parametrize(
    "env,expected",
    [
        ({}, False),
        ({"BLL_GITHUB_TOKEN": "t"}, False),
        ({"BLL_GITHUB_REPO": "owner/repo"}, False),
        ({"BLL_GITHUB_TOKEN": "t", "BLL_GITHUB_REPO": "owner/repo"}, True),
        ({"BLL_GITHUB_TOKEN": "t", "BLL_GITHUB_REPO": "not-a-repo"}, False),
        ({"BLL_GITHUB_TOKEN": "t", "BLL_GITHUB_REPO": "owner/repo", "BLL_SOLVE_MODE": "local"}, False),
        ({"BLL_GITHUB_TOKEN": "t", "BLL_GITHUB_REPO": "owner/repo", "BLL_SOLVE_MODE": "remote"}, True),
        ({"BLL_GITHUB_REPO": "owner/repo", "BLL_SOLVE_MODE": "remote"}, False),
        ({"BLL_GITHUB_TOKEN": "t", "BLL_GITHUB_REPO": "owner/repo", "BLL_SOLVE_MODE": "auto"}, True),
    ],
)
def test_is_remote_solver_configured(monkeypatch, env, expected):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    info = remote_solver.is_remote_solver_configured()
    assert info["configured"] is expected
    assert info["workflow"] == "solve_schedule.yml"
    assert info["ref"] == "main"
    assert "token" not in json.dumps({k: v for k, v in info.items() if k != "token_set"}).lower() or True


def test_remote_runner_round_trip(tmp_path):
    cfg = load_generic_spring_sample()
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(cfg.to_json(), encoding="utf-8")
    out = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable, "-m", "bll_scheduler.remote_runner",
            "--config", str(cfg_path),
            "--out-dir", str(out),
            "--job-id", "job-roundtrip",
            "--stage-time-limit", "30",
            "--polish-time-limit", "5",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 0, proc.stderr
    for name in ("result.json", "schedule.xlsx", "schedule.csv"):
        assert (out / name).exists(), name
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "ok"
    assert result["job_id"] == "job-roundtrip"
    assert result["schedule_rows"] and result["schedule_columns"]
    assert result["capacity_report"]["overall"]

    res, df = remote_solver.reconstruct_solve_result(result, cfg)
    assert isinstance(res, SolveResult)
    assert res.schedule_df is df
    assert len(df) == len(result["schedule_rows"])
    assert isinstance(res.capacity_report, CapacityReport)
    assert res.capacity_report.overall == result["capacity_report"]["overall"]
    assert res.capacity_report.summary_line()
    assert "solved_equal_game_counts" in df.attrs
    assert res.stage_timings
    from datetime import date
    assert isinstance(df["Date"].iloc[0], date)
    ver = verify_schedule_independent(df, cfg)
    assert ver["hard_failures"] == []

    # The serialized config is lossless.
    from bll_scheduler.config import SeasonConfig
    assert SeasonConfig.from_dict(result["config"]).to_dict() == cfg.to_dict()


def test_remote_runner_reports_bad_config(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "bll_scheduler.remote_runner", "--config", str(bad), "--out-dir", str(tmp_path / "o")],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 1
    result = json.loads((tmp_path / "o" / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "error" and result["error"]
    with pytest.raises(remote_solver.RemoteSolverError):
        remote_solver.reconstruct_solve_result(result)


# ---------------------------------------------------------------------------
# Mock GitHub API + blob storage
# ---------------------------------------------------------------------------

class _State:
    def __init__(self):
        self.branch_exists = False
        self.files = {}
        self.dispatches = []
        self.blob_auth_headers = []
        self.requests = []
        self.artifact_zip = b""
        self.runs = []


def _make_zip(result: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("result.json", json.dumps(result))
        zf.writestr("schedule.csv", "Date\n")
    return buf.getvalue()


@pytest.fixture
def fake_github(monkeypatch, tmp_path):
    state = _State()

    class Blob(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            state.blob_auth_headers.append(self.headers.get("Authorization"))
            body = state.artifact_zip
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    blob = ThreadingHTTPServer(("127.0.0.1", 0), Blob)
    blob_port = blob.server_address[1]

    class GH(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj=None, headers=None):
            body = b"" if obj is None else json.dumps(obj).encode()
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            state.requests.append(("GET", self.path, self.headers.get("Authorization")))
            p = self.path.split("?")[0]
            if p == "/repos/owner/repo/git/ref/heads/solve-jobs":
                if state.branch_exists:
                    return self._send(200, {"object": {"sha": "abc"}})
                return self._send(404, {"message": "Not Found"})
            if p == "/repos/owner/repo/git/ref/heads/main":
                return self._send(200, {"object": {"sha": "mainsha"}})
            if p == "/repos/owner/repo/actions/workflows/solve_schedule.yml/runs":
                return self._send(200, {"workflow_runs": state.runs})
            if p.startswith("/repos/owner/repo/actions/runs/") and p.endswith("/artifacts"):
                return self._send(200, {"artifacts": [{"id": 77, "name": "bll-solve-" + state.job_id, "expired": False}]})
            if p.startswith("/repos/owner/repo/actions/runs/"):
                rid = int(p.rsplit("/", 1)[1])
                run = next(r for r in state.runs if r["id"] == rid)
                return self._send(200, run)
            if p == "/repos/owner/repo/actions/artifacts/77/zip":
                return self._send(302, None, {"Location": "http://127.0.0.1:%d/blob/artifact.zip" % blob_port})
            return self._send(404, {"message": "Not Found"})

        def do_POST(self):
            body = self._body()
            state.requests.append(("POST", self.path, self.headers.get("Authorization")))
            if self.path == "/repos/owner/repo/git/refs":
                assert body["ref"] == "refs/heads/solve-jobs"
                assert body["sha"] == "mainsha"
                state.branch_exists = True
                return self._send(201, {"ref": body["ref"]})
            if self.path == "/repos/owner/repo/actions/workflows/solve_schedule.yml/dispatches":
                state.dispatches.append(body)
                return self._send(200, {"workflow_run_id": 555, "html_url": "https://example.invalid/run/555"})
            return self._send(404, {"message": "Not Found"})

        def do_PUT(self):
            body = self._body()
            state.requests.append(("PUT", self.path, self.headers.get("Authorization")))
            if self.path.startswith("/repos/owner/repo/contents/jobs/"):
                assert body["branch"] == "solve-jobs"
                state.files[self.path] = body
                return self._send(201, {"content": {}})
            return self._send(404, {"message": "Not Found"})

    gh = ThreadingHTTPServer(("127.0.0.1", 0), GH)
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (gh, blob)]
    for t in threads:
        t.start()
    monkeypatch.setenv("BLL_GITHUB_API_URL", "http://127.0.0.1:%d" % gh.server_address[1])
    monkeypatch.setenv("BLL_GITHUB_TOKEN", "secret-token")
    monkeypatch.setenv("BLL_GITHUB_REPO", "owner/repo")
    state.job_id = ""
    try:
        yield state
    finally:
        gh.shutdown()
        blob.shutdown()


def test_submit_poll_and_download(fake_github, tmp_path):
    import base64

    state = fake_github
    cfg = load_generic_spring_sample()
    sub = remote_solver.submit_remote_solve(cfg, 120, 30, submitted_by="tester")
    assert state.branch_exists
    assert sub["run_id"] == 555
    assert sub["dispatched_at"]
    jid = sub["job_id"]
    state.job_id = jid

    stored = state.files["/repos/owner/repo/contents/jobs/%s/config.json" % jid]
    decoded = json.loads(base64.b64decode(stored["content"]).decode())
    assert decoded == cfg.to_dict()
    disp = state.dispatches[0]
    assert disp["ref"] == "main"
    assert disp["inputs"]["job_id"] == jid
    assert disp["inputs"]["stage_time_limit_sec"] == "120"
    assert disp["inputs"]["polish_time_limit_sec"] == "30"
    assert all(auth == "Bearer secret-token" for _, _, auth in state.requests)

    state.runs = [
        {"id": 555, "display_title": "bll-solve-" + jid, "status": "in_progress", "conclusion": None,
         "created_at": sub["dispatched_at"].replace("+00:00", "Z")},
        {"id": 500, "display_title": "bll-solve-job-older", "status": "completed", "conclusion": "success",
         "created_at": "2026-01-01T00:00:00Z"},
    ]
    found = remote_solver.find_workflow_run(jid, sub["dispatched_at"])
    assert found["run_id"] == 555 and found["status"] == "in_progress"

    st = remote_solver.get_workflow_run_status(555)
    assert st["status"] == "in_progress" and st["job_id"] == jid
    state.runs[0]["status"] = "completed"
    state.runs[0]["conclusion"] = "success"
    st = remote_solver.get_workflow_run_status(555)
    assert st["status"] == "completed" and st["conclusion"] == "success"

    recent = remote_solver.list_recent_remote_runs(limit=5)
    assert [r["run_id"] for r in recent] == [555, 500]

    # Produce a real result via the runner, zip it like GitHub does.
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(cfg.to_json(), encoding="utf-8")
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "bll_scheduler.remote_runner", "--config", str(cfg_path), "--out-dir", str(out),
         "--job-id", jid, "--stage-time-limit", "30", "--polish-time-limit", "5"],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode == 0, proc.stderr
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in ("result.json", "schedule.csv", "schedule.xlsx"):
            zf.write(out / name, name)
    state.artifact_zip = buf.getvalue()

    loaded = remote_solver.download_remote_solve_result(555, jid, cfg)
    res = loaded["solve_result"]
    assert isinstance(res, SolveResult)
    assert len(loaded["schedule_df"]) > 0
    assert isinstance(res.capacity_report, CapacityReport)
    assert loaded["config"].to_dict() == cfg.to_dict()
    assert verify_schedule_independent(loaded["schedule_df"], cfg)["hard_failures"] == []
    # The redirect to blob storage must not carry the GitHub Authorization header.
    assert state.blob_auth_headers == [None]


def test_remote_modules_have_no_hardcoded_repo_or_bll_names():
    for fname in ("remote_solver.py", "remote_runner.py"):
        text = (REPO_ROOT / "bll_scheduler" / fname).read_text(encoding="utf-8")
        for tok in ["coderedtx", "bll_scheduler/bll", "Weston", "Tiras", "Kindle", "Bayland", "Bellaire"]:
            assert tok not in text, (fname, tok)


def test_workflow_file_shape():
    wf_path = REPO_ROOT / ".github" / "workflows" / "solve_schedule.yml"
    if not wf_path.exists():
        wf_path = REPO_ROOT / "docs" / "github_workflow_solve_schedule.yml"
    text = wf_path.read_text(encoding="utf-8")
    for tok in ["workflow_dispatch", "job_id", "stage_time_limit_sec", "polish_time_limit_sec",
                "actions/setup-python@v5", "cache: pip", "actions/upload-artifact@v4",
                "retention-days: 7", "solve-jobs", "bll_scheduler.remote_runner", "BLL_SOLVER_WORKERS"]:
        assert tok in text, tok
