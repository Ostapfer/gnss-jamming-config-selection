import unittest
from f1_features import prepare, require_scientific_admission


def epoch(t, values):
    return {'epoch_id': str(t), 'timestamp_ns': int(t*1e9),
            'signals': [{'signal_key': k, 'cn0_dbhz': v,
                         'measurement_valid': v is not None and v > 0}
                        for k, v in values.items()]}


def prefix():
    return [epoch(t, {'A': 40, 'B': 30}) for t in range(31)]


class CausalPreparationTests(unittest.TestCase):
    def test_strict_refuses_unverified_prefix(self):
        rows, _ = prepare(prefix()+[epoch(31, {'A': 30})])
        self.assertEqual(rows[-1]['feature_state'], 'CLEAN_PREFIX_UNVERIFIED')
        self.assertIsNone(rows[-1]['cn0_matched_drop_db'])
        self.assertEqual(rows[-1]['n_valid_signals'], 1)

    def test_paired_drop_not_difference_of_population_means(self):
        rows, _ = prepare(prefix()+[epoch(31, {'A': 30})], clean_status='DOCUMENTED_CLEAN')
        self.assertEqual(rows[-1]['cn0_matched_drop_db'], 10)
        self.assertEqual(rows[-1]['matched_baseline_coverage'], .5)

    def test_empty_received_epoch_not_zero_cno(self):
        rows, _ = prepare(prefix()+[epoch(31, {})], clean_status='DOCUMENTED_CLEAN')
        self.assertEqual(rows[-1]['n_valid_signals'], 0)
        self.assertIsNone(rows[-1]['cn0_mean_dbhz'])
        self.assertIsNone(rows[-1]['cn0_drop_fraction'])

    def test_gap_does_not_create_fake_empty_epochs(self):
        rows, _ = prepare(prefix()+[epoch(35, {'A': 40})])
        self.assertEqual(len(rows), 32)
        self.assertTrue(rows[-1]['gap_exceeds_contract'])

    def test_future_signal_has_no_retrospective_baseline(self):
        rows, ref = prepare(prefix()+[epoch(31, {'C': 45}), epoch(32, {'C': 20})], clean_status='DOCUMENTED_CLEAN')
        self.assertNotIn('C', ref['reference_values_dbhz'])
        self.assertEqual(rows[-1]['feature_state'], 'NO_MATCHED_BASELINE_SIGNALS')

    def test_exact_threshold_boundary_and_no_clipping_negative_drops(self):
        rows, _ = prepare(prefix()+[epoch(31, {'A': 35, 'B': 35})], clean_status='DOCUMENTED_CLEAN')
        self.assertEqual(rows[-1]['cn0_drop_fraction'], 0)
        self.assertEqual(rows[-1]['cn0_matched_drop_db'], 0)

    def test_prefix_invariance_when_future_changes(self):
        a, _ = prepare(prefix()+[epoch(31, {'A': 30}), epoch(32, {'A': 90})], mode='diagnostic_preview')
        b, _ = prepare(prefix()+[epoch(31, {'A': 30}), epoch(32, {'A': 1})], mode='diagnostic_preview')
        self.assertEqual(a[:-1], b[:-1])

    def test_insufficient_per_signal_baseline(self):
        data=[epoch(t, {'A': 40} if t < 24 else {}) for t in range(32)]
        rows, _ = prepare(data, clean_status='DOCUMENTED_CLEAN')
        self.assertEqual(rows[-1]['feature_state'], 'INSUFFICIENT_BASELINE')

    def test_duplicate_and_regressed_times_rejected(self):
        for second in (0, -1):
            with self.assertRaises(ValueError):prepare([epoch(0, {}),epoch(second, {})])

    def test_duplicate_signal_identity_rejected(self):
        e=epoch(0, {'A':40});e['signals'].append(dict(e['signals'][0]))
        with self.assertRaises(ValueError):prepare([e])

    def test_contaminated_prefix_is_not_admitted_even_in_preview(self):
        rows, _ = prepare(prefix()+[epoch(31, {'A': 30})], clean_status='KNOWN_CONTAMINATED', mode='diagnostic_preview')
        self.assertIsNone(rows[-1]['cn0_matched_drop_db'])

    def test_incomplete_epoch_never_becomes_zero_signal_observation(self):
        e=epoch(31, {});e['epoch_complete']=False
        rows, _ = prepare(prefix()+[e], clean_status='DOCUMENTED_CLEAN')
        self.assertIsNone(rows[-1]['n_valid_signals'])
        self.assertEqual(rows[-1]['feature_state'], 'INCOMPLETE_SOURCE_EPOCH')

    def test_cn0_presence_is_not_navigation_tracking_mask(self):
        e=epoch(31, {'A':35});e['signals'][0].update(cn0_available=True, measurement_valid=False)
        rows, _=prepare(prefix()+[e],clean_status='DOCUMENTED_CLEAN')
        self.assertEqual(rows[-1]['n_valid_signals'],1)

    def test_attrition_is_exposed_without_fabricated_cn0(self):
        rows, _=prepare(prefix()+[epoch(31,{})],mode='diagnostic_preview')
        self.assertEqual(rows[-1]['n_lost_baseline_signals'],2)
        self.assertEqual(rows[-1]['baseline_attrition_fraction'],1)
        self.assertIsNone(rows[-1]['cn0_drop_fraction'])
        self.assertEqual(rows[-1]['cn0_mean_reason'],'NO_VALID_SELECTED_SIGNALS')

    def test_preview_and_unadmitted_strict_are_rejected_by_consumer_gate(self):
        for mode in ['strict','diagnostic_preview']:
            rows,_=prepare(prefix()+[epoch(31,{'A':30})],mode=mode)
            with self.assertRaises(ValueError):require_scientific_admission(rows)


if __name__ == '__main__':unittest.main()
