#!/usr/bin/env python3
"""RxSort image diagnostic exporter. Place in RxSort/ai_interface/.

Default: export the latest physical_ai_test session, without opening cameras.
--capture: run the existing four-model physical test first, then export it.
Original image bytes are preserved; no model, crop or lighting changes are made.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / 'physical_test_results'
LOGS = ('session.json', 'results.csv', 'summary.json', 'trials.jsonl')
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff'}


def stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')


def sessions(results):
    if not results.is_dir():
        return []
    return sorted((p for p in results.iterdir() if p.is_dir() and
                   (p / 'session.json').is_file() and (p / 'images').is_dir()),
                  key=lambda p: p.name)


def trial_index(session):
    """Read the actual verified labels from the existing test records."""
    index = {}
    journal = session / 'trials.jsonl'
    if journal.is_file():
        for n, line in enumerate(journal.read_text(encoding='utf-8').splitlines(), 1):
            if not line.strip():
                continue
            try:
                t = json.loads(line)
                index[str(t['id']).zfill(4)] = {
                    'actual_label': t.get('truth', {}).get('label', 'unknown'),
                    'actual_kind': t.get('truth', {}).get('kind'),
                    'verified': t.get('verified'), 'notes': t.get('notes', ''),
                    'outcomes': {m: p.get('assessment', {}).get('outcome')
                                 for m, p in t.get('pairs', {}).items()},
                }
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                print(f'Warning: skipping unreadable journal line {n}: {exc}')
    # CSV fallback for older or partially saved sessions.
    if (session / 'results.csv').is_file():
        with (session / 'results.csv').open(newline='', encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                if not r.get('trial_id'):
                    continue
                tid = r['trial_id'].zfill(4)
                if tid not in index:
                    index[tid] = {'actual_label': r.get('actual_label', 'unknown'),
                                  'actual_kind': r.get('actual_kind'),
                                  'verified': r.get('verified', '').lower() == 'true',
                                  'notes': r.get('notes', ''), 'outcomes': {}}
                if r.get('model_pair'):
                    index[tid]['outcomes'].setdefault(
                        r['model_pair'], r.get('outcome'))
    return index


def discover(session, index):
    groups = []
    for folder in sorted((session / 'images').iterdir(), key=lambda p: p.name):
        if not folder.is_dir() or folder.is_symlink():
            continue
        files = [p for p in sorted(folder.rglob('*')) if p.is_file() and not p.is_symlink()
                 and (p.suffix.lower() in IMAGE_EXTS or p.name == 'trial.json')]
        if not any(p.suffix.lower() in IMAGE_EXTS for p in files):
            continue
        tid = folder.name
        metadata = index.get(tid, {})
        # Recover metadata for an interrupted scan if its per-trial record exists.
        if not metadata and (folder / 'trial.json').is_file():
            try:
                t = json.loads(
                    (folder / 'trial.json').read_text(encoding='utf-8'))
                metadata = {'actual_label': t.get('truth', {}).get('label', 'unknown'),
                            'actual_kind': t.get('truth', {}).get('kind'),
                            'verified': t.get('verified'), 'notes': t.get('notes', '')}
            except (ValueError, OSError, AttributeError):
                pass
        groups.append({'id': tid, 'files': files, 'metadata': metadata})
    return groups


def select(groups, per_class=None, trial_ids=None):
    if trial_ids:
        ids = {str(t).zfill(4) for t in trial_ids}
        missing = ids - {g['id'] for g in groups}
        if missing:
            raise ValueError('No saved images for trial(s): ' +
                             ', '.join(sorted(missing)))
        return [g for g in groups if g['id'] in ids]
    if per_class is None:
        return groups
    by_label = defaultdict(list)
    for g in groups:
        by_label[g['metadata'].get('actual_label', 'unknown')].append(g)
    picked = []
    for label, items in by_label.items():
        # Deterministic spread across the session, not based on AI confidence.
        n = min(per_class, len(items))
        positions = [len(items)//2] if n == 1 else [round(i *
                                                          (len(items)-1)/(n-1)) for i in range(n)]
        picked.extend(items[i] for i in positions)
    return sorted(picked, key=lambda g: g['id'])


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def partition(groups, logs, limit):
    # ZIP_STORED preserves source bytes and makes size predictable. Reserve
    # generous space for the manifest and central directory.
    fixed = sum(p.stat().st_size + 512 for p in logs) + 65536
    parts, current, size = [], [], fixed
    for g in groups:
        cost = sum(p.stat().st_size + 1024 for p in g['files']) + 4096
        if fixed + cost > limit:
            raise ValueError(
                f"Trial {g['id']} plus logs exceeds size target; use a larger --max-mb.")
        if current and size + cost > limit:
            parts.append(current)
            current, size = [], fixed
        current.append(g)
        size += cost
    if current:
        parts.append(current)
    return parts


def export(session, output_root, per_class=None, trial_ids=None, max_mb=20):
    index = trial_index(session)
    groups = discover(session, index)
    chosen = select(groups, per_class, trial_ids)
    if not chosen:
        raise ValueError(
            'No saved trial images found. Run physical_ai_test first.')
    logs = [session / name for name in LOGS if (session / name).is_file()]
    for name in LOGS:
        if not (session / name).is_file():
            print('Warning: missing', name)
    limit = int(max_mb * 1_000_000)
    parts = partition(chosen, logs, limit)
    output = output_root / (session.name + '_images_' + stamp())
    output.mkdir(parents=True, exist_ok=False)
    print(
        f'Exporting {len(chosen)}/{len(groups)} trials into {len(parts)} ZIP file(s).')
    result = []
    for i, part in enumerate(parts, 1):
        target = output / \
            f'RxSort_{session.name}_part{i:02d}_of{len(parts):02d}.zip'
        temp = target.with_suffix('.zip.tmp')
        manifest = {'format_version': 1, 'session': session.name, 'exported_utc': stamp(),
                    'part': i, 'parts_total': len(parts), 'selection': 'explicit trials' if trial_ids else
                    f'up to {per_class} per class' if per_class else 'all saved trials',
                    'session_image_trials': len(groups), 'selected_trials_total': len(chosen),
                    'logs_scope': 'Full original session; image files are limited to the trials in this part.',
                    'images_preserved_byte_for_byte': True, 'trials': []}
        try:
            with zipfile.ZipFile(temp, 'w', compression=zipfile.ZIP_STORED) as z:
                for p in logs:
                    z.write(p, p.name)
                for g in part:
                    record = {'trial_id': g['id'], **
                              g['metadata'], 'files': []}
                    for p in g['files']:
                        rel = p.relative_to(session).as_posix()
                        z.write(p, rel)
                        record['files'].append(
                            {'path': rel, 'bytes': p.stat().st_size, 'sha256': sha256(p)})
                    # Missing stages stay visible instead of silently substituting images.
                    names = {p.name for p in g['files']}
                    expected = ['top_raw.jpg', 'bottom_raw.jpg',
                                'top_cropped.jpg', 'bottom_cropped.jpg']
                    record['missing_raw_or_crop'] = [
                        n for n in expected if n not in names]
                    record['sdk_images_present'] = sorted(
                        n for n in names if '_sdk.' in n)
                    manifest['trials'].append(record)
                z.writestr('image_manifest.json', json.dumps(
                    manifest, indent=2, ensure_ascii=False))
            if temp.stat().st_size > limit:
                raise ValueError(
                    'ZIP exceeded size target; rerun with larger --max-mb.')
            with zipfile.ZipFile(temp) as z:
                if z.testzip() is not None:
                    raise IOError('ZIP integrity check failed.')
            temp.replace(target)
        finally:
            if temp.exists():
                temp.unlink()
        result.append(target)
        print(f'  {target.name} ({target.stat().st_size/1_000_000:.2f} MB)')
    print('\nUpload the ZIP file(s) in this folder to ChatGPT:')
    print(output)
    return result


def run_test(results, swap=False):
    script = ROOT / 'ai_interface' / 'physical_ai_test.py'
    if not script.is_file():
        raise ValueError(f'Existing testing program not found: {script}')
    before = {p.resolve() for p in sessions(results)}
    cmd = [sys.executable, '-m', 'ai_interface.physical_ai_test', '--mode', 'both',
           '--original-top', str(ROOT / 'models' /
                                 'rxsort-pill-identification-(top)-linux-aarch64-v26-impulse-#1.eim'),
           '--original-bottom', str(ROOT / 'models' / 'rxsort-pill-identification-(bottom)-linux-aarch64-v19-impulse-#1.eim')]
    if swap:
        cmd.append('--swap-cameras')
    print('Starting existing physical test. Close the RxSort UI and disable motor power.\n', flush=True)
    try:
        code = subprocess.call(cmd, cwd=ROOT)
    except KeyboardInterrupt:
        code = 130
    if code:
        print(f'Test exited with status {code}; checking for saved images.')
    new = [p for p in sessions(results) if p.resolve() not in before]
    if not new:
        raise ValueError(
            'No new session was created; no older session will be exported by mistake.')
    return new[-1]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--capture', action='store_true',
                      help='Run existing comparison test, then export new session')
    mode.add_argument('--list', action='store_true',
                      help='List saved sessions and exit')
    mode.add_argument(
        '--session', help='Export a specific session directory name instead of the latest')
    ap.add_argument('--swap-cameras', action='store_true',
                    help='Pass through to physical test only if verified necessary')
    sel = ap.add_mutually_exclusive_group()
    sel.add_argument('--per-class', type=int,
                     help='Export up to this many evenly spaced trials per known class')
    sel.add_argument('--trials', nargs='+',
                     help='Export selected trial IDs, e.g. 1 5 22')
    ap.add_argument('--max-mb', type=float, default=20,
                    help='Maximum ZIP size in decimal MB (default 20)')
    args = ap.parse_args()
    if args.per_class is not None and args.per_class < 1:
        ap.error('--per-class must be positive')
    if not 1 <= args.max_mb <= 1000:
        ap.error('--max-mb must be between 1 and 1000')
    if args.swap_cameras and not args.capture:
        ap.error('--swap-cameras requires --capture')
    try:
        available = sessions(RESULTS)
        if args.list:
            for p in available:
                print(
                    p.name, f'({len(discover(p, trial_index(p)))} image trials)')
            if not available:
                print('No saved sessions found.')
            return 0
        if args.capture:
            session = run_test(RESULTS, args.swap_cameras)
        elif args.session:
            session = next(
                (p for p in available if p.name == args.session), None)
            if session is None:
                raise ValueError(
                    'Session not found. Run with --list to see available sessions.')
        elif available:
            session = available[-1]
        else:
            raise ValueError(
                'No saved sessions. Run with --capture or use your existing physical test program first.')
        print('Selected session:', session)
        export(session, RESULTS / 'image_exports',
               args.per_class, args.trials, args.max_mb)
        return 0
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
