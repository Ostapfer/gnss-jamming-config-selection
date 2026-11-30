# Native-message C/N0 study - v1.1.0

This study is separate from the v1.0.1 noise/eph library. It contains the byte-exact measured streaming pipeline, replay worker and decoders, plus a **portable public controller and reconstruction utilities**. The portability changes affect locations and artifact preparation, not the recorded measurements. Do not use the new controller as proof that the archived experiment was rerun.

## Archived experiment

Five static recordings x five methods (paired-drop rule, DT, KNN, SVM, RF) x CPU quotas 1, 0.5, 0.25, 0.1, one pass each, 512 MiB per detector. Source has no CPU quota. Case order is in `config/plan.json`; `config/records.json` identifies inputs and their hashes. The CW training record is excluded from the five-record evaluation matrix. All test inputs had been inspected before freezing, so evaluation is not blind.

Features: mean GPS L1 C/A C/N0 in dB-Hz, mean matched-signal baseline drop in dB, fraction of matched signals with drop >5 dB. The two missingness mask bits are service inputs; only the training pattern [0,0] is admitted. Signal count is a readiness diagnostic, not a fourth model feature; AGC is not in this matrix. First [0,30] seconds, per-signal median with >=25 observations, >=4 baseline signals and >=3 current matched signals. Missing input returns UNAVAILABLE; two positives confirm and two negatives recover, max gap 1.5 s. An open alarm survives missing input; this does not mean continuous positive classification.

[Results and limits](../../results/cno_v1_1/README.md) | [Data guide](DATA.md)

## 1. Reconstruct aggregate tables without data or Docker

From repository root, standard library only:

```sh
python3 scripts/verify_release.py
python3 scripts/check_publication.py
python3 scripts/reconstruct_cno_results.py --output build/cno-results.md
```

This checks published per-trial summaries. Raw-data recomputation is a separate level of reproduction; raw traces are not distributed.

## 2. Prepare separately obtained recordings

Obtain/unpack the six files in [DATA.md](DATA.md). Create a private JSON mapping all six recording IDs to unpacked local paths. Store it outside Git, for example `studies/cno_v1_1/local/paths.json` (ignored). Never commit the purchased files or the path map.

```sh
python3 studies/cno_v1_1/prepare.py --paths studies/cno_v1_1/local/paths.json --output studies/cno_v1_1/local/reproduction
```

Preparation uses the standard library, verifies every raw SHA256 and reproduces the archived selected-frame hashes. It refuses an existing output folder. No downloading, interpolation, sorting or synthetic replacement is performed. A hash failure means the input differs; do not bypass it and call it the same experiment.

## 3. Reconstruct selected models privately

Build an ARM64 image from the pinned requirements, or use the original measured image if it is already locally available. The original **local image ID** was `sha256:eda35b3de2ca15569ace2a8e6eb59dc999e945e2f6fa6cfeb14d422c1f9302d5`; it is not a public registry address or a downloadable image. A rebuild has its own identity and must be recorded as such.

```sh
docker build --platform linux/arm64 -f studies/cno_v1_1/Dockerfile -t gnss-cno:1.1.0 .
export CNO_RUN_ROOT="$PWD/studies/cno_v1_1/local/reproduction"
export CNO_IMAGE=gnss-cno:1.1.0
docker run --rm --network none --read-only --tmpfs /tmp:size=128m -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/repo:ro" -v "$CNO_RUN_ROOT:/private-run" "$CNO_IMAGE" /repo/studies/cno_v1_1/train.py --workspace /private-run
```

Training uses only CW JT25_1.2.1: 30<t<150.758 s is conditional negative and 210.758<=t<749.893 s conditional CW. These 30-second guards are exclusion windows, **not** measured timing uncertainty. The resulting 659 rows (120/539) fit a training-only encoder and four selected models. All four serialized hashes must match archived model metadata or reconstruction stops. Weights and fitted encoder statistics remain private. Only load locally reconstructed trusted pickle files.

## 4. Integration and optional new measurements

Linux cgroup v2 is required (Docker Desktop ARM64 was used). The worker and driver share the Linux boot ID and monotonic clock. Init/warmup ends before READY, then the producer starts. Every selected frame includes native CRC/checksum validation, feature calculation, inference and event-state update. Source lateness must be <=100 ms; this engineering gate does not establish RF-clock accuracy.

```sh
python3 studies/cno_v1_1/run_matrix.py --smoke
# Only after integration passes; ~19 h 26 min of source duration plus overhead:
python3 studies/cno_v1_1/run_matrix.py --run
```

The controller uses private `$CNO_RUN_ROOT`, `$CNO_IMAGE`, immutable input mounts, separate source/detector containers, no network, detector RAM=swap limit=512 MiB and one thread per numerical library. No automatic retries; failures and incomplete artifacts remain visible. Existing smoke/runs directories are never overwritten. Integration is accelerated and is not an operational resource measurement. New measurements are hardware/time-specific and remain separate from the published summaries.

The `compose.yaml` and four `compose.cpu*.yaml` files declare the same CPU/RAM profile values for manual inspection. The measured/controller path uses Docker CLI orchestration for readiness, validation and cleanup. Compose alone does not implement those gates. To inspect Compose, provide STUDY_ROOT, CNO_RUN_ROOT, RUN_DIR, MODEL_ROOT, DECODER_ROOT and BASE_ROOT; RUN_DIR must contain a case `spec.json`. The driver is started only after detector_ready.json, never blindly alongside the detector.

## Verification scope

`config/executed_source_hashes.json` binds unchanged measured scientific files. The public controller is explicitly a relocation, not original controller bytes. `train.py` additionally records relocated code/input/model hashes in the ignored private workspace before replay. Synthetic unit tests exercise decoder/FSM behavior; they are not receiver datasets or independent validation.

The published results retain 1.0.1 separately. Historical local folder names used v1_2_0; the public version label is 1.1.0. No historical inputs, weights or outcomes were rewritten.
