"""Read-only GPS L1 C/A extraction for F1 preparation, not detector evaluation.

UBX uses complete checksum-valid NAV-SIG epochs (HPG1.13/1.50).
SBF uses complete CRC-valid MeasEpoch4027 frames, both Type1 and Type2.
No cross-message C/N0 substitution, interpolation, sorting or duplicate removal.
Native receiver time is retained exactly; no physical jammer clock is inferred.
"""
from collections import Counter
import binascii
import struct
import statistics

WEEK_MS = 604800000
SCHEMA_VERSION = 'f1-gps-l1ca-native-2'
DOCS = {
    'ubx': 'u-blox HPG1.13/1.50 NAV-SIG; GPS gnssId0 sigId0=L1 C/A',
    'sbf': 'PolaRx5 FW5.5.0 reference sections4.1.9/4.1.10, MeasEpoch pp291-295; signal0=GPS L1CA',
}
DOC_LOCATORS = {
    'ubx': {
        'message': 'HPG1.13 UBX-21023318R02 NAV-SIG pp141-142; HPG1.50 corresponding NAV-SIG table',
        'time': 'iTOW U4 offset0, ms GPS navigation epoch; version U1 offset4, required0',
        'signal_identity': 'HPG1.13 section1.5 Signal Identifiers; gnssId0/sigId0 GPS L1 C/A',
        'cn0': 'NAV-SIG cno U1 offset14+n*16, dBHz, scale1; positive-CN0 admission is project policy',
        'tracking': 'NAV-SIG qualityInd offset15+n*16:2 acquired,3 unusable,4 code/time lock,5-7 code+carrier/time lock; quality>=4 diagnostic gate not cross-vendor equivalence',
    },
    'sbf': {
        'reference': 'PolaRx5 Firmware5.5.0 Reference Guide2022-08-19, observed layout matched; actual firmware not attested by this decoder',
        'message': 'MeasEpoch ID4027, p291; variable Type1/Type2 subblock decoding pp291-295',
        'revision_policy': 'Reference p292 Rev1; both selected source recordings Rev1 only. SBF4.1.6 p286 describes backwards-compatible revisions; this preparation profile conservatively admits only observed/reference revision1, not a claim that newer revisions are incompatible.',
        'satellite_identity': 'section4.1.9 p287: GPS SVID1..37 maps to GPS PRN',
        'signal_identity': 'section4.1.10 p288: signal0=L1CA GPS1575.42MHz RINEX1C',
        'scrambling': 'MeasEpoch CommonFlags bit7 p292: set when Measurement Availability permission absent; suppress decoded CNO values',
        'type1_cn0': 'p293 CN0 u1, DNU255, .25*raw+10 except signals1/2; direct CNO, not code/phase validity',
        'type2_cn0': 'p294 CN0 u1/DNU255 refers Type1 formula; direct CNO, not offset from master',
    },
}


def wire_frames(data, fmt, stats):
    """Validate entire frame checksum; report failed sync candidates separately."""
    sync = b'\xb5\x62' if fmt == 'ubx' else b'$@'
    pos = 0
    while pos < len(data):
        i = data.find(sync, pos)
        if i < 0:
            stats['non_frame_bytes'] += len(data) - pos
            break
        stats['non_frame_bytes'] += i - pos
        if i + 8 > len(data):
            stats['truncated_header'] += 1
            break
        if fmt == 'ubx':
            n = int.from_bytes(data[i + 4:i + 6], 'little') + 8
        else:
            n = int.from_bytes(data[i + 6:i + 8], 'little')
            if n < 8 or n % 4:
                stats['invalid_length_sync_candidate'] += 1
                pos = i + 2
                continue
        if i + n > len(data):
            # Resynchronize instead of assuming that a sync in noise is a frame.
            stats['truncated_sync_candidate'] += 1
            pos = i + 2
            continue
        raw = data[i:i + n]
        if fmt == 'ubx':
            a = b = 0
            for v in raw[2:-2]:
                a = (a + v) & 255
                b = (b + a) & 255
            ok = raw[-2:] == bytes((a, b))
            identifier = (raw[2], raw[3])
        else:
            ok = binascii.crc_hqx(raw[4:], 0) == int.from_bytes(raw[2:4], 'little')
            identifier = int.from_bytes(raw[4:6], 'little') & 8191
        if not ok:
            stats['checksum_rejected_sync_candidate'] += 1
            pos = i + 2
            continue
        stats['valid_frames'] += 1
        yield i, identifier, raw
        pos = i + n


def parse_nav_sig(raw):
    p = raw[6:-2]
    if len(p) < 8 or p[4] != 0 or len(p) != 8 + p[5] * 16:
        raise ValueError('Unsupported/malformed NAV-SIG version or length')
    itow = int.from_bytes(p[:4], 'little')
    if itow >= WEEK_MS:
        raise ValueError('NAV-SIG iTOW outside GPS week')
    result = []
    for i in range(p[5]):
        b = 8 + i * 16
        gnss, sv, sig, freq = p[b:b + 4]
        if (gnss, sig) != (0, 0):
            continue
        cn0, quality = p[b + 6:b + 8]
        flags = int.from_bytes(p[b + 10:b + 12], 'little')
        available = cn0 > 0
        tracking = quality >= 4
        result.append({
            'signal_key': f'GPS:L1CA:{sv}', 'constellation': 'GPS',
            'sv_id': sv, 'signal_id': sig, 'band': 'L1', 'tracking_code': 'CA',
            'antenna': 'receiver_default_not_separately_tagged_in_NAV_SIG',
            'cn0_dbhz': float(cn0) if available else None,
            'cn0_native': cn0, 'cn0_available': available,
            'tracking_quality_pass': tracking, 'measurement_valid': available and tracking,
            'validity_policy': 'CN0>0_AND_NAV_SIG_qualityInd>=4',
            'invalid_reason': 'CN0_ZERO_UNAVAILABLE' if not available else ('TRACKING_BELOW_CODE_LOCK' if not tracking else None),
            'native_quality_ind': quality, 'native_sig_flags': flags,
            'native_signal_health': flags & 3,
            'native_freq_id': freq, 'native_gnss_id': gnss,
            'native_record_index': i,
        })
    return itow, result


def _signal_id(type_byte, obsinfo):
    low = type_byte & 31
    return low if low != 31 else 32 + (obsinfo >> 3)


def parse_meas_epoch(raw):
    if len(raw) < 20:
        raise ValueError('Truncated MeasEpoch header')
    identifier = int.from_bytes(raw[4:6], 'little')
    if identifier & 8191 != 4027 or identifier >> 13 != 1:
        raise ValueError('Unadmitted MeasEpoch block/revision: this profile supports ID4027 reference/observed revision1 only')
    tow, week = struct.unpack_from('<IH', raw, 8)
    if tow >= WEEK_MS or week == 65535:
        raise ValueError('MeasEpoch timestamp unavailable/outside GPS week')
    n1, sb1, sb2, common = raw[14:18]
    if sb1 < 20 or (n1 and sb2 < 12):
        raise ValueError('Unsupported short MeasEpoch subblock layout')
    scrambled = bool(common & 128)
    result = []
    cursor = 20
    for i in range(n1):
        if cursor + sb1 > len(raw):
            raise ValueError('Truncated MeasEpoch Type1')
        b = cursor
        typ, sv, cn0, obs, n2 = raw[b + 1], raw[b + 2], raw[b + 15], raw[b + 18], raw[b + 19]
        components = [(typ, cn0, obs, 'Type1', i, None, int.from_bytes(raw[b + 16:b + 18], 'little'))]
        cursor += sb1
        for j in range(n2):
            if cursor + sb2 > len(raw):
                raise ValueError('Truncated MeasEpoch Type2')
            components.append((raw[cursor], raw[cursor + 2], raw[cursor + 5], 'Type2', i, j, raw[cursor + 1]))
            cursor += sb2
        for typ, cn0, obs, kind, ii, jj, lock in components:
            signal = _signal_id(typ, obs)
            antenna = typ >> 5
            if signal != 0 or antenna != 0:
                continue
            # Native GPS SVID ranges1..37; signal0 is GPS L1 C/A.
            if not 1 <= sv <= 37:
                raise ValueError('GPS L1CA signal with incompatible SVID')
            available = cn0 != 255 and not scrambled
            result.append({
                'signal_key': f'GPS:L1CA:{sv}', 'constellation': 'GPS',
                'sv_id': sv, 'signal_id': signal, 'band': 'L1', 'tracking_code': 'CA',
                'antenna': antenna, 'cn0_dbhz': cn0 * .25 + 10 if available else None,
                'cn0_native': cn0, 'cn0_available': available,
                'tracking_quality_pass': None, 'measurement_valid': available,
                'validity_policy': 'SBF_CN0_NOT_DNU_AND_NOT_SCRAMBLED; NO_EQUIVALENT_NAV_SIG_QUALITY_GATE',
                'invalid_reason': 'MEASUREMENTS_SCRAMBLED' if scrambled else ('CN0_DNU_255' if cn0 == 255 else None),
                'native_obs_info': obs, 'native_lock_time': lock,
                'native_subblock_kind': kind, 'native_type1_index': ii,
                'native_type2_index': jj,
            })
    if cursor > len(raw) or len(raw) - cursor > 3:
        raise ValueError('Unexpected MeasEpoch trailing layout bytes')
    return week, tow, result, common


def decode_bytes(data, *, format, recording_id, dataset_id):
    if format not in ('ubx', 'sbf'):
        raise ValueError('format must be ubx or sbf')
    integrity = Counter()
    counts = Counter()
    epochs = []
    origin = previous_ns = previous_tow = None
    rollovers = 0
    for offset, mid, raw in wire_frames(data, format, integrity):
        if mid != ((1, 67) if format == 'ubx' else 4027):
            continue
        counts['selected_message_frames'] += 1
        try:
            if format == 'ubx':
                tow, signals = parse_nav_sig(raw)
                if previous_tow is not None and previous_tow - tow > WEEK_MS // 2:
                    rollovers += 1
                timestamp_ns = (tow + rollovers * WEEK_MS) * 1000000
                previous_tow = tow
                native = {'itow_ms': tow, 'gps_week': None, 'inferred_week_rollovers': rollovers}
                common = None
                system = 'GPS_NAV_EPOCH_iTOW; WEEK_UNKNOWN; SESSION_LOCAL_ROLLOVER_ONLY'
                native_revision = None
            else:
                week, tow, signals, common = parse_meas_epoch(raw)
                native_revision = int.from_bytes(raw[4:6], 'little') >> 13
                timestamp_ns = (week * WEEK_MS + tow) * 1000000
                native = {'gps_week': week, 'tow_ms': tow}
                system = 'GPS_MEASUREMENT_EPOCH_WNc_TOW'
        except (ValueError, struct.error) as exc:
            counts['selected_decode_failures'] += 1
            raise ValueError(f'{recording_id} at byte{offset}: {exc}') from exc
        keys = [s['signal_key'] for s in signals]
        if len(keys) != len(set(keys)):
            raise ValueError(f'Duplicate selected signal identity in epoch at byte{offset}')
        if origin is None:
            origin = timestamp_ns
        order = 'FIRST' if previous_ns is None else ('DUPLICATE' if timestamp_ns == previous_ns else 'BACKWARD' if timestamp_ns < previous_ns else 'FORWARD')
        counts['time_order_' + order] += 1
        previous_ns = timestamp_ns
        epochs.append({
            'schema_version': SCHEMA_VERSION, 'recording_id': recording_id, 'dataset_id': dataset_id,
            'epoch_id': len(epochs), 'source_order': len(epochs),
            'timestamp_ns': timestamp_ns, 'elapsed_s': (timestamp_ns - origin) / 1000000000,
            'time_system': system, 'time_order_status': order,
            'raw_byte_offset': offset, 'ready_byte_offset': offset + len(raw),
            'source_message': 'UBX-NAV-SIG' if format == 'ubx' else 'SBF-MeasEpoch',
            'native_time': native, 'native_common_flags': common,
            'native_message_revision': native_revision,
            'native_message_version': 0 if format == 'ubx' else None,
            'epoch_complete': True, 'signals': signals,
            'physical_rf_onset_verified': False, 'evaluation_admitted': False,
        })
    if not epochs:
        raise ValueError('No selected complete signal epochs found')
    diagnostics = {
        'format': format, 'scope': 'GPS_L1_CA_ONLY; main antenna for SBF',
        'frame_integrity': dict(integrity), 'counts': dict(counts),
        'epochs': len(epochs), 'selected_signal_records': sum(len(x['signals']) for x in epochs),
        'zero_selected_signal_epochs': sum(not x['signals'] for x in epochs),
        'cn0_available_signal_records': sum(s['cn0_available'] for x in epochs for s in x['signals']),
        'conservative_measurement_valid_signal_records': sum(s['measurement_valid'] for x in epochs for s in x['signals']),
        'cross_receiver_tracking_quality_equivalence_established': False,
        'source_epoch_is_not_physical_arrival_time': True,
        'version_reference': DOCS[format],
        'native_contract_locators': DOC_LOCATORS[format],
        'integrity_scope': 'Rejected checksum sync candidates retained as diagnostics; no fabricated missing-epoch rows',
        'no_imputation_no_sort_no_deduplication': True,
    }
    diagnostics['selected_signal_subblock_kinds'] = dict(Counter(s.get('native_subblock_kind','NAV-SIG') for e in epochs for s in e['signals']))
    diagnostics['native_message_revisions'] = dict(Counter(str(e['native_message_revision']) for e in epochs)) if format == 'sbf' else {}
    diagnostics['native_message_versions'] = dict(Counter(str(e['native_message_version']) for e in epochs)) if format == 'ubx' else {}
    intervals = [(b['timestamp_ns']-a['timestamp_ns'])/1000000000 for a,b in zip(epochs,epochs[1:])]
    diagnostics['sampling'] = {
        'duration_s': (epochs[-1]['timestamp_ns']-epochs[0]['timestamp_ns'])/1000000000,
        'intervals': len(intervals),
        'dt_min_s': min(intervals) if intervals else None,
        'dt_median_s': statistics.median(intervals) if intervals else None,
        'dt_max_s': max(intervals) if intervals else None,
        'duplicate_intervals': sum(x==0 for x in intervals),
        'backward_intervals': sum(x<0 for x in intervals),
        'gaps_above_1_5_s': sum(x>1.5 for x in intervals),
    }
    return epochs, diagnostics
