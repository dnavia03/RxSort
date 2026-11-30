"""RxSort physical AI validation. Place in RxSort/ai_interface/ and run as a module."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import time
from datetime import datetime, timezone
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent
LABELS = ["Acetaminophen Guaifenesin", "Advil",
          "Benadryl Allergy Ultratab Diphenhydramine", "Fexofenadine Hydrochloride",
          "Labetalol Hydrochloride", "Nothing"]
EMPTY = "Nothing"
FILES = {
    "custom": {v: f"rxsort-pill-identification-({v})-(custom-ml)-linux-aarch64-v1-impulse-#1.eim" for v in ('top', 'bottom')},
    "original": {v: f"rxsort-pill-identification-({v})-linux-aarch64-v{n}-impulse-#1.eim" for v, n in [('top', 25), ('bottom', 18)]},
}
VIEWS = ('top', 'bottom')


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def dump(path, data):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False,
                   allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def choose_truth(previous=None):
    while True:
        print('\nActual pill (use packaging/known test specimen, not AI):')
        for i, name in enumerate(LABELS, 1):
            print(f'  {i}. {name}')
        print('  7. Unsupported / other pill     Q. Finish session')
        val = input(
            f'Actual pill number{" [ENTER repeats previous]" if previous else ""}: ').strip().lower()
        if val == 'q':
            return None
        if not val and previous:
            return dict(previous)
        if val in [str(i) for i in range(1, 7)]:
            label = LABELS[int(val)-1]
            return {'label': label, 'kind': 'empty' if label == EMPTY else 'supported'}
        if val == '7':
            name = input(
                'Known unsupported pill name / specimen code: ').strip()
            if name:
                return {'label': name, 'kind': 'unsupported'}
        print('Please select a listed option.')


def verify_truth(truth):
    while True:
        val = input(
            f"\nManually verify actual specimen: {truth['label']}. ENTER/Y = confirm, C = correct actual pill, U = unverified: ").strip().lower()
        if val in ('', 'y', 'yes'):
            return dict(truth), True
        if val == 'u':
            return dict(truth), False
        if val == 'c':
            corrected = choose_truth()
            if corrected is not None:
                truth = corrected
        else:
            print('Use ENTER, Y, C or U.')


def classify(image_path, model_path, debug_path, cv2, runner_cls):
    """Same SDK image pipeline as edge_impulse_interface.identify_pill, with full scores."""
    runner = None
    t0 = time.perf_counter()
    out = {'status': 'error', 'model': model_path.name}
    try:
        runner = runner_cls(str(model_path))
        info = runner.init()
        out['model_load_ms'] = round((time.perf_counter()-t0)*1000, 3)
        params = info.get('model_parameters', {})
        out['model_labels'] = list(params.get('labels', []))
        if not out['model_labels']:
            raise RuntimeError('Model did not report class labels')
        img = cv2.imread(str(image_path))
        if img is None:
            raise RuntimeError(f'Cannot read {image_path}')
        t1 = time.perf_counter()
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        features, cropped = runner.get_features_from_image(rgb)
        out['preprocess_ms'] = round((time.perf_counter()-t1)*1000, 3)
        if not cv2.imwrite(str(debug_path), cv2.cvtColor(cropped, cv2.COLOR_RGB2BGR)):
            raise RuntimeError('Failed to write SDK input image')
        t2 = time.perf_counter()
        result = runner.classify(features)
        out['classify_wall_ms'] = round((time.perf_counter()-t2)*1000, 3)
        scores = {str(k): float(v)
                  for k, v in result['result']['classification'].items()}
        if not scores or any(not math.isfinite(v) or not 0 <= v <= 1 for v in scores.values()):
            raise RuntimeError('Invalid classification scores')
        raw = max(scores, key=scores.get)
        out.update(status='ok', label=raw.strip(), raw_label=raw, confidence=scores[raw],
                   scores=scores, sdk_timing=result.get('timing', {}),
                   sdk_image_size=list(cropped.shape[:2][::-1]))
    except Exception as e:
        out['error'] = f'{type(e).__name__}: {e}'
    finally:
        if runner is not None:
            try:
                runner.stop()
            except Exception as e:
                out['cleanup_error'] = str(e)
    return out


def decision(top, bottom, threshold):
    """Test-only conservative fusion; never calls motors."""
    if any(r.get('status') != 'ok' for r in (top, bottom)):
        return {'action': 'ERROR', 'reason': 'Inference failed'}
    if top['label'] != bottom['label']:
        return {'action': 'REJECT', 'reason': 'Camera disagreement'}
    if min(top['confidence'], bottom['confidence']) < threshold:
        return {'action': 'REJECT', 'reason': 'Confidence below threshold'}
    label = top['label']
    if label == EMPTY:
        return {'action': 'EMPTY', 'label': label}
    if label not in LABELS:
        return {'action': 'REJECT', 'reason': 'Outside supported test labels'}
    return {'action': 'SORT', 'label': label, 'confidence': (top['confidence']+bottom['confidence'])/2}


def assess(pair, truth, verified):
    if not verified:
        return {'top_correct': None, 'bottom_correct': None, 'outcome': 'UNVERIFIED'}
    ret = {}
    for view in VIEWS:
        p = pair[view]
        ret[view+'_correct'] = (p['label'] == truth['label'] and truth['kind']
                                != 'unsupported') if p.get('status') == 'ok' else None
    d = pair['decision']
    a = d['action']
    kind = truth['kind']
    if a == 'ERROR':
        outcome = 'ERROR'
    elif a == 'SORT':
        outcome = 'CORRECT_SORT' if kind == 'supported' and d[
            'label'] == truth['label'] else 'FALSE_ACCEPT'
    elif a == 'EMPTY':
        outcome = 'CORRECT_EMPTY' if kind == 'empty' else 'FALSE_EMPTY'
    else:
        outcome = 'CORRECT_REJECT' if kind == 'unsupported' else (
            'EMPTY_REJECTED' if kind == 'empty' else 'KNOWN_REJECTED')
    ret['outcome'] = outcome
    return ret


FIELDS = ['trial_id', 'timestamp_utc', 'actual_label', 'actual_kind', 'verified', 'specimen_id', 'notes', 'model_pair', 'top_model', 'bottom_model', 'top_label', 'top_confidence', 'top_correct', 'bottom_label', 'bottom_confidence', 'bottom_correct',
          'decision', 'decision_label', 'decision_reason', 'outcome', 'top_classify_ms', 'bottom_classify_ms', 'top_sdk_timing', 'bottom_sdk_timing', 'top_scores', 'bottom_scores', 'capture_ms', 'top_image', 'bottom_image', 'top_error', 'bottom_error']


def rows(trials):
    for t in trials:
        for name, pair in t['pairs'].items():
            a = pair['assessment']
            d = pair['decision']
            row = dict(trial_id=t['id'], timestamp_utc=t['timestamp_utc'], actual_label=t['truth']['label'], actual_kind=t['truth']['kind'], verified=t['verified'], specimen_id=t['specimen_id'],
                       notes=t['notes'], model_pair=name, decision=d['action'], decision_label=d.get('label', ''), decision_reason=d.get('reason', ''), outcome=a['outcome'], capture_ms=t.get('capture_ms'))
            for v in VIEWS:
                r = pair[v]
                row.update({v+'_model': r.get('model'), v+'_label': r.get('label'), v+'_confidence': r.get('confidence'), v+'_correct': a[v+'_correct'], v+'_classify_ms': r.get(
                    'classify_wall_ms'), v+'_sdk_timing': json.dumps(r.get('sdk_timing', {})), v+'_scores': json.dumps(r.get('scores', {})), v+'_image': t['images'].get(v+'_cropped'), v+'_error': r.get('error', '')})
            yield row


def export_tables(folder, trials):
    tmp = folder/'results.csv.tmp'
    rr = list(rows(trials))
    with tmp.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rr)
    tmp.replace(folder/'results.csv')
    summary = {}
    for r in rr:
        s = summary.setdefault(r['model_pair'], {'verified_trials': 0, 'unverified_trials': 0, 'outcomes': {}, 'per_actual_label': {
        }, 'top': {'correct': 0, 'incorrect': 0, 'errors': 0}, 'bottom': {'correct': 0, 'incorrect': 0, 'errors': 0}})
        if not r['verified']:
            s['unverified_trials'] += 1
            continue
        s['verified_trials'] += 1
        for counts in (s['outcomes'], s['per_actual_label'].setdefault(r['actual_label'], {})):
            counts[r['outcome']] = counts.get(r['outcome'], 0)+1
        for v in VIEWS:
            key = 'correct' if r[v+'_correct'] is True else 'incorrect' if r[v +
                                                                             '_correct'] is False else 'errors'
            s[v][key] += 1
    dump(folder/'summary.json', summary)
    return summary


def capture(test, top, bottom, trial_dir):
    """Reuse the existing capture function, but redirect its four output paths."""
    names = {'TOP_IMAGE': 'top_raw.jpg', 'BOTTOM_IMAGE': 'bottom_raw.jpg',
             'TOP_CROPPED_IMAGE': 'top_cropped.jpg', 'BOTTOM_CROPPED_IMAGE': 'bottom_cropped.jpg'}
    old = {k: getattr(test, k) for k in names}
    try:
        for k, v in names.items():
            setattr(test, k, str(trial_dir/v))
        test.capture_both(top, bottom)
    finally:
        for k, v in old.items():
            setattr(test, k, v)
        test.lights_off()
    return {p.stem: p for p in (trial_dir/v for v in names.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--mode', choices=['custom', 'original', 'both'], default='custom')
    parser.add_argument('--threshold', type=float, default=None,
                        help='Default: current dual_camera_test threshold')
    parser.add_argument('--swap-cameras', action='store_true',
                        help='Only use if physical views are confirmed reversed')
    for mode in FILES:
        for view in VIEWS:
            parser.add_argument(
                f'--{mode}-{view}', type=Path, default=ROOT/'models'/FILES[mode][view])
    args = parser.parse_args()
    modes = ['original', 'custom'] if args.mode == 'both' else [args.mode]
    paths = {m: {v: getattr(args, m+'_'+v).expanduser().resolve()
                 for v in VIEWS} for m in modes}
    for pair in paths.values():
        for path in pair.values():
            if not path.is_file() or not os.access(path, os.X_OK):
                parser.error(
                    f'Model missing or not executable: {path}. Copy model into models/ and chmod +x.')
    import cv2
    from edge_impulse_linux.image import ImageImpulseRunner
    from ai_interface import dual_camera_test as test
    from vision import crop_settings
    from hardware import lighting
    threshold = test.CONFIDENCE_THRESHOLD if args.threshold is None else args.threshold
    if not 0 <= threshold <= 1:
        parser.error('Threshold must be 0 to 1')
    ids = {'top': test.TOP_CAMERA_ID, 'bottom': test.BOTTOM_CAMERA_ID}
    if args.swap_cameras:
        ids = {'top': ids['bottom'], 'bottom': ids['top']}
    if ids['top'] == ids['bottom']:
        parser.error('Camera IDs must be different')
    print('\nRxSort physical AI test | NO MOTOR COMMANDS')
    print('Close the RxSort UI and disable motor power before testing.')
    print(
        f"Camera IDs: {ids}; focus: top {test.TOP_FOCUS}, bottom {test.BOTTOM_FOCUS}")
    print('Confirm physical TOP/BOTTOM mapping against your working test script. Capture and dataset scripts in the uploaded repository disagree.')
    for m, pair in paths.items():
        print(m, {v: p.name for v, p in pair.items()})
    if input('Type YES to confirm camera mapping and safe setup: ').strip().upper() != 'YES':
        return
    folder = ROOT/'physical_test_results' / \
        datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    folder.mkdir(parents=True)
    metadata = {'schema_version': 1, 'started_utc': now(), 'mode': args.mode, 'threshold': threshold, 'camera_ids': ids, 'focus': {'top': test.TOP_FOCUS, 'bottom': test.BOTTOM_FOCUS}, 'lighting_delay_s': test.LIGHT_STABILIZATION_DELAY, 'lighting': {k: getattr(lighting, k, None) for k in ['SCAN_COLOR', 'TOP_BRIGHTNESS', 'BOTTOM_BRIGHTNESS']}, 'crop_settings': {k: getattr(crop_settings, k, None) for k in ['TOP_CROP_X', 'TOP_CROP_Y', 'TOP_CROP_WIDTH', 'TOP_CROP_HEIGHT', 'BOTTOM_CROP_X', 'BOTTOM_CROP_Y', 'BOTTOM_CROP_WIDTH', 'BOTTOM_CROP_HEIGHT']}, 'source_hashes': {
        Path(mod.__file__).name: sha(mod.__file__) for mod in (test, crop_settings, lighting)}, 'models': {m: {v: {'filename': p.name, 'sha256': sha(p)} for v, p in pair.items()} for m, pair in paths.items()}, 'fusion': 'Test-only: same supported label and both scores >= threshold; empty also requires both scores >= threshold. No movement.', 'confidence_units': '0 to 1', 'sdk_timing_units': 'ms as reported by SDK'}
    dump(folder/'session.json', metadata)
    trials = []
    cameras = {}
    previous = None
    try:
        for v in VIEWS:
            cameras[v] = test.setup_camera(
                ids[v], getattr(test, v.upper()+'_FOCUS'))
        while True:
            truth = choose_truth(previous)
            if truth is None:
                break
            print(
                f"Place {truth['label']} in chamber (or leave empty). Reposition between trials.")
            ready = input('ENTER to scan, Q to finish: ').strip().lower()
            if ready == 'q':
                break
            if ready:
                continue
            tid = f'{len(trials)+1:04d}'
            td = folder/'images'/tid
            td.mkdir(parents=True)
            t = {'id': tid, 'timestamp_utc': now(), 'truth_initial': dict(truth), 'truth': dict(
                truth), 'verified': False, 'specimen_id': '', 'notes': '', 'images': {}, 'pairs': {}}
            start = time.perf_counter()
            capture_error = None
            try:
                pics = capture(test, cameras['top'], cameras['bottom'], td)
                t['images'] = {k: str(p.relative_to(folder))
                               for k, p in pics.items()}
            except Exception as e:
                capture_error = f'{type(e).__name__}: {e}'
                t['capture_error'] = capture_error
                t['images'] = {p.stem: str(p.relative_to(folder))
                               for p in td.glob('*.jpg')}
            t['capture_ms'] = round((time.perf_counter()-start)*1000, 3)
            # Alternate pair order to reduce systematic thermal/warm-up bias.
            order = modes if len(trials) % 2 == 0 else list(reversed(modes))
            t['model_order'] = order
            for m in order:
                pair = {}
                for v in VIEWS:
                    print(f'\n{m.upper()} / {v.upper()}')
                    if capture_error:
                        r = {'status': 'error', 'error': capture_error,
                             'model': paths[m][v].name}
                    else:
                        dbg = td/f'{m}_{v}_sdk.jpg'
                        r = classify(pics[v+'_cropped'], paths[m]
                                     [v], dbg, cv2, ImageImpulseRunner)
                        if dbg.exists():
                            r['sdk_image'] = str(dbg.relative_to(folder))
                    pair[v] = r
                    if r['status'] == 'ok':
                        print(f"{r['label']} ({r['confidence']:.2%})")
                    else:
                        print('ERROR:', r.get('error'))
                pair['decision'] = decision(
                    pair['top'], pair['bottom'], threshold)
                t['pairs'][m] = pair
                print('Simulated decision:', pair['decision'])
            # Journal inference results even if operator interrupts before verification.
            for p in t['pairs'].values():
                p['assessment'] = assess(p, t['truth'], False)
            dump(td/'trial.json', t)
            try:
                t['truth'], t['verified'] = verify_truth(truth)
                t['specimen_id'] = input(
                    'Specimen ID (optional, ENTER to skip): ').strip()
                t['notes'] = input(
                    'Notes / orientation (optional, ENTER to skip): ').strip()
            finally:
                for m, p in t['pairs'].items():
                    p['assessment'] = assess(p, t['truth'], t['verified'])
                    print(m, p['assessment'])
                dump(td/'trial.json', t)
                with (folder/'trials.jsonl').open('a', encoding='utf-8') as f:
                    f.write(json.dumps(
                        t, ensure_ascii=False, allow_nan=False)+'\n')
                    f.flush()
                    os.fsync(f.fileno())
                trials.append(t)
                export_tables(folder, trials)
            previous = t['truth'] if t['verified'] else truth
            print(f'Saved trial {tid} to {folder}')
            if capture_error:
                print(
                    'Capture failed; ending session to avoid reusing invalid camera state.')
                break
    except (KeyboardInterrupt, EOFError):
        print('\nSession interrupted; completed trials remain saved.')
    finally:
        try:
            test.lights_off()
        except Exception as e:
            print('Lighting cleanup:', e)
        for camera in cameras.values():
            for method in ('stop', 'close'):
                try:
                    getattr(camera, method)()
                except Exception as e:
                    print('Camera cleanup:', e)
        export_tables(folder, trials)
        metadata['ended_utc'] = now()
        metadata['completed_trial_records'] = len(trials)
        dump(folder/'session.json', metadata)
        archive = shutil.make_archive(str(folder), 'zip', root_dir=folder)
        print('\nSession complete. Upload this ZIP to ChatGPT:', archive)
        print('CSV only:', folder/'results.csv')
        print('Summary:', folder/'summary.json')


if __name__ == '__main__':
    main()
