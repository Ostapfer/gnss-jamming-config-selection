"""Causal F1 preparation. No fitting, labels, detector decisions or imputation."""
from collections import Counter, defaultdict
import math
from statistics import mean, median

F1 = ('cn0_mean_dbhz', 'cn0_matched_drop_db', 'cn0_drop_fraction', 'n_valid_signals')
DEFAULTS = {'calibration_seconds': 30, 'min_observations_per_signal': 25,
            'tau_cn0_db': 5.0, 'max_allowed_gap_s': 1.5}


def valid_signals(epoch):
    """Respect decoder policy, retain distinction between presence and validity."""
    found = {}
    seen = set()
    for signal in epoch['signals']:
        key = signal['signal_key']
        if key in seen:
            raise ValueError('Duplicate signal identity in epoch: ' + key)
        seen.add(key)
        cno = signal.get('cn0_dbhz')
        if signal.get('cn0_available', signal.get('measurement_valid')) and cno is not None:
            if not math.isfinite(cno) or cno <= 0:
                raise ValueError('Decoder marked invalid/nonpositive CNO valid')
            found[key] = float(cno)
    return found


def prepare(epochs, *, clean_status='UNVERIFIED', mode='strict', config=None):
    """Return (feature rows, reference manifest) preserving all received epochs.

    Strict mode exposes calibrated features only with DOCUMENTED_CLEAN input.
    Preview uses an unverified prefix reference, never scientific admission.
    Missing message cycles are not fabricated; gaps remain explicit.
    Per-signal medians freeze before the first post-prefix epoch is evaluated.
    """
    cfg = dict(DEFAULTS)
    cfg.update(config or {})
    if mode not in ('strict', 'diagnostic_preview'):
        raise ValueError('Unknown preparation mode')
    if clean_status not in ('DOCUMENTED_CLEAN', 'UNVERIFIED', 'KNOWN_CONTAMINATED'):
        raise ValueError('Unknown clean-prefix status')
    if cfg['calibration_seconds'] <= 0 or cfg['min_observations_per_signal'] < 1:
        raise ValueError('Invalid calibration policy')
    if not math.isfinite(cfg['tau_cn0_db']) or cfg['tau_cn0_db'] <= 0:
        raise ValueError('Invalid drop threshold')
    if cfg['max_allowed_gap_s'] <= 0:
        raise ValueError('Invalid maximum gap')
    if not epochs:
        return [], {'status': 'EMPTY_INPUT', 'config': cfg}
    start = epochs[0]['timestamp_ns']
    previous = None
    samples = defaultdict(list)
    baseline = None
    rows = []
    statuses = Counter()
    for e in epochs:
        t = e['timestamp_ns']
        if not isinstance(t, int):
            raise ValueError('Exact integer-nanosecond receiver timestamp required')
        if previous is not None and t <= previous:
            raise ValueError('Duplicate or regressed receiver epoch; no silent sorting')
        elapsed_ns = t - start
        dt = None if previous is None else (t - previous) / 1e9
        previous = t
        complete = e.get('epoch_complete', True)
        signals = valid_signals(e) if complete else {}
        in_calibration = elapsed_ns <= round(cfg['calibration_seconds'] * 1e9)
        if in_calibration:
            for key, cno in signals.items():
                samples[key].append(cno)
        elif baseline is None:
            baseline = {k: median(v) for k, v in samples.items()
                        if len(v) >= cfg['min_observations_per_signal']}
        row = {'recording_id': e.get('recording_id'), 'dataset_id': e.get('dataset_id'),
               'time_system': e.get('time_system'),
               'epoch_id': e['epoch_id'], 'timestamp_ns': t,
               'elapsed_s': elapsed_ns / 1e9,
               'raw_byte_offset': e.get('raw_byte_offset'),
               'ready_byte_offset': e.get('ready_byte_offset'),
               'mode': mode, 'clean_prefix_status': clean_status,
               'evaluation_admitted': False,
               'epoch_received': True, 'epoch_complete': complete,
               'gap_before_s': dt,
               'gap_exceeds_contract': dt is not None and dt > cfg['max_allowed_gap_s'],
               'n_present_signals': len(e['signals']) if complete else None,
               'n_valid_signals': len(signals) if complete else None,
               'cn0_mean_dbhz': mean(signals.values()) if signals else None,
               'cn0_matched_drop_db': None, 'cn0_drop_fraction': None,
               'n_baseline_signals': len(baseline or {}),
               'n_matched_signals': None, 'matched_baseline_coverage': None,
               'n_lost_baseline_signals': None, 'baseline_attrition_fraction': None,
               'unmatched_valid_signals': None,
               'cn0_mean_reason': 'COMPUTED' if signals else ('NO_VALID_SELECTED_SIGNALS' if complete else 'INCOMPLETE_SOURCE_EPOCH'),
               'n_reported_unusable_cn0_signals': sum(s.get('cn0_available', False) and s.get('native_quality_ind') in (0,1,3) for s in e['signals']) if complete else None,
               'paired_input_state': 'CALIBRATING' if in_calibration else None,
               'baseline_reference_status': 'NOT_FROZEN' if baseline is None else
                   ('DOCUMENTED_CLEAN' if clean_status == 'DOCUMENTED_CLEAN' else 'UNVERIFIED_PREFIX'),
               'feature_state': 'CALIBRATING'}
        if not complete:
            row['feature_state'] = 'INCOMPLETE_SOURCE_EPOCH'
        elif not in_calibration:
            matched = set(signals) & set(baseline)
            row.update(n_matched_signals=len(matched),
                       matched_baseline_coverage=len(matched)/len(baseline) if baseline else None,
                       n_lost_baseline_signals=len(set(baseline)-set(signals)),
                       baseline_attrition_fraction=1-len(matched)/len(baseline) if baseline else None,
                       unmatched_valid_signals=len(set(signals)-set(baseline)))
            row['paired_input_state'] = ('INSUFFICIENT_BASELINE' if not baseline else
                 'NO_VALID_SELECTED_SIGNALS' if not signals else
                 'NO_MATCHED_BASELINE_SIGNALS' if not matched else 'MATCHED_OBSERVATIONS_AVAILABLE')
            if clean_status == 'KNOWN_CONTAMINATED':
                row['feature_state'] = 'CONTAMINATED_PREFIX'
            elif not baseline:
                row['feature_state'] = 'INSUFFICIENT_BASELINE'
            elif mode == 'strict' and clean_status != 'DOCUMENTED_CLEAN':
                row['feature_state'] = 'CLEAN_PREFIX_UNVERIFIED'
            elif not signals:
                row['feature_state'] = 'NO_VALID_SELECTED_SIGNALS'
            elif not matched:
                row['feature_state'] = 'NO_MATCHED_BASELINE_SIGNALS'
            else:
                drops = [baseline[k]-signals[k] for k in sorted(matched)]
                row['cn0_matched_drop_db'] = mean(drops)
                row['cn0_drop_fraction'] = sum(d > cfg['tau_cn0_db'] for d in drops)/len(drops)
                row['feature_state'] = 'COMPUTED' if mode == 'strict' else 'DIAGNOSTIC_UNVERIFIED_REFERENCE'
        row['all_f1_finite'] = all(row[k] is not None and math.isfinite(row[k]) for k in F1)
        row['paired_features_reason'] = row['feature_state']
        statuses[row['feature_state']] += 1
        rows.append(row)
    manifest = {'status': 'PREPARATION_ONLY', 'mode': mode, 'config': cfg,
                'clean_prefix_status': clean_status, 'evaluation_admitted': False,
                'reference_kind': 'DOCUMENTED_CLEAN' if clean_status == 'DOCUMENTED_CLEAN' else 'UNVERIFIED_PREFIX_REFERENCE',
                'reference_values_dbhz': baseline or {},
                'calibration_observations_per_signal': {k: len(v) for k, v in samples.items()},
                'state_counts': dict(statuses), 'epochs_retained': len(rows),
                'prefix_right_censored': baseline is None,
                'minimum_matched_cohort_for_scientific_readiness': 'NOT_YET_FIXED',
                'tau_status': 'ENGINEERING_DIAGNOSTIC_REFERENCE_FROM_KAZIM_NOT_VALIDATED_THRESHOLD'}
    manifest['signal_count_policy'] = 'AVAILABLE_POSITIVE_NATIVE_CN0; not navigation usability or vendor tracking quality equivalence'
    return rows, manifest


def require_scientific_admission(rows):
    """Fail closed for consumers; current engineering exports are not admitted."""
    if not rows or any(r.get('mode') != 'strict' or not r.get('evaluation_admitted')
                       or r.get('clean_prefix_status') != 'DOCUMENTED_CLEAN' for r in rows):
        raise ValueError('Preparation/preview data have no scientific evaluation admission')
