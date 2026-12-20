"""Supervise recurring and long-lived lab programs under the separate job account."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import time

LAB = Path("/var/lib/scholar/work/lab")
OUTPUT = LAB/"job-data"


def declarations():
    jobs = {}
    for path in sorted((LAB/"jobs").glob("*.json")):
        if len(jobs)>=8:
            break
        try:
            if not re.fullmatch("[a-z0-9_-]{1,48}",path.stem) or path.is_symlink() or path.stat().st_size>4096:
                continue
            config = json.loads(path.read_text())
            script = path.with_suffix(".py")
            if not script.is_file() or script.is_symlink():
                continue
            every = config["every_seconds"]
            if type(every) is not int or every<0:
                continue
            # Zero denotes a continuous worker. Back off on exit.
            jobs[path.stem] = (script, max(60,every),path.stat().st_mtime_ns,script.stat().st_mtime_ns)
        except (OSError,ValueError,KeyError,TypeError):
            continue
    return jobs


def supervise():
    running = {}
    due = {}
    while True:
        jobs = declarations()
        if shutil.disk_usage("/").free<10*1024**3 or shutil.disk_usage(OUTPUT).free<256*1024**2:
            jobs = {}
        for name,(config,proc) in list(running.items()):
            if proc.poll() is None and config==jobs.get(name):
                continue
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                due.pop(name,None)
            print(name,"exited",proc.returncode)
            del running[name]
        for name,config in jobs.items():
            if name in running or time.time()<due.get(name,0):
                continue
            script,interval,_,_ = config
            folder = OUTPUT/name
            folder.mkdir(exist_ok=True)
            proc = subprocess.Popen([LAB/"venv/bin/python","-B","-u",script],cwd=folder)
            running[name] = config,proc
            due[name] = time.time()+interval
            print(name,"started",proc.pid)
        time.sleep(10)


if __name__=="__main__":
    supervise()
