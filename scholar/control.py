"""Private display and download helpers. Run as scholar, never as root."""
from pathlib import Path
import sqlite3
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path("/var/lib/scholar/work")
LAB = ROOT / "lab"
RECORDS = ROOT / "records"


def show(path):
    if not path or path.is_symlink() or not path.is_file():
        print("No completed report yet.")
        return
    text = path.read_text(errors="replace")[:100000]
    print("".join(c for c in text if c.isprintable() or c in "\n\t"))


def download():
    paths = list(RECORDS.glob("*.md")) + list((RECORDS/"plans").glob("*.md")) + list(LAB.glob("*.md"))
    for folder in ("experiments","jobs"):
        for p in (LAB/folder).rglob("*"):
            if p.suffix in (".py",".md",".json",".sql",".toml",".txt",".R"):
                paths.append(p)
    partial = RECORDS/"download.partial"
    with ZipFile(partial,"w",compression=ZIP_DEFLATED) as z:
        for p in paths:
            if p.is_file() and p.resolve()==p and p.stat().st_size<=2_000_000:
                z.write(p,p.relative_to(ROOT))
    partial.replace(RECORDS/"research.zip")


def experiments():
    show(LAB/"HYPOTHESES.md")
    path = RECORDS/"experiments.sqlite"
    if not path.exists():
        print("No independent studies registered.")
        return
    db = sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    studies = db.execute("""SELECT id,datetime(first,'unixepoch'),datetime(until,'unixepoch'),
                         count(start),count(winner) FROM studies LEFT JOIN observations USING(id)
                         GROUP BY id ORDER BY first DESC""").fetchall()
    print(len(studies),"scheduled data collections. UTC start, end, observations, resolved")
    for row in studies:
        print(ascii(row[0]), *row[1:])


if __name__=="__main__":
    action = sys.argv[1]
    if action=="usage":
        path = RECORDS/"usage.jsonl"
        if path.exists():
            for line in path.read_text().splitlines()[-20:]:
                print(line)
        else:
            print("No token counts yet")
    elif action=="jobs":
        for kind in ("jobs","followups"):
            print(kind)
            for p in sorted((LAB/kind).glob("*.json")):
                print(ascii(p.stem))
    elif action=="latest":
        show(max(RECORDS.glob("*.md"),default=None))
    elif action=="findings":
        show(LAB/"DISCOVERIES.md")
    elif action=="download":
        download()
    elif action=="experiments":
        experiments()
