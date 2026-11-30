# C/N0 resource study - archived measured summaries

100 planned, complete and source-admissible trials; 70,060 selected native messages. No message loss, OOM or infrastructure failures. Five static recordings, five fixed methods, four CPU quotas (1/0.5/0.25/0.1), one run per cell, 512 MiB.

## Files

- `trials.csv/json`: per-trial aggregate counts, readiness, conditional reference outcomes, CPU/RSS and timing quantiles.
- `events.csv/json`: derived alarm-event summaries and censoring; no observation values or per-message scores.
- `resource_by_cpu.csv/json`: maxima of per-run quantiles/maxima within each method/quota, not pooled percentiles.
- `confirmation_sensitivity.csv/json`: offline source-clock counts 1/2/3; alternatives were not resource-remeasured.
- `cpu_event_invariance.csv/json`: all 25 method/recording pairs retain event lists across quotas.
- `source_manifest.json`: source identifiers, URLs and hashes only; no source payloads.
- `model_complexity.json`: structures/hyperparameters, serialized sizes and hashes; no weights or fitted encoder statistics.
- `verification.json`: summarized post-run integrity checks. This is retained measurement evidence, not a rerun of absent raw traces.

## Interpretation

Each method produced fresh confirmations within the two FGI PRN log intervals at about 1.6-1.7 s after log references. The sweep interval has 600 unavailable paired-feature epochs and no fresh in-window confirmation. DT/RF alarms at 835 s are after the target log end at 780.571 s; they are not successes for that target. `reviewed_reference_outcome` and `new_alarm_in_log_window_count` are authoritative for this reviewed interpretation; the earlier collector's `conditional_reference_outcome` is retained for audit and may only say after-reference without enforcing the end.

Expected-clean control: zero alarm events and false-active time over **347 s of unique post-calibration exposure**, not multiplied by repeated methods/quotas. Chirp: the alarm was active from source time 110 s, before the conditional provider reference ~116 s; no fresh timely detection is credited. It cannot establish physical early TP or FP without RF truth.

At 0.1 CPU, maximum per-recording available-path software P95 is 2.98 ms (rule), 5.79 (DT), 37.70 (KNN), 8.87 (SVM), 99.96 (RF). Maximum scheduled-release-to-ready was 342.84 ms, software E2E 337.99 ms; no >1 s scheduled deadline misses, peak application queue depth 1. RSS is the whole Python process, not model-only footprint; CPU is percent of one core, not a fraction of quota.

Primary software timing starts after a complete IPC envelope is read by the detector and ends at event-ready after FSM update. It includes JSON dispatch, application queueing, selected native decode, features and inference. Scheduled-release-to-ready additionally includes producer scheduling and IPC/receive delay. Physical GNSS receiver/FC transport is not measured. Native decode was outside the earlier v1.0.1 IGASPIN timing boundary, so cross-version speed claims are inappropriate.

Models were newly fitted on one separate CW session (659 rows, 120/539). Test inputs were inspected but excluded from fitting; this is not blind validation of either the old weights or general performance. No physical TP/FN, RF-onset delay guarantee, rare-false-alarm assurance, target-UAV-CPU emulation, universal algorithm ranking or physical functional Pareto set follows from these results. UNAVAILABLE remains in the episode accounting; a latched alarm through missing input does not establish continuous classification. One sequential run per cell does not estimate repeatability.

Reconstruct the overview with `python3 scripts/reconstruct_cno_results.py --output build/cno-results.md`. See [full reproduction guide](../../studies/cno_v1_1/README.md). New measurements must use a new private output location and must not overwrite these archived summaries.
