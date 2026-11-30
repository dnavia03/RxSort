"""Export latest comparison (or explicit session) in trial-preserving ZIP parts."""
import argparse
from pathlib import Path
import zipfile
from config import ROOT

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--session", type=Path)
    p.add_argument("--max-mb", type=int, default=20)
    a = p.parse_args()
    if a.max_mb < 1:
        p.error("--max-mb must be positive")
    base = ROOT / "runtime" / "ai_comparison"
    candidates = sorted(x for x in base.glob("*") if (x / "results.csv").is_file())
    session = a.session or (candidates[-1] if candidates else None)
    if session is None or not (session / "images").is_dir():
        p.error("No session images found")
    logs = sorted(x for x in session.iterdir() if x.is_file() and x.suffix in (".csv",".json",".jsonl"))
    limit = a.max_mb * 1_000_000
    fixed = sum(x.stat().st_size + 1024 for x in logs) + 65536
    batches, current, size = [], [], fixed
    for trial in sorted((session / "images").iterdir()):
        fs = sorted(x for x in trial.rglob("*") if x.is_file())
        cost = sum(x.stat().st_size + 1024 for x in fs)
        if fixed + cost > limit:
            p.error("One trial exceeds limit; increase --max-mb")
        if current and size + cost > limit:
            batches.append(current)
            current, size = [], fixed
        current.extend(fs)
        size += cost
    if current:
        batches.append(current)
    dest = ROOT / "exports" / session.name
    dest.mkdir(parents=True, exist_ok=True)
    for i, batch in enumerate(batches,1):
        out = dest / f"RxSort_{session.name}_part{i:02d}_of{len(batches):02d}.zip"
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
            for f in logs + batch:
                z.write(f, f.relative_to(session))
        with zipfile.ZipFile(out) as z:
            if z.testzip() is not None or out.stat().st_size > limit:
                raise RuntimeError(f"Invalid export {out}")
        print(out)

if __name__ == "__main__":
    main()
