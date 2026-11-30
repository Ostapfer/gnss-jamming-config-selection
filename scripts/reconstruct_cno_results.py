"""Verify and summarize published trial-level aggregates using no receiver data."""
import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def reconstruct(folder):
    rows = list(csv.DictReader((folder/'trials.csv').open()))
    if len(rows) != 100 or len({r['trial'] for r in rows}) != 100:
        raise ValueError('Expected 100 unique measured trials')
    if any(r['trial_status'] != 'COMPLETE' or r['source_timing_admissible'] != 'True' for r in rows):
        raise ValueError('Incomplete or source-invalid archived trial')
    groups = {}
    for row in rows:
        groups.setdefault(row['candidate'], []).append(row)
    if len(groups) != 5 or {len(g) for g in groups.values()} != {20}:
        raise ValueError('Unexpected method coverage')
    lines = ['# C/N0 study v1.1.0', '',
             '100 complete and source-admissible trials; 5 static recordings, not 100 independent sessions.', '',
             '| Method | Log intervals with new alarm | Clean events / unique exposure | Max available P95 at 0.1 CPU (ms) | Peak process RSS (MiB) |',
             '|---|---|---|---:|---:|']
    for name, group in groups.items():
        one = [r for r in group if float(r['cpu_limit']) == 1]
        fgi = [r for r in one if r['recording'].startswith('JT25_')]
        n = sum(int(r['new_alarm_in_log_window_count']) > 0 for r in fgi)
        clean = [r for r in one if r['recording'] == 'COM13___9600_231129_141846.ubx']
        if len(clean) != 1 or float(clean[0]['clean_source_exposure_s']) != 347:
            raise ValueError('Unexpected clean exposure')
        low = [r for r in group if float(r['cpu_limit']) == .1]
        p95 = max(float(r['available_software_E2E_P95_ms']) for r in low)
        rss = max(float(r['RSS_peak_process_mib']) for r in group)
        lines.append(f'| {name} | {n} of {len(fgi)} | {clean[0]["provider_clean_false_events"]} / 347 s | {p95:.2f} | {rss:.2f} |')
    lines += ['', 'Each method confirmed the two PRN log intervals. Sweep had no in-window confirmation.',
              'The chirp alarm was active before the provider reference; no fresh detection is credited.',
              'Log-relative counts do not establish physical TP/FN. Timing excludes unmeasured receiver transport.',
              'Available P95 is the maximum of per-run quantiles, not a pooled percentile.',
              'RSS includes the Python runtime. No raw traces or model weights are revalidated by this reconstruction.']
    return '\n'.join(lines)+'\n'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    text = reconstruct(ROOT/'results/cno_v1_1')
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(text)
    print('100 aggregate rows checked; report reconstructed without raw data')


if __name__ == '__main__':
    main()
