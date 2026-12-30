"""One research turn, with durable project threads and independent reviews."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path("/var/lib/scholar/work")
LAB = ROOT / "lab"
RECORDS = ROOT / "records"
CODEX = "/usr/local/bin/codex"
MODEL = "gpt-6.3-astra"
GIB = 1024**3


def capacity(now):
    """Measure free space, including non-research growth on the shared host."""
    path = RECORDS/"capacity.json"
    samples = json.loads(path.read_text()) if path.exists() else []
    samples = [s for s in samples if 0 < now-s["time"] <= 8*86400]
    sample = {"time": now}
    lines = []
    for name, folder, warning, reserve in [("host", "/", 25, 10), ("lab", ROOT, 3, 0.5)]:
        free = shutil.disk_usage(folder).free / GIB
        sample[name] = free
        line = f"{name} {free:.2f} GiB free"
        warn = free < warning
        if samples and now-samples[0]["time"] >= 3*86400:
            days = (now-samples[0]["time"]) / 86400
            growth = (samples[0][name]-free) / days
            if growth > 0:
                left = max(0, free-reserve)/growth
                line += f", ~{left:.0f} days to reserve at recent net growth"
                warn |= left < 30
        if hasattr(os, "statvfs"):
            info = os.statvfs(folder)
            if info.f_files and info.f_favail < info.f_files/5:
                line += ", low free inodes"
                warn = True
        lines.append(("WARNING " if warn else "") + line)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(samples + [sample]))
    tmp.replace(path)
    return " | ".join(lines)


def clear_training(folder):
    # Only this fixed directory on a separate filesystem is disposable.
    if folder.is_symlink() or not folder.is_mount():
        return False
    session = folder/"session"
    if session.is_symlink():
        return False
    if session.exists():
        shutil.rmtree(session)
    session.mkdir(mode=0o700)
    return True


def read_request(now):
    """Take one dated request at most once. Leave future requests queued."""
    queue = LAB/"followups"
    for path in sorted(queue.glob("*.json")):
        if path.is_symlink() or not path.is_file() or path.stat().st_size>8192:
            continue
        try:
            request = json.loads(path.read_text())
            due = datetime.fromisoformat(request["utc"])
            topic = request["thread"]
            task = request["question"]
            if not re.fullmatch("[a-z0-9_-]{1,48}",topic) or not isinstance(task,str) or not task.strip():
                raise ValueError("Invalid request")
            if due<=now:
                path.rename(RECORDS/("request-"+now.strftime("%Y%m%dT%H%M%SZ")+".json"))
                return topic,task
        except (ValueError,KeyError,TypeError):
            print("Invalid follow-up",ascii(path.name))
    return None


def invoke(prompt, pending, previous):
    cmd = [CODEX,"exec"]
    if previous:
        cmd.append("resume")
    cmd += ["--skip-git-repo-check","--model",MODEL,"--json",
            "-c",'model_reasoning_effort="high"',"-c","model_context_window=872000",
            "-o",str(pending)]
    if previous:
        cmd.append(previous)
    cmd.append("-")
    thread,usage = None,{}
    # Discard intermediate statements and command results, keeping only counters.
    with subprocess.Popen(cmd,cwd=LAB,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        proc.stdin.write(prompt)
        proc.stdin.close()
        for line in proc.stdout:
            event = json.loads(line)
            if event["type"]=="thread.started":
                thread = event["thread_id"]
            if event["type"]=="turn.completed":
                usage = event.get("usage") or {}
        result = proc.wait()
    return result,thread,usage


def schedule(now):
    daily = now.replace(hour=4, minute=15, second=0, microsecond=0)
    if daily <= now:
        daily += timedelta(days=1)
    # Leave time for the final report and cleanup before systemd stops the unit.
    finish = now + timedelta(hours=2, minutes=40)
    jobs = sorted(p.stem for p in (LAB/"jobs").glob("*.json")
                  if re.fullmatch("[a-z0-9_-]{1,48}", p.stem))
    return (f"Session start {now.isoformat()}. Finish by {finish.isoformat()} "
            f"(three-hour service limit). Next scheduled daily start {daily.isoformat()}. "
            f"Declared jobs (verify progress): {', '.join(jobs) or 'none'}. "
            "Use supervised jobs for lengthy work. Check prior handoffs before starting new work.")


def run(mode="daily"):
    now = datetime.now(timezone.utc)
    if shutil.disk_usage("/").free<10*1024**3 or shutil.disk_usage(ROOT).free<512*1024**2:
        raise SystemExit("Paused for disk reserve")
    if mode=="followup":
        recent = RECORDS/"last-followup"
        if recent.exists() and now.timestamp()-recent.stat().st_mtime<3600:
            return
        if not any((LAB/"followups").glob("*.json")):
            return
    if subprocess.run([CODEX,"login","status"],capture_output=True).returncode:
        raise SystemExit("Login required. Run Research.cmd login.")
    topic,task = "research","Continue the most promising investigation."
    if mode=="followup":
        request = read_request(now)
        if not request:
            return
        topic,task = request
        recent.touch()
    if mode=="review":
        topic = "review-"+now.strftime("%Y%m%dT%H%M%SZ")
        task = ("Independent review in a fresh session. Reproduce and challenge recent findings. "
                "Look for leakage, missing observations, selection bias and uncounted tests. "
                "Do not change existing plans, scripts or notes. Return a review with actionable tests.")
    report = RECORDS/now.strftime("%Y-%m-%dT%H%M%SZ.md")
    pending = report.with_suffix(".partial")
    state = RECORDS/"threads.json"
    threads = json.loads(state.read_text()) if state.exists() else {}
    previous = threads.get(topic,{})
    brief = Path(__file__).with_name("RESEARCH_BRIEF.md").read_text()
    space = capacity(now.timestamp())
    scratch = LAB/"scratch"
    try:
        ready = clear_training(scratch)
    except OSError as error:
        print("Scratch unavailable", error)
        ready = False
    if ready:
        free = shutil.disk_usage(scratch).free/GIB
        space += f" | disposable scratch/session {free:.2f} GiB free"
        os.environ["PIP_NO_CACHE_DIR"] = "1"
        os.environ["JOBLIB_TEMP_FOLDER"] = str(scratch/"session")
    else:
        space += " | WARNING training scratch unavailable"
    print(space, flush=True)
    prompt = f"{brief}\n\nStorage: {space}\n{schedule(now)}\nMode {mode}. Thread {topic}. {task}"
    try:
        result,thread,usage = invoke(prompt,pending,previous.get("id"))
    finally:
        if ready:
            try:
                clear_training(scratch)
            except OSError as error:
                print("Retry scratch cleanup next session", error)
    # The CLI returns cumulative counters on resume.
    base = previous.get("usage",{}) if thread==previous.get("id") else {}
    delta = {k:v-base.get(k,0) for k,v in usage.items() if isinstance(v,int)}
    ok = bool(not result and thread and pending.exists() and pending.stat().st_size)
    with (RECORDS/"usage.jsonl").open("a") as log:
        print(json.dumps(dict(utc=now.isoformat(),mode=mode,thread=topic,ok=ok,tokens=delta)),file=log)
    if not ok:
        raise SystemExit("Turn failed. Check login, model access and allowance. No automatic retry.")
    with pending.open("a") as output:
        output.write(f"\n\nStorage at start | {space}\n")
    if mode!="review":
        threads[topic] = dict(id=thread,usage=usage)
        tmp = state.with_suffix(".tmp")
        tmp.write_text(json.dumps(threads))
        tmp.replace(state)
    pending.replace(report)
    hypotheses = LAB/"HYPOTHESES.md"
    if hypotheses.is_file() and hypotheses.resolve()==hypotheses and hypotheses.stat().st_size<=2_000_000:
        plans = RECORDS/"plans"
        plans.mkdir(exist_ok=True)
        shutil.copyfile(hypotheses,plans/report.name)
    print("Report ready",report.name,topic,delta)


if __name__=="__main__":
    import fcntl
    with (RECORDS/"codex.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("Codex already running")
        else:
            run(sys.argv[1] if len(sys.argv)>1 else "daily")
