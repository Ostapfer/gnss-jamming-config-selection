# Changelog

## 1.1.0 - 2026-11-30

- Add native UBX NAV-SIG/SBF MeasEpoch decoding and causal three-feature C/N0 pipeline.
- Publish aggregate results for 100 measured runs: five static recordings, five methods, four CPU quotas at 512 MiB.
- Add acquisition/hash manifests, training-window specifications, portable preparation/training/controller tools, Compose profiles and data-free table reconstruction.
- Keep the noise/eph v1.0.1 study separate. The C/N0 models are newly trained; they are not an independent test of the old weights.
- Exclude all recordings, native message streams, feature rows, scores/traces, fitted models, encoder statistics, provider documents, correspondence and local paths.

The working study had historical local directory labels v1_2_0. Public release numbering is 1.1.0; neither measurements nor their identities were changed.


## 1.0.1 — 5 November 2026

Public release packaging update: refreshed README, publication status, citation/package metadata and file hashes; removed references to excluded exploratory data sources from the current documentation and evidence notes. Scientific code, frozen inputs and all aggregate results are unchanged from v1.0.0. The public history and release tags were rebuilt on 5 November 2026; cite the current tag and commit. Repository visibility is public; no dataset redistribution or code reuse licence is added.

## 1.0.0 — 5 November 2026

Final code snapshot for the current article. Added completed IGASPIN 80/79 resource results, per-trial/event/P95 aggregate tables and the exact measured runtime bridge/policies. Added the byte-identical ordinal UBX adapter, extracted diagnostic replay function, verified offline input preparation, data-free final-report reconstruction and full 20-vector selection example. Included the complete development technical-repeat audit 60/59 and matched 19 comparison.

Updated README, acquisition/reproduction guides, evidence limits, citation ORCID and release file hashes. Corrected the development dataset link without inventing a replacement version DOI. Removed out-of-scope exploratory material from the current tree; historical versions remain retained. No raw data, receiver feature rows, fitted models, correspondence or new measurements were added. Source-clock decisions remain separate from execution timing and physical-onset evidence. No code licence or visibility change is introduced.

## Publication history rebuild - 5 November 2026

Rebuilt the public history as two cleaned release snapshots and regenerated file manifests. Commit identifiers and release archive checksums changed. Scientific implementation, fixed configurations and aggregate results are byte-identical to their retained research snapshots. Earlier public commit identifiers are superseded. Private research provenance remains locally archived.
