"""Optional local microphone enhancement. No downloads or recordings during capture."""
from __future__ import annotations

import functools
import json
import logging
import os
from pathlib import Path

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
MODEL_ID = 'quail-vf-2.3-l-16khz'
CONFIG = ROOT / 'jarvis_quail_config.json'


def enabled():
    return os.getenv('JARVIS_QUAIL', '1').strip().lower() not in ('0', 'false', 'off', 'no')


def strength():
    try:
        value = float(os.getenv('JARVIS_QUAIL_LEVEL', '0.8'))
        if 0 <= value <= 1:
            return value
    except ValueError:
        pass
    return 0.8


@functools.lru_cache(maxsize=2)
def _load_model(path):
    import aic_sdk as aic
    return aic.Model.from_file(str(path))


def _processor(model, rate, key):
    import aic_sdk as aic
    cfg = aic.ProcessorConfig.optimal(model, sample_rate=int(rate))
    proc = aic.Processor(model, key, cfg, otel_config=aic.OtelConfig(enable=False))
    proc.get_context().set_parameter(aic.ProcessorParameter.EnhancementLevel, strength())
    return proc, int(cfg.block_size)


class PcmFilter:
    def __init__(self, proc, frames):
        import numpy as np
        self.np = np
        self.proc = proc
        self.block_bytes = int(frames) * 2
        if self.block_bytes <= 0:
            raise ValueError('invalid block size')
        self.pending = b''
        self.disabled = False

    def process(self, data):
        data = bytes(data)
        if self.disabled:
            return data
        merged = self.pending + data
        try:
            end = len(merged) // self.block_bytes * self.block_bytes
            if not end:
                self.pending = merged
                return b''
            out = bytearray()
            np = self.np
            for start in range(0, end, self.block_bytes):
                block = np.frombuffer(merged[start:start+self.block_bytes], dtype='<i2').astype(np.float32) / 32768.0
                cleaned = np.asarray(self.proc.process(block), dtype=np.float32)
                if cleaned.shape != block.shape or not np.isfinite(cleaned).all():
                    raise ValueError('unexpected audio output')
                out.extend(np.clip(np.rint(cleaned * 32768.0), -32768, 32767).astype('<i2').tobytes())
            self.pending = merged[end:]
            return bytes(out)
        except Exception as exc:
            # No repeated attempts or dropped input when enhancement fails.
            self.disabled = True
            self.pending = b''
            self.proc = None
            LOG.warning('Quail bypass after processing failure: %s', type(exc).__name__)
            return merged


def create_filter(rate):
    if not rate or not enabled():
        return None
    key = os.getenv('AIC_SDK_LICENSE', '').strip()
    if not key:
        return None
    try:
        conf = json.loads(CONFIG.read_text(encoding='utf-8'))
        if conf.get('model_id') != MODEL_ID:
            raise ValueError('unexpected model id')
        path = (ROOT / conf['model_path']).resolve()
        if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
            raise ValueError('missing model file')
        model = _load_model(str(path))
        proc, frames = _processor(model, rate, key)
        result = PcmFilter(proc, frames)
        LOG.info('Quail Voice Focus enabled: %s Hz, %s frames', rate, frames)
        return result
    except Exception as exc:
        # Never include the license or SDK exception body in logs.
        LOG.warning('Quail unavailable, using original microphone audio: %s', type(exc).__name__)
        return None
