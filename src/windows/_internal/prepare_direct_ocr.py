"""Prepare the verified recognition-only model separately from Indra Full."""
from __future__ import annotations

import importlib
import importlib.util
import subprocess
import sys

from direct_indra_onnx import DirectIndraRecognizer, candidate_model_dirs
from direct_model_pin import prepare, REVISION


def main(install_runtime=False):
    if install_runtime and importlib.util.find_spec('onnxruntime') is None:
        print('Installing missing ONNX Runtime for Direct OCR...', flush=True)
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
                        'onnxruntime>=1.19,<2'], check=True, timeout=360)
        importlib.invalidate_caches()
    import onnxruntime as ort
    folder = prepare(candidate_model_dirs())
    engine = DirectIndraRecognizer(threads=2, model_dir=folder)
    print('Indra Direct {} ready (height={}, window={}, vocabulary={}; ORT={})'.format(
        REVISION, engine.height, engine.window, len(engine.tokens), ort.__version__), flush=True)


if __name__ == '__main__':
    main(install_runtime='--install-runtime' in sys.argv)
