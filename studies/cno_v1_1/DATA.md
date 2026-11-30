# Input acquisition and feature compatibility

No recording, selected native-frame stream, observation/feature row, per-message prediction trace, fitted model, fitted encoder, provider document or correspondence is included. Software rights do not grant third-party data rights. Obtain inputs separately under the source providers' conditions. Do not redistribute recordings through pull requests, issues or release assets.

## Required records

Exact raw and selected-stream SHA256, source URLs, duration, message count, receiver and roles are in `config/records.json`.

| Dataset / recording | Format | Role |
|---|---|---|
| FGI 2025 JT25_1.2.1_J_L1 | SBF; PolaRx5 | CW training only; 961 epochs / 960 s |
| FGI 2025 JT25_1.3.10_J_L1 | SBF; PolaRx5 | Sweep evaluation; 961 / 960 s |
| FGI 2025 JT25_1.4.5_J_L1 | SBF; PolaRx5 | PRN L1 evaluation; 901 / 900 s |
| FGI 2025 JT25_1.4.6_J_MF | SBF; PolaRx5 | PRN multiband evaluation; 901 / 900 s |
| IGASPIN COM13___9600_231129_141846.ubx | UBX; ZED-F9P | Provider-declared clean; 378 / 377 s |
| IGASPIN COM13___9600_231207_121012.ubx | UBX; ZED-F9P | Chirp diagnostic; 362 / 361 s |

FGI source: https://etsin.fairdata.fi/dataset/095782a8-4e31-456e-8719-7021b4c96362

IGASPIN product links are retained in the manifest; purchase/access separately as applicable. Acknowledge IGASPIN as the recording provider when reporting its derived results and confirm any redistribution terms directly. For FGI, cite the dataset record and comply with its current access/licence terms; no new redistribution right is asserted here.

All six are static receiver recordings, not flights. Relative log references do not attest RF exposure or physical RF-on/off alignment at the receiver. The CW prefix is schedule-conditioned, not verified RF-quiet. The separate IGASPIN clean recording has provider-declared clean status. JT2024 was preparation/diagnostic material only and is not part of the 100-case result matrix; its unresolved UTC/CEST issue remains outside this release's measurement claims.

## Physical field mapping

| Old contract | Native C/N0 branch |
|---|---|
| timestamp | UBX NAV-SIG iTOW or SBF week/TOW; retain receiver epoch order, units converted explicitly |
| noise_per_ms | Not replaced by C/N0 or AGC; no old noise weight used |
| eph / epv | Not replaced by DOP or Septentrio accuracy fields; not inputs to these new models |
| hdop / vdop | Not used by the measured C/N0 branch |
| satellites_used | Not replaced by the number of signal observations; only matched-signal gating is used |
| C/N0 | UBX NAV-SIG cno in dB-Hz; SBF MeasEpoch native CN0 conversion, GPS L1 C/A/main antenna |
| AGC | Receiver-specific semantics; excluded from this measured matrix |

For UBX, gnssId=0/sigId=0. For SBF, signal type 0 and main antenna; DNU255 and scrambled epochs are unavailable. Complete native frames are checksum/CRC validated. The decoder retains identity and native timing, handles rollover and rejects incompatible layout. Positive C/N0 is this preparation profile's admission policy. Documentation locators are embedded in `decoder/signal_decoder.py`; do not claim identical receiver internals across vendors.

`prepare.py` takes a private JSON object such as `{ "JT25_1.2.1_J_L1": "data/private/cw.sbf", ... }`. Include all six exact recording IDs. Paths may be absolute or relative to the command working directory. Extract archives locally before mapping; no archive or data is auto-fetched. Output goes to an ignored private workspace and must never be added with `git add -f`.
