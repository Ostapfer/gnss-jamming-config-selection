"""Prepare privately obtained raw recordings; never download or overwrite inputs."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'decoder'))
from signal_decoder import wire_frames, parse_nav_sig, parse_meas_epoch, WEEK_MS


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--paths', type=Path, required=True,
                   help='Private JSON mapping recording_id to unpacked raw-file path')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    paths = json.loads(args.paths.read_text())
    records = json.loads((HERE / 'config/records.json').read_text())['records']
    if set(paths) != {r['recording_id'] for r in records}:
        raise ValueError('Exactly the six declared recording IDs are required')
    # Validate raw inputs before creating derived output.
    for r in records:
        raw = Path(paths[r['recording_id']]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != r['raw_sha256']:
            raise ValueError('Unexpected raw hash: ' + r['recording_id'])
    args.output.mkdir(parents=True, exist_ok=False)
    out = args.output / 'inputs'
    out.mkdir()
    for r in records:
        raw = Path(paths[r['recording_id']]).read_bytes()
        rows = []
        origin = previous = previous_tow = None
        rollovers = 0
        for offset, identity, frame in wire_frames(raw, r['format'], collections.Counter()):
            if identity != ((1, 67) if r['format'] == 'ubx' else 4027):
                continue
            if r['format'] == 'ubx':
                tow, _ = parse_nav_sig(frame)
                if previous_tow is not None and previous_tow - tow > WEEK_MS // 2:
                    rollovers += 1
                previous_tow = tow
                ns = (tow + rollovers * WEEK_MS) * 1000000
            else:
                week, tow, _, _ = parse_meas_epoch(frame)
                ns = (week * WEEK_MS + tow) * 1000000
            if previous is not None and ns <= previous:
                raise ValueError('Non-increasing receiver time')
            previous = ns
            if origin is None:
                origin = ns
            rows.append(dict(raw_hex=frame.hex(), format=r['format'],
                             raw_byte_offset=offset, seq=len(rows), source_s=(ns-origin)/1e9))
        data = ''.join(json.dumps(row) + '\n' for row in rows).encode()
        if len(rows) != r['frames'] or hashlib.sha256(data).hexdigest() != r['sha256']:
            raise ValueError('Prepared frame hash/count mismatch: ' + r['recording_id'])
        (out / r['file']).write_bytes(data)
    (args.output / 'input_manifest.json').write_text(json.dumps({'records': records}, indent=2))
    print('Six native streams prepared privately; hashes match archived inputs')


if __name__ == '__main__':
    main()
