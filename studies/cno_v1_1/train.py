"""Reconstruct four selected C/N0 models from one conditional CW training record."""
import argparse
import hashlib
import json
import pickle
import platform
from pathlib import Path
from statistics import mean, pstdev
import sys
import numpy as np
import sklearn
from sklearn.tree import DecisionTreeClassifier
from sklearn.neighbors import KNeighborsClassifier
from sklearn.svm import SVC
from sklearn.ensemble import RandomForestClassifier

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE / 'src'))
sys.path.insert(0, str(HERE / 'decoder'))
from pipeline import Pipeline, FIELDS


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', required=True, type=Path)
    args = p.parse_args()
    params = json.loads((HERE / 'config/model_parameters.json').read_text())
    env = dict(python=platform.python_version(), sklearn=sklearn.__version__, numpy=np.__version__)
    if env != params['environment']:
        raise ValueError('Reconstruction requires archived environment: ' + str(params['environment']))
    out = args.workspace / 'models'
    if out.exists():
        raise FileExistsError('Refuse to replace fitted models')
    rec = next(r for r in json.loads((args.workspace/'input_manifest.json').read_text())['records']
               if r['model_role'] == 'TRAIN')
    frames = args.workspace / 'inputs' / rec['file']
    if hashlib.sha256(frames.read_bytes()).hexdigest() != rec['sha256']:
        raise ValueError('Changed training frames')
    # Pipeline.feature preparation is model independent. No fitted encoder is needed here.
    pipe = Pipeline.__new__(Pipeline)
    from collections import defaultdict
    pipe.origin = pipe.previous = pipe.previous_tow = pipe.baseline = None
    pipe.rollovers = 0
    pipe.samples = defaultdict(list)
    rows, labels = [], []
    for line in frames.read_text().splitlines():
        f = json.loads(line)
        row = pipe.features(pipe.decode(bytes.fromhex(f['raw_hex']), f['format']))
        t = row['elapsed_s']
        label = 0 if 30 < t < 150.758 else 1 if 210.758 <= t < 749.893 else None
        if label is None:
            continue
        if any(row[k] is None for k in FIELDS):
            raise ValueError('Unexpected missingness in declared training windows')
        rows.append(row)
        labels.append(label)
    if (len(rows), labels.count(0), labels.count(1)) != (659, 120, 539):
        raise ValueError('Changed training cohort')
    stats = {}
    for k in FIELDS:
        values = [r[k] for r in rows]
        sd = pstdev(values)
        stats[k] = dict(center=mean(values), scale=sd or 1.0, constant=sd == 0, finite_rows=len(values))
    encoder = dict(fields=list(FIELDS), stats=stats,
                   masks=['is_mean_cno_missing', 'is_paired_missing'],
                   mask_patterns_seen=[[0, 0]], mask_standardization=False,
                   null_placeholder_after_scaling=0, fit_rows=len(rows))
    X = np.asarray([[(r[k]-stats[k]['center'])/stats[k]['scale'] for k in FIELDS]+[0, 0] for r in rows])
    estimators = dict(DT=DecisionTreeClassifier, KNN=KNeighborsClassifier,
                      SVM=SVC, RF=RandomForestClassifier)
    expected = {r['candidate']: r for r in json.loads((BASE/'results/cno_v1_1/model_complexity.json').read_text())}
    artifacts, registry = {}, []
    for short, kw in params['estimator_parameters'].items():
        alg = short.split('_')[1]
        model = estimators[alg](**kw).fit(X, np.asarray(labels))
        cid = 'NO_ABSOLUTE_COUNT__' + short
        data = pickle.dumps(model, protocol=5)
        sha = hashlib.sha256(data).hexdigest()
        if sha != expected[short]['sha256']:
            raise ValueError('Model hash mismatch; do not substitute new weights: ' + short)
        artifacts[cid+'.pkl'] = data
        registry.append(dict(candidate_id=cid, algorithm=alg, model_sha256=sha,
                             threshold=0 if alg == 'SVM' else .5))
    out.mkdir()
    for name, data in artifacts.items():
        (out/name).write_bytes(data)
    (out/'NO_ABSOLUTE_COUNT.encoder.json').write_text(json.dumps(encoder, indent=2))
    (out/'registry.json').write_text(json.dumps(registry, indent=2))
    # Freeze relocated code, models and prepared streams before any replay.
    files = {('run/'+str(f.relative_to(args.workspace))): hashlib.sha256(f.read_bytes()).hexdigest()
             for d in (args.workspace/'inputs', out) for f in d.iterdir() if f.is_file()}
    for f in [*HERE.glob('*.py'), *HERE.glob('compose*.yaml'),
              *HERE.glob('config/*.json'), *HERE.glob('decoder/*.py'), BASE/'src/gnss_jamming/core.py']:
        files['repo/'+str(f.relative_to(BASE))] = hashlib.sha256(f.read_bytes()).hexdigest()
    files['run/input_manifest.json'] = hashlib.sha256((args.workspace/'input_manifest.json').read_bytes()).hexdigest()
    (args.workspace/'local_freeze.json').write_text(json.dumps(dict(files=files, environment=env), indent=2))
    print('Four model hashes reproduced; private workspace frozen for a new replay')


if __name__ == '__main__':
    main()
