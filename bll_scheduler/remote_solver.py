"""
Remote solve engine client (GitHub Actions) for the scheduling web app.

When the web server is small (for example a 512 MB instance), a full-season
solve can be offloaded to a GitHub Actions Linux runner. This module talks to
the GitHub REST API with the Python standard library only (urllib, json,
zipfile, base64), so no new pip dependency is needed.

Environment variables:
    BLL_GITHUB_TOKEN      fine-grained token with Actions and Contents read/write
    BLL_GITHUB_REPO       "owner/repo"
    BLL_GITHUB_WORKFLOW   workflow file name (default solve_schedule.yml)
    BLL_GITHUB_REF        branch holding the workflow (default main)
    BLL_SOLVE_MODE        auto (default) | remote | local
    BLL_GITHUB_API_URL    optional API base (default https://api.github.com)
    BLL_SOLVE_JOBS_BRANCH branch that holds job configs (default solve-jobs)

Flow:
    submit_remote_solve()  -> writes jobs/<job_id>/config.json on the jobs branch
                              and dispatches the workflow
    find_workflow_run()    -> locates the run for a job id
    get_workflow_run_status()
    download_remote_solve_result() -> downloads the artifact and rebuilds the
                              SolveResult and schedule DataFrame
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_WORKFLOW = "solve_schedule.yml"
DEFAULT_REF = "main"
DEFAULT_JOBS_BRANCH = "solve-jobs"
RUN_NAME_PREFIX = "bll-solve-"
ARTIFACT_PREFIX = "bll-solve-"
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_USER_AGENT = "schedule-solver-remote-engine"


class RemoteSolverError(RuntimeError):
    """Raised when the remote solve engine cannot complete a request."""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def is_remote_solver_configured() -> Dict[str, Any]:
    """Report whether solves should run on the remote engine.

    Returns a dict with keys: configured (bool), mode, token_set, repo,
    workflow, ref, reason.
    """
    mode = (_env("BLL_SOLVE_MODE", "auto") or "auto").lower()
    if mode not in ("auto", "remote", "local"):
        mode = "auto"
    token = _env("BLL_GITHUB_TOKEN")
    repo = _env("BLL_GITHUB_REPO")
    workflow = _env("BLL_GITHUB_WORKFLOW", DEFAULT_WORKFLOW) or DEFAULT_WORKFLOW
    ref = _env("BLL_GITHUB_REF", DEFAULT_REF) or DEFAULT_REF
    repo_ok = bool(re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo))
    have_creds = bool(token) and repo_ok
    if mode == "local":
        configured, reason = False, "Remote solving is turned off (BLL_SOLVE_MODE=local)."
    elif not token and not repo:
        configured, reason = False, "BLL_GITHUB_TOKEN and BLL_GITHUB_REPO are not set."
    elif not token:
        configured, reason = False, "BLL_GITHUB_TOKEN is not set."
    elif not repo:
        configured, reason = False, "BLL_GITHUB_REPO is not set."
    elif not repo_ok:
        configured, reason = False, "BLL_GITHUB_REPO must look like owner/repo."
    else:
        configured, reason = True, "Remote solve engine is configured."
    if mode == "remote" and not have_creds:
        reason = "BLL_SOLVE_MODE=remote but " + reason[0].lower() + reason[1:]
    return {
        "configured": configured,
        "mode": mode,
        "token_set": bool(token),
        "repo": repo,
        "workflow": workflow,
        "ref": ref,
        "jobs_branch": _env("BLL_SOLVE_JOBS_BRANCH", DEFAULT_JOBS_BRANCH) or DEFAULT_JOBS_BRANCH,
        "reason": reason,
    }


def _settings() -> Dict[str, str]:
    info = is_remote_solver_configured()
    token = _env("BLL_GITHUB_TOKEN")
    if not token or not info["repo"]:
        raise RemoteSolverError("The cloud solve engine is not configured on this server.")
    return {
        "token": token,
        "repo": info["repo"],
        "workflow": info["workflow"],
        "ref": info["ref"],
        "jobs_branch": info["jobs_branch"],
        "api": _env("BLL_GITHUB_API_URL", "https://api.github.com").rstrip("/"),
    }


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

class _NoAuthCrossHostRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but drop the Authorization header when the host changes.

    GitHub answers artifact downloads with a 302 to blob storage, which rejects
    requests that still carry GitHub's Authorization header.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is not None:
            old_host = urllib.parse.urlsplit(req.full_url).netloc.lower()
            new_host = urllib.parse.urlsplit(newurl).netloc.lower()
            if new_host != old_host:
                new_req.headers = {
                    k: v for k, v in new_req.headers.items() if k.lower() != "authorization"
                }
                new_req.unredirected_hdrs = {
                    k: v for k, v in new_req.unredirected_hdrs.items() if k.lower() != "authorization"
                }
        return new_req


_OPENER = urllib.request.build_opener(_NoAuthCrossHostRedirect)


def _request(
    method: str,
    url: str,
    token: str,
    body: Optional[Dict[str, Any]] = None,
    accept: str = "application/vnd.github+json",
    timeout: float = 60.0,
    ok_statuses: Tuple[int, ...] = (),
) -> Tuple[int, bytes, Dict[str, str]]:
    data = None
    headers = {
        "Accept": accept,
        "User-Agent": _USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
        "Authorization": "Bearer " + token,
    }
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as exc:
        payload = b""
        try:
            payload = exc.read()
        except Exception:
            pass
        if exc.code in ok_statuses:
            return exc.code, payload, {k.lower(): v for k, v in (exc.headers or {}).items()}
        detail = ""
        try:
            detail = str(json.loads(payload.decode("utf-8")).get("message", ""))
        except Exception:
            detail = payload.decode("utf-8", "replace")[:300]
        raise RemoteSolverError(
            "GitHub API " + method + " " + _safe_path(url) + " failed (" + str(exc.code) + ")"
            + (": " + detail if detail else "")
        ) from None
    except urllib.error.URLError as exc:
        raise RemoteSolverError("Could not reach GitHub: " + str(exc.reason)) from None


def _safe_path(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return parts.path or url


def _json(data: bytes) -> Any:
    if not data:
        return None
    return json.loads(data.decode("utf-8"))


def _repo_url(s: Dict[str, str], suffix: str) -> str:
    return s["api"] + "/repos/" + s["repo"] + suffix


# ---------------------------------------------------------------------------
# Job submission
# ---------------------------------------------------------------------------

def new_job_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return "job-" + stamp + "-" + uuid.uuid4().hex[:8]


def _validate_job_id(job_id: str) -> str:
    jid = str(job_id or "").strip()
    if not _JOB_ID_RE.match(jid):
        raise RemoteSolverError("Invalid job id.")
    return jid


def ensure_jobs_branch(s: Optional[Dict[str, str]] = None) -> None:
    """Create the jobs branch from the workflow ref if it does not exist yet."""
    s = s or _settings()
    branch = urllib.parse.quote(s["jobs_branch"], safe="")
    status, _, _ = _request("GET", _repo_url(s, "/git/ref/heads/" + branch), s["token"], ok_statuses=(404,))
    if status != 404:
        return
    ref = urllib.parse.quote(s["ref"], safe="")
    _, data, _ = _request("GET", _repo_url(s, "/git/ref/heads/" + ref), s["token"])
    sha = (_json(data) or {}).get("object", {}).get("sha")
    if not sha:
        raise RemoteSolverError("Could not read the " + s["ref"] + " branch to create the jobs branch.")
    status, _, _ = _request(
        "POST",
        _repo_url(s, "/git/refs"),
        s["token"],
        body={"ref": "refs/heads/" + s["jobs_branch"], "sha": sha},
        ok_statuses=(422,),  # 422: created concurrently by another request
    )


def _put_job_config(s: Dict[str, str], job_id: str, text: str) -> None:
    path = "jobs/" + job_id + "/config.json"
    url = _repo_url(s, "/contents/" + urllib.parse.quote(path))
    body: Dict[str, Any] = {
        "message": "Queue solve job " + job_id,
        "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
        "branch": s["jobs_branch"],
    }
    for attempt in range(4):
        status, _, _ = _request("PUT", url, s["token"], body=body, ok_statuses=(409, 422))
        if status not in (409, 422):
            return
        # Conflict: the file may already exist (retry needs its sha) or the branch moved.
        gstatus, gdata, _ = _request(
            "GET", url + "?ref=" + urllib.parse.quote(s["jobs_branch"], safe=""), s["token"], ok_statuses=(404,)
        )
        if gstatus != 404:
            sha = (_json(gdata) or {}).get("sha")
            if sha:
                body["sha"] = sha
        time.sleep(1.0 + attempt)
    raise RemoteSolverError("Could not save the job config to GitHub after several tries.")


def submit_remote_solve(
    cfg: Any,
    stage_time_limit_sec: float = 120.0,
    polish_time_limit_sec: float = 30.0,
    submitted_by: str = "",
    job_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Upload the season config and dispatch the cloud solve workflow."""
    from .auth import require_edit_permission
    require_edit_permission()
    s = _settings()
    jid = _validate_job_id(job_id) if job_id else new_job_id()
    if hasattr(cfg, "to_json"):
        text = cfg.to_json()
    elif isinstance(cfg, dict):
        text = json.dumps(cfg, indent=2)
    else:
        text = str(cfg)
    ensure_jobs_branch(s)
    _put_job_config(s, jid, text)

    dispatched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    wf = urllib.parse.quote(s["workflow"], safe="")
    payload = {
        "ref": s["ref"],
        "inputs": {
            "job_id": jid,
            "stage_time_limit_sec": str(int(round(float(stage_time_limit_sec)))),
            "polish_time_limit_sec": str(int(round(float(polish_time_limit_sec)))),
        },
        "return_run_details": True,
    }
    _, data, _ = _request("POST", _repo_url(s, "/actions/workflows/" + wf + "/dispatches"), s["token"], body=payload)
    run_id = None
    html_url = ""
    try:
        details = _json(data) or {}
        if isinstance(details, dict):
            run_id = details.get("workflow_run_id") or details.get("id")
            html_url = str(details.get("html_url") or "")
    except Exception:
        run_id = None
    return {
        "job_id": jid,
        "dispatched_at": dispatched_at,
        "run_id": int(run_id) if run_id else None,
        "html_url": html_url,
        "submitted_by": str(submitted_by or ""),
        "season_label": str(getattr(cfg, "season_label", "") or ""),
    }


# ---------------------------------------------------------------------------
# Run lookup and polling
# ---------------------------------------------------------------------------

def _parse_iso(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        text = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _job_id_from_run(run: Dict[str, Any]) -> str:
    for key in ("display_title", "name"):
        title = str(run.get(key) or "")
        if title.startswith(RUN_NAME_PREFIX):
            candidate = title[len(RUN_NAME_PREFIX):].strip()
            if _JOB_ID_RE.match(candidate):
                return candidate
    return ""


def _clean_run(run: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "run_id": int(run.get("id")),
        "job_id": _job_id_from_run(run),
        "status": str(run.get("status") or ""),
        "conclusion": run.get("conclusion"),
        "created_at": str(run.get("created_at") or ""),
        "updated_at": str(run.get("updated_at") or ""),
        "html_url": str(run.get("html_url") or ""),
        "display_title": str(run.get("display_title") or ""),
    }


def _list_workflow_runs(s: Dict[str, str], per_page: int = 30) -> List[Dict[str, Any]]:
    wf = urllib.parse.quote(s["workflow"], safe="")
    url = _repo_url(s, "/actions/workflows/" + wf + "/runs?event=workflow_dispatch&per_page=" + str(int(per_page)))
    _, data, _ = _request("GET", url, s["token"])
    runs = (_json(data) or {}).get("workflow_runs") or []
    return [r for r in runs if isinstance(r, dict)]


def find_workflow_run(
    job_id: str,
    dispatched_at: Optional[str] = None,
    attempts: int = 1,
    delay_sec: float = 3.0,
) -> Optional[Dict[str, Any]]:
    """Find the workflow run whose run name is bll-solve-<job_id>.

    GitHub can take a few seconds to register a dispatched run, so pass
    attempts > 1 to retry. Returns a cleaned run dict or None.
    """
    s = _settings()
    jid = _validate_job_id(job_id)
    since = _parse_iso(dispatched_at)
    for i in range(max(1, int(attempts))):
        for run in _list_workflow_runs(s, per_page=50):
            if _job_id_from_run(run) != jid:
                continue
            created = _parse_iso(run.get("created_at"))
            if since is not None and created is not None and (since - created).total_seconds() > 600:
                continue
            return _clean_run(run)
        if i < attempts - 1:
            time.sleep(delay_sec)
    return None


def get_workflow_run_status(run_id: int) -> Dict[str, Any]:
    """Return a cleaned status for one run: status queued | in_progress | completed, plus conclusion."""
    s = _settings()
    _, data, _ = _request("GET", _repo_url(s, "/actions/runs/" + str(int(run_id))), s["token"])
    return _clean_run(_json(data) or {})


def list_recent_remote_runs(limit: int = 5) -> List[Dict[str, Any]]:
    """List the most recent cloud solve runs (newest first)."""
    s = _settings()
    runs = [_clean_run(r) for r in _list_workflow_runs(s, per_page=max(10, int(limit) * 3))]
    runs = [r for r in runs if r["job_id"]]
    runs.sort(key=lambda r: r["created_at"], reverse=True)
    return runs[: max(0, int(limit))]


# ---------------------------------------------------------------------------
# Result download and reconstruction
# ---------------------------------------------------------------------------

def _download_artifact_zip(s: Dict[str, str], run_id: int, job_id: str) -> bytes:
    _, data, _ = _request("GET", _repo_url(s, "/actions/runs/" + str(int(run_id)) + "/artifacts?per_page=100"), s["token"])
    artifacts = (_json(data) or {}).get("artifacts") or []
    wanted = ARTIFACT_PREFIX + job_id
    chosen = None
    for art in artifacts:
        if art.get("name") == wanted and not art.get("expired"):
            chosen = art
            break
    if chosen is None:
        for art in artifacts:
            if not art.get("expired"):
                chosen = art
                break
    if chosen is None:
        raise RemoteSolverError("The cloud solve finished but its result file was not found (it may have expired).")
    _, blob, _ = _request(
        "GET",
        _repo_url(s, "/actions/artifacts/" + str(int(chosen["id"])) + "/zip"),
        s["token"],
        accept="application/vnd.github+json",
        timeout=120.0,
    )
    return blob


def read_result_from_zip(blob: bytes) -> Dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        names = zf.namelist()
        target = None
        for n in names:
            if n == "result.json" or n.endswith("/result.json"):
                target = n
                break
        if target is None:
            raise RemoteSolverError("The cloud solve result archive does not contain result.json.")
        return json.loads(zf.read(target).decode("utf-8"))


def capacity_report_from_dict(data: Optional[Dict[str, Any]]):
    """Rebuild a CapacityReport object from its to_dict() form."""
    if not isinstance(data, dict):
        return None
    from .capacity import CapacityFinding, CapacityReport

    findings = []
    for f in data.get("findings") or []:
        if not isinstance(f, dict):
            continue
        findings.append(
            CapacityFinding(
                severity=str(f.get("severity", "")),
                category=str(f.get("category", "")),
                scope=str(f.get("scope", "")),
                message=str(f.get("message", "")),
                suggestion=str(f.get("suggestion", "") or ""),
                needed=f.get("needed", 0) or 0,
                available=f.get("available", 0) or 0,
                soft=bool(f.get("soft", False)),
            )
        )
    return CapacityReport(
        season_label=str(data.get("season_label", "") or ""),
        findings=findings,
        division_details=dict(data.get("division_details") or {}),
        game_field_groups=list(data.get("game_field_groups") or []),
        practice_field_groups=list(data.get("practice_field_groups") or []),
        runtime_seconds=float(data.get("runtime_seconds", 0.0) or 0.0),
    )


def _to_date(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if v is None or v == "":
        return ""
    try:
        return date.fromisoformat(str(v)[:10])
    except Exception:
        return v


def reconstruct_solve_result(result: Dict[str, Any], cfg: Any = None):
    """Turn a remote result.json dict into (SolveResult, schedule_df).

    Raises RemoteSolverError when the remote run reported an error.
    """
    import pandas as pd

    from .solver import SolveResult

    if not isinstance(result, dict):
        raise RemoteSolverError("The cloud solve result was not readable.")
    if result.get("status") != "ok":
        raise RemoteSolverError(str(result.get("error") or "The cloud solve did not finish successfully."))

    columns = [str(c) for c in (result.get("schedule_columns") or [])]
    rows = result.get("schedule_rows") or []
    df = pd.DataFrame([list(r) for r in rows], columns=columns or None)
    if "Date" in df.columns:
        df["Date"] = df["Date"].map(_to_date)
    for col in df.columns:
        if col != "Date":
            df[col] = df[col].map(lambda v: "" if v is None else v)

    attrs = dict(result.get("attrs") or {})
    cap_dict = result.get("capacity_report")
    if cap_dict is not None and "capacity_report" not in attrs:
        attrs["capacity_report"] = cap_dict
    df.attrs.update(attrs)

    solve_seconds = result.get("solve_seconds", attrs.get("total_solve_seconds", result.get("runtime_sec", 0.0)))
    res = SolveResult(
        schedule_df=df,
        solve_seconds=float(solve_seconds or 0.0),
        stage_timings=dict(result.get("stage_timings") or attrs.get("stage_timings") or {}),
        flex_log=list(result.get("flex_log") or attrs.get("flex_log") or []),
        attrs=attrs,
        capacity_report=capacity_report_from_dict(cap_dict if isinstance(cap_dict, dict) else attrs.get("capacity_report")),
    )
    return res, df


def download_remote_solve_result(run_id: int, job_id: str, cfg: Any = None) -> Dict[str, Any]:
    """Download a finished cloud solve and rebuild its SolveResult.

    Returns dict with keys: solve_result, schedule_df, result (raw result.json),
    config (SeasonConfig snapshot used for the solve, or None).
    """
    s = _settings()
    jid = _validate_job_id(job_id) if job_id else ""
    blob = _download_artifact_zip(s, int(run_id), jid)
    result = read_result_from_zip(blob)
    res, df = reconstruct_solve_result(result, cfg)
    snap = None
    if isinstance(result.get("config"), dict):
        try:
            from .config import SeasonConfig

            snap = SeasonConfig.from_dict(result["config"])
        except Exception:
            snap = None
    return {"solve_result": res, "schedule_df": df, "result": result, "config": snap}
