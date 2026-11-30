"""Boundary checks for scientific meaning, timing and unavailable observations."""
import binascii
import struct
import unittest

from signal_decoder import decode_bytes, WEEK_MS


def ubx(tow, signals=()):
    p = bytearray(struct.pack('<IBB2x', tow, 0, len(signals)))
    for sv, cn0, quality in signals:
        p.extend(struct.pack('<BBBBhBBBBH4x', 0, sv, 0, 0, 0, cn0, quality, 0, 0, 1))
    r = bytes((1, 67)) + len(p).to_bytes(2, 'little') + p
    a = b = 0
    for v in r:
        a = (a + v) & 255;b = (b + a) & 255
    return b'\xb5\x62' + r + bytes((a,b))


def sbf(tow=1000, cn0=120, type1=0, type2=None, flags=0, revision=1):
    p = bytearray(struct.pack('<IHBBBBBB', tow, 2200, 1, 20, 12, flags, 0, 0))
    first = bytearray(20);first[1]=type1;first[2]=1;first[15]=cn0
    first[19]=int(type2 is not None);p.extend(first)
    if type2 is not None:
        second=bytearray(12);second[0]=type2;second[2]=100;p.extend(second)
    body=struct.pack('<HH',4027+(revision<<13),8+len(p))+p
    return b'$@'+struct.pack('<H',binascii.crc_hqx(body,0))+body


class SignalDecoderTests(unittest.TestCase):
    def decode(self, raw, fmt='ubx'):
        return decode_bytes(raw,format=fmt,recording_id='synthetic-boundary-test',dataset_id='TEST')

    def test_zero_signal_epoch_retained_and_not_missing_transport(self):
        e,d=self.decode(ubx(0)+ubx(1000,[(1,40,4)]))
        self.assertEqual(e[0]['signals'],[])
        self.assertTrue(e[0]['epoch_complete'])
        self.assertEqual(d['zero_selected_signal_epochs'],1)

    def test_quality_gate_separate_from_cn0_availability(self):
        e,_=self.decode(ubx(1000,[(1,40,2),(2,0,0)]))
        a,b=e[0]['signals']
        self.assertTrue(a['cn0_available']);self.assertFalse(a['measurement_valid'])
        self.assertEqual(a['cn0_dbhz'],40)
        self.assertIsNone(b['cn0_dbhz']);self.assertFalse(b['cn0_available'])

    def test_backward_and_duplicate_times_not_silently_sorted(self):
        e,_=self.decode(ubx(1000)+ubx(1000)+ubx(0))
        self.assertEqual([x['time_order_status'] for x in e],['FIRST','DUPLICATE','BACKWARD'])
        self.assertEqual([x['elapsed_s'] for x in e],[0,0,-1])

    def test_week_rollover_exact_integer_nanoseconds(self):
        e,_=self.decode(ubx(WEEK_MS-1000)+ubx(0))
        self.assertEqual(e[1]['timestamp_ns']-e[0]['timestamp_ns'],1000000000)

    def test_rejected_checksum_does_not_create_zero_signal_epoch(self):
        bad=bytearray(ubx(0));bad[-1]^=1
        e,d=self.decode(bytes(bad)+ubx(1000))
        self.assertEqual(len(e),1)
        self.assertEqual(d['frame_integrity']['checksum_rejected_sync_candidate'],1)

    def test_duplicate_signal_identity_rejected(self):
        with self.assertRaisesRegex(ValueError,'Duplicate selected signal'):
            self.decode(ubx(0,[(1,40,4),(1,41,4)]))

    def test_sbf_cn0_dnu_and_native_offset(self):
        e,_=self.decode(sbf(cn0=120)+sbf(tow=2000,cn0=255),'sbf')
        self.assertEqual(e[0]['signals'][0]['cn0_dbhz'],40)
        self.assertIsNone(e[1]['signals'][0]['cn0_dbhz'])

    def test_sbf_type2_cno_is_not_a_delta(self):
        e,_=self.decode(sbf(type1=3,type2=0),'sbf')
        s=e[0]['signals'][0]
        self.assertEqual(s['native_subblock_kind'],'Type2')
        self.assertEqual(s['cn0_dbhz'],35)

    def test_sbf_scrambled_values_unavailable(self):
        e,_=self.decode(sbf(flags=128),'sbf')
        self.assertFalse(e[0]['signals'][0]['cn0_available'])
        self.assertEqual(e[0]['signals'][0]['invalid_reason'],'MEASUREMENTS_SCRAMBLED')

    def test_sbf_aux_antenna_not_mixed_with_main(self):
        e,_=self.decode(sbf(type1=32),'sbf')
        self.assertEqual(e[0]['signals'],[])

    def test_sbf_unadmitted_revision_rejected_and_supported_retained(self):
        with self.assertRaisesRegex(ValueError,'revision'):
            self.decode(sbf(revision=2),'sbf')
        e,d=self.decode(sbf(revision=1),'sbf')
        self.assertEqual(e[0]['native_message_revision'],1)
        self.assertEqual(d['native_message_revisions'],{'1':1})


if __name__=='__main__':unittest.main()
