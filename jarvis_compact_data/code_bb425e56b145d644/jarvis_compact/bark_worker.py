"""Private offline worker for a single Bark Small checkpoint."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import sys
import wave

BARK_REV = '1dbd7a128513b8ae4a4e2130fed57b7ac9da5bcd'
PRESET = 'v2/ru_speaker_0'


def phrases(text, limit=120):
    result = []
    rest = text.strip()
    while len(rest) > limit:
        window = rest[:limit + 1]
        marks = list(re.finditer(r'(?<=[.!?…])\s+|(?<=[,;:])\s+', window))
        end = marks[-1].start() if marks else window.rfind(' ')
        end = end if end > 0 else limit
        result.append(rest[:end])
        rest = rest[end:].lstrip()
    if rest:
        result.append(rest)
    return result


class AudioModel:
    def __init__(self, path, cpu=False):
        import torch
        from transformers import BarkModel, BarkProcessor
        self.torch = torch
        self.gpu = torch.cuda.is_available() and not cpu
        if self.gpu and torch.cuda.get_device_capability()[0] < 6:
            self.gpu = False
        self.processor = BarkProcessor.from_pretrained(path, local_files_only=True)
        self.model = BarkModel.from_pretrained(
            path, local_files_only=True, weights_only=True,
            torch_dtype=torch.float16 if self.gpu else torch.float32,
            low_cpu_mem_usage=True, attn_implementation='eager').eval()
        if self.gpu:
            self.model.enable_cpu_offload()
        else:
            torch.set_num_threads(max(1, min(6, (os.cpu_count() or 2) // 2)))
        self.rate = int(self.model.generation_config.sample_rate)
        self.device = 'cuda:0' if self.gpu else 'cpu'
        # Explicit arrays avoid the processor's built-in remote lookup for a preset.
        import numpy as np
        self.preset = {k: np.load(Path(path) / 'speaker_embeddings' / (PRESET + '_' + k + '.npy'),
                                  allow_pickle=False) for k in ('semantic_prompt','coarse_prompt','fine_prompt')}

    def clip(self, prompt, speech):
        import numpy as np
        inputs = self.processor(text=prompt, voice_preset=self.preset if speech else None,
                                return_tensors='pt')
        for key in list(inputs):
            inputs[key] = inputs[key].to(self.device)
        with self.torch.inference_mode():
            audio = self.model.generate(**inputs, do_sample=True)
        values = audio.detach().float().cpu().numpy().reshape(-1)
        if (len(values) < self.rate // 10 or not np.isfinite(values).all()
                or np.max(np.abs(values)) < 0.0001):
            raise ValueError('Модель вернула пустой или неслышимый звук.')
        return (np.clip(values, -1, 1) * 32767).astype('<i2').tobytes()


def render(model, req):
    kind = req['kind']
    text = req['text'].strip()
    if kind not in ('speech','music','sound') or not text or len(text) > 16000:
        raise ValueError('Проверь тип запроса и длину текста.')
    seconds = float(req.get('seconds', 10))
    if not 0.1 <= seconds <= 600:
        raise ValueError('Длительность должна быть от 0,1 до 600 секунд.')
    with wave.open(str(req['out']), 'wb') as out:
        out.setparams((1, 2, model.rate, 0, 'NONE', 'not compressed'))
        if kind == 'speech':
            for index, phrase in enumerate(phrases(text)):
                if index:
                    out.writeframes(b'\x00\x00' * (model.rate // 10))
                out.writeframes(model.clip(phrase, True))
        else:
            # One stochastic generation per clip. No music overlays, loops or MIDI.
            prompt = ('♪ [instrumental music: ' + text[:360] + '] ♪' if kind == 'music'
                      else '[' + text[:360] + ']')
            remaining = round(seconds * model.rate)
            while remaining > 0:
                pcm = model.clip(prompt, False)[:remaining * 2]
                if not pcm:
                    raise ValueError('Пустой звуковой фрагмент.')
                out.writeframes(pcm)
                remaining -= len(pcm) // 2
        return out.getnframes() / model.rate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('model', type=Path)
    args = parser.parse_args()
    model = None
    wire = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        for line in sys.stdin:
            try:
                req = json.loads(line)
                if model is None:
                    model = AudioModel(args.model)
                try:
                    duration = render(model, req)
                except (RuntimeError, ValueError) as fault:
                    recover = model.gpu and any(key in str(fault).lower() for key in
                          ('cuda','out of memory','half','probability tensor','неслышимый','non-finite'))
                    if not recover:
                        raise
                else:
                    recover = False
                if recover:
                    # Release the failed model and exception frames before allocating CPU weights.
                    import gc
                    import torch
                    model = None
                    gc.collect()
                    torch.cuda.empty_cache()
                    model = AudioModel(args.model, cpu=True)
                    duration = render(model, req)
                response = {'ok': True, 'seconds': duration, 'device': model.device}
            except Exception as exc:
                import traceback
                traceback.print_exc(file=sys.stderr)
                response = {'ok': False, 'error': str(exc) or type(exc).__name__}
            print(json.dumps(response, ensure_ascii=True), flush=True, file=wire)


if __name__ == '__main__':
    main()
