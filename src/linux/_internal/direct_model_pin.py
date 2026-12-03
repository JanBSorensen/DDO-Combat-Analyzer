"""Verified, isolated Indra Direct v1.1.0 model (Windows and Linux).

The recognition-only decoder requires x/widths -> ids/conf/lengths. Indra
Full may install newer models in its shared cache; never use those without
verifying both files. Model weights are not part of the application release.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
import urllib.request
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE / 'Models' / 'Indra-Direct-v1.1.0'
REVISION = 'v1.1.0'
COMMIT = 'bd02167fdf2005a19962cc15188f8496a2c87d3b'
SOURCE = f'https://huggingface.co/datalab-to/indra-ocr/resolve/{COMMIT}/'
FILES = {
    'rec.onnx': (5042161, '475972a2710be4a3cbfeb2bc7f3624ffd563de07de42476fc7a290d4e1ece484'),
    'meta.json': (211869, '4ce4c94b46f5d644033c02e718322014ff4081270f385038c571912b56696339'),
}


def hash_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def verify(folder):
    folder = Path(folder)
    for name, (size, digest) in FILES.items():
        p = folder / name
        if p.stat().st_size != size:
            raise ValueError(f'{name}: incorrect file size (expected {size})')
        if hash_file(p) != digest:
            raise ValueError(f'{name}: SHA-256 does not match Indra Direct {REVISION}')
    obj = json.loads((folder / 'meta.json').read_text(encoding='utf-8'))
    vocab = obj['vocab']
    if isinstance(vocab, str):
        vocab = json.loads(vocab)
    if not (isinstance(vocab['chars'], list) and len(vocab['chars']) > 1
            and int(vocab['blank']) == 0 and int(obj.get('rec_height', 32)) > 0):
        raise ValueError('Pinned metadata does not have the expected CTC vocabulary')
    return folder


def is_valid(folder):
    try:
        verify(folder)
        return True
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return False


@lru_cache(maxsize=8)
def _cached_valid(folder, signature):
    return is_valid(folder)


def find():
    # Only the isolated directory is eligible at runtime. Cache readiness,
    # not model initialization: the recognizer verifies the actual files.
    try:
        signature = tuple((st.st_size, st.st_mtime_ns, st.st_ctime_ns)
                          for st in ((MODEL_DIR / name).stat() for name in FILES))
    except OSError:
        return None
    return MODEL_DIR if _cached_valid(MODEL_DIR, signature) else None


def download(name, dest):
    size_expected, hash_expected = FILES[name]
    h = hashlib.sha256()
    size = 0
    print('Downloading pinned Indra Direct:', SOURCE + name, flush=True)
    req = urllib.request.Request(SOURCE + name, headers={
        'User-Agent': 'DDO-Combat-Analyzer-Indra-Direct/2.0'})
    with urllib.request.urlopen(req, timeout=40) as reader, dest.open('xb') as f:
        while True:
            chunk = reader.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > size_expected:
                raise ValueError(f'{name}: response larger than expected')
            h.update(chunk)
            f.write(chunk)
    if size != size_expected or h.hexdigest() != hash_expected:
        raise ValueError(f'{name}: download failed size/SHA-256 verification; rejected')
    print(f'{name}: {size} bytes; verified SHA-256 {h.hexdigest()}', flush=True)


def prepare(candidates):
    """Copy a verified pair or download it; never modify shared OCR caches."""
    if is_valid(MODEL_DIR):
        return MODEL_DIR
    MODEL_DIR.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.indra-direct-', dir=MODEL_DIR.parent))
    quarantined = None
    try:
        source = None
        for candidate in candidates:
            p = Path(candidate)
            if not (p / 'rec.onnx').is_file():
                continue
            try:
                verify(p)
            except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
                print(f'Skipping incompatible model {p}: {exc}', flush=True)
                continue
            source = p
            break
        if source is not None:
            print('Copying verified Indra v1.1.0 model from:', source, flush=True)
            for name in FILES:
                shutil.copyfile(source / name, stage / name)
            for name in ('LICENSE', 'LICENSE.txt'):
                if (source / name).is_file():
                    shutil.copyfile(source / name, stage / name)
        else:
            for name in FILES:
                download(name, stage / name)
        verify(stage)
        (stage / 'MODEL_SOURCE.txt').write_text(
            f'Source: {SOURCE}\nRelease: {REVISION}\nSnapshot: {COMMIT}\n'
            'Model license: see upstream model repository (modified OpenRAIL-M).\n'
            f'License/source: https://huggingface.co/datalab-to/indra-ocr/tree/{COMMIT}\n'
            'Both model and metadata SHA-256 verified.\n', encoding='utf-8')
        if MODEL_DIR.exists():
            if is_valid(MODEL_DIR):
                return MODEL_DIR
            quarantined = MODEL_DIR.with_name(MODEL_DIR.name + '.rejected-' + str(time.time_ns()))
            MODEL_DIR.rename(quarantined)
        try:
            stage.rename(MODEL_DIR)
        except BaseException:
            if quarantined is not None and not MODEL_DIR.exists():
                quarantined.rename(MODEL_DIR)
            raise
        verify(MODEL_DIR)
        _cached_valid.cache_clear()
        print('Indra Direct v1.1.0 installed and verified:', MODEL_DIR, flush=True)
        return MODEL_DIR
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def check_session(session):
    """Reject an incompatible API at initialization, not on the first row."""
    in_map = {n.name: n for n in session.get_inputs()}
    out_map = {n.name: n for n in session.get_outputs()}
    if set(in_map) != {'x', 'widths'} or not {'ids', 'conf', 'lengths'} <= set(out_map):
        raise ValueError('Incompatible Indra Direct ONNX API: expected inputs x, widths '
                         'and outputs ids, conf, lengths; got inputs '
                         f'{list(in_map)} and outputs {list(out_map)}')
    if in_map['x'].type != 'tensor(float)' or in_map['widths'].type != 'tensor(int64)':
        raise ValueError('Incompatible Indra Direct input data types')
    if len(in_map['x'].shape) != 4 or len(in_map['widths'].shape) != 1:
        raise ValueError('Incompatible Indra Direct input tensor ranks')
