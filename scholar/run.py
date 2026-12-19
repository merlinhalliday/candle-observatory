"""Run one bounded Codex session. systemd schedules and kills the whole process group."""
from datetime import datetime, timezone
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path("/var/lib/scholar/work")
LAB = ROOT / "lab"
RECORDS = ROOT / "records"
CODEX = "/usr/local/bin/codex"
MODEL = "gpt-6.3-astra"


def run():
    if min(shutil.disk_usage("/").free // 20, shutil.disk_usage(ROOT).free) < 512 * 1024**2:
        raise SystemExit("Paused for disk reserve")
    login = subprocess.run([CODEX,"login","status"], capture_output=True)
    if login.returncode:
        raise SystemExit("Login required. Run Research.ps1 login on the development PC.")
    now = datetime.now(timezone.utc)
    report = RECORDS / now.strftime("%Y-%m-%dT%H%M%SZ.md")
    pending = report.with_suffix(".partial")
    brief = Path(__file__).with_name("RESEARCH_BRIEF.md").read_text()
    prompt = f"{brief}\n\nThe current run began at {now.isoformat()}. Begin the investigation."
    cmd = [CODEX,"exec","--skip-git-repo-check","--ephemeral","--model",MODEL,
           "-c",'model_reasoning_effort="medium"',"-o",str(pending),"-"]
    # Avoid logging private data, tool output or the model's transcript.
    result = subprocess.run(cmd, input=prompt, text=True, cwd=LAB,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if result.returncode or not pending.exists() or not pending.stat().st_size:
        errors = [s[:300] for s in result.stderr.splitlines() if s.startswith("ERROR:")]
        print(errors[-1] if errors else "No completed report",file=sys.stderr)
        raise SystemExit(result.returncode or 1)
    pending.replace(report)
    # Keep changing hypotheses outside the agent's writable lab as dated evidence.
    hypotheses = LAB/"HYPOTHESES.md"
    if hypotheses.is_file() and hypotheses.resolve()==hypotheses and hypotheses.stat().st_size<=2_000_000:
        plans = RECORDS/"plans"
        plans.mkdir(exist_ok=True)
        shutil.copyfile(hypotheses,plans/report.name)
    print("Report ready",report.name)


if __name__ == "__main__":
    run()
