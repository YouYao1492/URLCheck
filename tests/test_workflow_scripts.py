"""把 workflow 裡的 shell 腳本抽出來實際執行（暫存 git repo、假的 gh、本機 ping 伺服器）。"""
import os
import stat
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_step(path, name=None, index=None):
    data = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    steps = data["runs"]["steps"] if "runs" in data else data["jobs"]["keepalive"]["steps"]
    step = steps[index] if index is not None else next(s for s in steps if s.get("name") == name)
    return step["run"]


def bash(script, cwd, env=None):
    full_env = {**os.environ, **(env or {})}
    return subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=cwd, env=full_env,
                          capture_output=True, text=True)


def git(cwd, *args, env=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}).stdout.strip()


# ---------------- 保活：提交標記檔 ----------------
@pytest.fixture
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    git(work, "config", "user.name", "t")
    git(work, "config", "user.email", "t@example.com")
    git(work, "remote", "add", "origin", str(origin))
    return work, origin


def commit_days_ago(work, days):
    (work / "f.txt").write_text(f"{days}")
    git(work, "add", "f.txt")
    stamp = subprocess.run(["date", "-u", "-d", f"{days} days ago", "+%Y-%m-%dT%H:%M:%S"],
                           capture_output=True, text=True, check=True).stdout.strip()
    git(work, "commit", "-q", "-m", "old", env={"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
    git(work, "push", "-q", "-u", "origin", "main")


def test_keepalive_commits_when_repo_is_quiet(repo):
    work, origin = repo
    commit_days_ago(work, 40)
    script = load_step(".github/workflows/keepalive.yml", "Commit a marker when the repository is quiet")
    r = bash(script, work)
    assert r.returncode == 0, r.stderr
    assert (work / ".github" / "keepalive").read_text().strip().endswith("Z")
    assert git(work, "log", "-1", "--format=%s").startswith("chore: keepalive")
    assert git(origin, "log", "-1", "--format=%s", "main").startswith("chore: keepalive")   # 已推送


def test_keepalive_skips_when_recent_activity(repo):
    work, origin = repo
    commit_days_ago(work, 3)
    before = git(work, "rev-parse", "HEAD")
    r = bash(load_step(".github/workflows/keepalive.yml", "Commit a marker when the repository is quiet"), work)
    assert r.returncode == 0 and git(work, "rev-parse", "HEAD") == before
    assert not (work / ".github" / "keepalive").exists()


def test_keepalive_boundary_is_15_days(repo):
    work, _ = repo
    commit_days_ago(work, 14)
    script = load_step(".github/workflows/keepalive.yml", "Commit a marker when the repository is quiet")
    before = git(work, "rev-parse", "HEAD")
    bash(script, work)
    assert git(work, "rev-parse", "HEAD") == before          # 14 天：不提交
    commit_days_ago(work, 16)
    bash(script, work)
    assert (work / ".github" / "keepalive").exists()          # 16 天：提交


def test_keepalive_reenables_only_inactivity_disabled_workflows(tmp_path):
    calls = tmp_path / "calls.log"
    fake_gh = tmp_path / "bin" / "gh"
    fake_gh.parent.mkdir()
    fake_gh.write_text(
        '#!/usr/bin/env bash\n'
        'if [[ "$*" == *"--jq"* ]]; then printf "111\\n222\\n"; else echo "$*" >> "$CALLS"; fi\n')
    fake_gh.chmod(fake_gh.stat().st_mode | stat.S_IEXEC)
    script = load_step(".github/workflows/keepalive.yml", "Re-enable workflows disabled for inactivity")
    r = bash(script, tmp_path, env={"PATH": f"{fake_gh.parent}:{os.environ['PATH']}",
                                    "CALLS": str(calls), "REPO": "me/repo", "GH_TOKEN": "x"})
    assert r.returncode == 0, r.stderr
    assert calls.read_text().splitlines() == [
        "api -X PUT repos/me/repo/actions/workflows/111/enable",
        "api -X PUT repos/me/repo/actions/workflows/222/enable",
    ]


# ---------------- Healthchecks ping ----------------
class _Recorder(BaseHTTPRequestHandler):
    log: list = []

    def log_message(self, *a):
        pass

    def _record(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        _Recorder.log.append((self.command, self.path, self.rfile.read(n).decode() if n else ""))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    do_GET = do_POST = _record


@pytest.fixture
def ping_server():
    _Recorder.log = []
    server = HTTPServer(("127.0.0.1", 0), _Recorder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/53423f55-uuid", _Recorder.log
    server.shutdown()


def ping(url, signal, message=""):
    script = load_step(".github/actions/healthcheck/action.yml", index=0)
    return bash(script, ROOT, env={"HC_URL": url, "SIGNAL": signal, "MESSAGE": message})


@pytest.mark.parametrize("signal,suffix", [("start", "/start"), ("success", ""), ("fail", "/fail")])
def test_ping_paths(ping_server, signal, suffix):
    url, log = ping_server
    assert ping(url, signal).returncode == 0
    assert [p for _, p, _ in log] == [f"/53423f55-uuid{suffix}"]


def test_ping_trailing_slash_and_message_body(ping_server):
    url, log = ping_server
    ping(url + "/", "fail", "https://github.com/me/repo/actions/runs/1")
    assert log == [("POST", "/53423f55-uuid/fail", "https://github.com/me/repo/actions/runs/1")]


def test_ping_without_url_is_skipped():
    r = ping("", "start")
    assert r.returncode == 0 and "略過" in r.stdout


def test_ping_failure_never_fails_the_job():
    r = ping("http://127.0.0.1:9/nothing", "success")          # 連不上
    assert r.returncode == 0 and "warning" in r.stdout


def test_unknown_signal_is_an_error(ping_server):
    url, log = ping_server
    assert ping(url, "bogus").returncode == 1 and log == []
