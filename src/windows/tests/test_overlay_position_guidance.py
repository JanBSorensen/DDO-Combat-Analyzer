"""Check the positioning confirmation without starting Tk or DDO."""
import ast
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call

GUI = Path(__file__).resolve().parents[1] / '_internal' / 'DDO Combat Analyzer.pyw'


class OverlayPositionGuidanceTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(GUI.read_text(encoding='utf-8'))
        method = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef) and n.name == 'position_overlay')
        guidance = next(n for n in tree.body if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == 'DDO_WINDOW_MODE_GUIDANCE'
                                for t in n.targets))
        self.events = Mock()
        self.gui = Mock(proc=None, setup_chain_active=False,
                        _advanced_settings_open=True)
        self.gui.start_subprocess = self.events.start_subprocess
        self.events.dialog.askokcancel.return_value = True
        self.namespace = {
            'find_ddo_window': lambda: True,
            'messagebox': self.events.dialog,
            'focus_ddo': self.events.focus_ddo,
            'HERE': GUI.parent,
            'sys': sys,
        }
        exec(compile(ast.Module(body=[guidance, method], type_ignores=[]),
                     str(GUI), 'exec'), self.namespace)

    def test_manual_position_warns_before_focusing_ddo(self):
        self.namespace['position_overlay'](self.gui)
        args, kwargs = self.events.dialog.askokcancel.call_args
        self.assertIn('Windowed or Windowed Fullscreen', args[1])
        self.assertIn('Fullscreen (exclusive)', args[1])
        self.assertIn('flash and disappear', args[1])
        self.assertIs(kwargs['parent'], self.gui.advanced_window)
        self.assertEqual(self.events.mock_calls, [
            call.dialog.askokcancel(*args, **kwargs),
            call.focus_ddo(),
            call.start_subprocess([sys.executable, str(GUI.parent / 'overlay_positioner.py')],
                                  'position', stdin_pipe=False),
        ])

    def test_cancel_does_not_launch_positioner(self):
        self.events.dialog.askokcancel.return_value = False
        self.namespace['position_overlay'](self.gui)
        self.events.focus_ddo.assert_not_called()
        self.events.start_subprocess.assert_not_called()

    def test_first_run_guide_contains_warning_and_does_not_repeat_dialog(self):
        tree = ast.parse(GUI.read_text(encoding='utf-8'))
        guide = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                     and n.name == 'show_first_run_guide_if_needed')
        self.assertTrue(any(isinstance(n, ast.Name) and n.id == 'DDO_WINDOW_MODE_GUIDANCE'
                            for n in ast.walk(guide)))
        self.gui.setup_chain_active = True
        self.namespace['position_overlay'](self.gui)
        self.events.dialog.askokcancel.assert_not_called()
        self.events.focus_ddo.assert_called_once()
        self.events.start_subprocess.assert_called_once()


if __name__ == '__main__':
    unittest.main()
