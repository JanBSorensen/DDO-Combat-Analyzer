"""Low-overhead continuous live process diagnostics, shared across platforms."""
from __future__ import annotations

import datetime
import os
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG = HERE / 'continuous_live.log'
MAX_LOG_SIZE = 2 * 1024 * 1024
RESTART_WINDOW = 60.0
RESTART_LIMIT = 3


def note(message):
    try:
        with LOG.open('a', encoding='utf-8', errors='backslashreplace') as f:
            stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds')
            f.write(f'[{stamp}] GUI pid={os.getpid()} {message}\n')
    except OSError:
        pass


def note_exception(stage):
    note(stage + '\n' + traceback.format_exc())


def open_console():
    # Only rotate before spawning a new helper, when no prior helper is
    # expected to have the file open. No per-frame diagnostics.
    try:
        if LOG.stat().st_size > MAX_LOG_SIZE:
            LOG.replace(LOG.with_suffix('.log.1'))
    except OSError:
        pass
    return LOG.open('ab', buffering=0)


def exit_description(code):
    if code is None:
        return 'still running'
    return f'exit={code} (0x{code & 0xffffffff:08X})'


def failure_budget(previous, now=None):
    """Block after three unexpected exits or launch failures within 60 s."""
    now = time.monotonic() if now is None else now
    recent = [t for t in previous if 0 <= now - t <= RESTART_WINDOW]
    recent.append(now)
    return recent, len(recent) >= RESTART_LIMIT
