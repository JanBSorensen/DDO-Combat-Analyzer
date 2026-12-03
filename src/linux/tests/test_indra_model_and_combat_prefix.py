"""Regression tests for the real Indra 1.2 model mismatch and Combat prefix."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '_internal'))
import direct_model_pin as pin
from direct_indra_onnx import find_model_dir
from live_process_health import failure_budget, exit_description
from attack_crit_integrity import live_attack_start, NEW_COMBAT
from damage_row_parser import COMBAT_START_RE
from process_latest import reassemble_wrapped_combat_messages, parse_attack_crit_events


class PinTests(unittest.TestCase):
    def test_isolated_copy_and_reject_bad_model(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            wrong, right, dest = (root / n for n in ('wrong', 'right', 'isolated'))
            meta = json.dumps({'vocab': {'chars': ['a', 'b'], 'blank': 0},
                               'rec_height': 32}).encode()
            model = b'test model'
            files = {name: (len(data), hashlib.sha256(data).hexdigest())
                     for name, data in [('rec.onnx', model), ('meta.json', meta)]}
            for p in (wrong, right, dest):
                p.mkdir()
                (p / 'rec.onnx').write_bytes(model if p == right else b'wrong file')
                (p / 'meta.json').write_bytes(meta)
            with patch.object(pin, 'MODEL_DIR', dest), patch.object(pin, 'FILES', files):
                pin._cached_valid.cache_clear()
                self.assertIsNone(find_model_dir())
                self.assertFalse(pin.is_valid(wrong))
                self.assertTrue(pin.is_valid(right))
                with patch.object(pin, 'download', side_effect=AssertionError('unexpected download')):
                    self.assertEqual(pin.prepare([wrong, right]), dest)
                self.assertEqual(find_model_dir(), dest)
                self.assertEqual((wrong / 'rec.onnx').read_bytes(), b'wrong file')
                self.assertEqual((right / 'rec.onnx').read_bytes(), model)
                self.assertEqual(len(list(root.glob('isolated.rejected-*'))), 1)
                (dest / 'meta.json').write_bytes(meta + b'!')
                self.assertIsNone(find_model_dir())
                pin._cached_valid.cache_clear()

    def test_failed_download_preserves_existing_model(self):
        with tempfile.TemporaryDirectory() as root:
            dest = Path(root) / 'isolated'
            dest.mkdir()
            (dest / 'rec.onnx').write_bytes(b'old')
            with patch.object(pin, 'MODEL_DIR', dest), patch.object(
                    pin, 'download', side_effect=ValueError('bad checksum')):
                with self.assertRaisesRegex(ValueError, 'bad checksum'):
                    pin.prepare([])
                self.assertEqual((dest / 'rec.onnx').read_bytes(), b'old')
                self.assertEqual(list(Path(root).glob('.indra-direct-*')), [])

    def test_onnx_contract(self):
        node = SimpleNamespace
        inputs = [node(name='x', type='tensor(float)', shape=[None, 1, 32, None]),
                  node(name='widths', type='tensor(int64)', shape=[None])]
        def session(names):
            return node(get_inputs=lambda: inputs,
                        get_outputs=lambda: [node(name=n) for n in names])
        pin.check_session(session(['ids', 'conf', 'lengths']))
        with self.assertRaisesRegex(ValueError, 'conf'):
            pin.check_session(session(['ids', 'lengths']))


class LiveHealthTests(unittest.TestCase):
    def test_restart_budget(self):
        recent, blocked = failure_budget([], 10)
        self.assertFalse(blocked)
        recent, blocked = failure_budget(recent, 11)
        self.assertFalse(blocked)
        recent, blocked = failure_budget(recent, 12)
        self.assertTrue(blocked)
        recent, blocked = failure_budget(recent, 80)
        self.assertFalse(blocked)
        self.assertEqual(recent, [80])
        self.assertEqual(exit_description(-1073741819), 'exit=-1073741819 (0xC0000005)')


class CombatPrefixTests(unittest.TestCase):
    def test_actual_indra_full_prefix_with_wrap(self):
        rows = [
            '¡Combat): You attack Cannon. You roll a 15',
            '|(+181): you critical hit!',
            '¡Combat): You roll to confirm a critical on Cannon.',
            '|You roll a 14 (+206): Critical Hit!',
            '¡Combat): You hit Cannon for 1,234 points of bludgeon damage.',
            '{Combat): You attack Cannon. You roll a 10 (+181): you hit!',
            'Combat): You attack Cannon. You roll a 1 (+181): you miss!',
        ]
        self.assertEqual(sum(map(live_attack_start, rows)), 3)
        for row in (rows[0], rows[2], rows[4]):
            self.assertTrue(NEW_COMBAT.match(row))
            self.assertTrue(COMBAT_START_RE.match(row))
        self.assertFalse(live_attack_start(rows[2]))
        self.assertFalse(live_attack_start('¡Combat): You sneak attack Cannon for 10 points of damage.'))
        self.assertFalse(NEW_COMBAT.match(rows[1]))
        messages, times, source = reassemble_wrapped_combat_messages(
            rows, [1.0, 1.0, 1.1, 1.1, 1.2, 1.3, 1.4])
        self.assertEqual(len(messages), 5)
        self.assertEqual(source, [1, 3, 5, 6, 7])
        attacks, confirms = parse_attack_crit_events(messages, times, source)
        self.assertEqual(len(attacks), 3)
        self.assertEqual(len(confirms), 1)
        self.assertEqual(confirms[0]['outcome'], 'confirmed')
        self.assertEqual(confirms[0]['linked_attack_line'], attacks[0]['line'])


if __name__ == '__main__':
    unittest.main()
