"""Segment microphone PCM without another neural model; pass finished utterances to Gemma."""
from array import array
from collections import deque
import io
import json
import math
import sys
import wave


class Segment:
    def __init__(self, transcribe, rate, grammar=None):
        self.transcribe = transcribe
        self.rate = int(rate)
        self.grammar = set(json.loads(grammar)) if grammar else None
        self.pre = deque()
        self.pre_n = 0
        self.buf = bytearray()
        self.quiet = self.voiced = 0
        self.noise = 65.
        self.last = ''
        self.total = 0
        self.span = None

    def SetWords(self, enabled):
        pass

    def PartialResult(self):
        return json.dumps({'partial':'…' if self.buf else ''})

    def Result(self):
        bounds = [{'start':self.span[0], 'end':self.span[1], 'word':self.last}] if self.last and self.span else []
        return json.dumps({'text':self.last, 'result':bounds})

    def FinalResult(self):
        if self.buf:
            self.finish()
        return self.Result()

    def finish(self):
        raw = bytes(self.buf)
        self.span = ((self.total - len(raw)//2) / self.rate, (self.total - self.quiet) / self.rate)
        voiced = self.voiced
        self.buf.clear()
        self.quiet = self.voiced = 0
        self.pre.clear()
        self.pre_n = 0
        self.last = ''
        if voiced < self.rate * .18:
            return False
        out = io.BytesIO()
        with wave.open(out, 'wb') as wav:
            wav.setparams((1,2,self.rate,0,'NONE','not compressed'))
            wav.writeframes(raw)
        txt = self.transcribe(out.getvalue()).strip().strip('«»".!?').lower()
        if self.grammar and txt not in self.grammar:
            txt = ''
        self.last = txt
        return bool(txt)

    def AcceptWaveform(self, pcm):
        pcm = bytes(pcm)
        samples = array('h')
        samples.frombytes(pcm)
        if sys.byteorder == 'big':
            samples.byteswap()
        if not samples:
            return False
        self.total += len(samples)
        rms = math.sqrt(sum(x*x for x in samples) / len(samples))
        active = rms > max(160, min(1600, self.noise * 3.2))
        if not self.buf:
            if not active:
                self.noise = .96*self.noise + .04*rms
                self.pre.append(pcm)
                self.pre_n += len(pcm)
                while self.pre and self.pre_n > self.rate * .5:
                    self.pre_n -= len(self.pre.popleft())
                return False
            self.buf.extend(b''.join(self.pre))
        self.buf.extend(pcm)
        if active:
            self.quiet = 0
            self.voiced += len(samples)
        else:
            self.quiet += len(samples)
        if self.quiet >= self.rate * .55 or len(self.buf) >= self.rate * 2 * 24:
            return self.finish()
        return False
