# Project state

Current release: **1.1.0**, 30 November 2026.

The noise/eph study is retained from v1.0.1. The new C/N0 study is separately documented under `studies/cno_v1_1/` and `results/cno_v1_1/`. Its 100 measured runs are complete. No additional measurement is implied by publication or the portable reproduction tooling.

Fixed decisions: GPS L1 C/A; three C/N0 features; count diagnostics only; no AGC in the measured matrix; two-positive confirmation/two-negative recovery; gap 1.5 s; missing observations do not prove jamming or close a latched event.

Evidence: all 100 runs technically admissible; event lists invariant across the four tested CPU quotas; 347 s unique expected-clean exposure; two PRN intervals confirmed relative to logs; sweep unavailable; chirp carry-in at the conditional reference.

Open limitations: static recordings, single-CW fitting, inspected evaluation inputs, unverified physical RF exposure/clock alignment, one sequential run per matrix cell, no target-UAV-CPU fidelity and no operational rare-false-alarm claim. The future adaptive detector remains a research proposal.

Third-party data and models are local only. Obtain recordings separately and rebuild local artifacts using the acquisition guide. Preserve historical release tags and record new hardware runs in separate output directories.
