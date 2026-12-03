"""Local speech capture with explicit wake gating and a bounded command window."""
from __future__ import annotations

import json
import logging
import queue
import time
from contextlib import contextmanager
from command_router import wake_command

LOG = logging.getLogger(__name__)


def offer_audio(chunks, data):
    """Keep the most recent audio if processing briefly falls behind."""
    try:
        chunks.put_nowait(bytes(data))
    except queue.Full:
        try:
            chunks.get_nowait()
        except queue.Empty:
            pass
        try:
            chunks.put_nowait(bytes(data))
        except queue.Full:
            pass


@contextmanager
def open_input(sd, device, callback):
    """Prefer the native device format; try 16 kHz/48 kHz/44.1 kHz if necessary."""
    info = sd.query_devices(device, 'input')
    rates = dict.fromkeys((int(info['default_samplerate']), 16000, 48000, 44100))
    stream = None
    last = None
    for rate in rates:
        if rate < 16000:
            continue
        candidate = None
        try:
            sd.check_input_settings(device=device, channels=1, dtype='int16', samplerate=rate)
            candidate = sd.RawInputStream(samplerate=rate, blocksize=max(800, rate // 10),
                                          device=device, dtype='int16', channels=1, callback=callback)
            candidate.start()
        except Exception as exc:
            last = exc
            if candidate is not None:
                candidate.close()
            continue
        stream = candidate
        break
    if stream is None:
        raise RuntimeError(f'No supported microphone format: {last}')
    try:
        yield rate
    finally:
        stream.close()


def capture_command(recognizer, chunks, cancel, closed, deadline, report, clock=time.monotonic, rate=None):
    """Ignore unrelated utterances without reopening the microphone.

    Return (recognized phrase, accepted command), or None. Never execute a partial
    result, including on cancellation or timeout. If speech begins in time, allow
    a short grace period for the recognizer to finalize it.
    """
    # JARVIS_TRACK_LANGUAGE_V5
    from jarvis_track_language import AudioTail, correction
    # JARVIS_LIVE_CONVERSATION_1
    from command_router import WAKE, is_interrupt
    # JARVIS_QUAIL_PILOT_1
    from jarvis_quail import create_filter
    quail = create_filter(rate)
    tail = AudioTail(rate) if rate else None
    if tail is not None:
        recognizer.SetWords(True)
    # JARVIS_VOICE_INTELLIGENCE_1
    from jarvis_voice_intelligence import VoicePass
    voice = VoicePass(rate, cancel, closed)
    armed = deadline is not None
    grace = None
    last_partial = ''
    while not cancel.is_set() and not closed.is_set():
        now = clock()
        if deadline is not None and now >= (grace or deadline):
            return None
        try:
            data = chunks.get(timeout=0.15)
        except queue.Empty:
            continue
        if cancel.is_set() or closed.is_set():
            return None
        voice.push(data)
        if quail is not None:
            data = quail.process(data)
            if not data:
                continue
        if tail is not None:
            tail.push(data)
        if recognizer.AcceptWaveform(data):
            details = json.loads(recognizer.Result())
            raw = details.get('text', '').strip()
            last_partial = ''
            if not raw:
                continue
            # Strict wake gate: no old alias can wake the dormant session.
            if not armed and not WAKE.match(raw):
                continue
            command = wake_command(raw, armed)
            if command is not None:
                report('recognition', raw)
                # Stop never waits for Whisper or owner verification. It grants no action rights.
                if is_interrupt(command) or is_interrupt(raw):
                    return raw, 'хватит'
                if not voice.check(command, details):
                    if cancel.is_set() or closed.is_set():
                        return None
                    report('recognition', 'Голос не подтверждён. Повтори команду или проверь профиль.')
                    continue
                if cancel.is_set() or closed.is_set():
                    return None
                corrected = correction(command, raw, details, tail)
                command = voice.refine(command, corrected, raw, details, tail)
                if cancel.is_set() or closed.is_set():
                    return None
                # JARVIS_LIVE_PLUS_1
                from voice_live import refine as live_refine
                command = live_refine(command, raw, details, tail, rate, armed, cancel, closed)
                if cancel.is_set() or closed.is_set():
                    return None
                return raw, command
        else:
            partial = json.loads(recognizer.PartialResult()).get('partial', '').strip()
            if partial and armed and grace is None and clock() < deadline:
                grace = deadline + 5.0
            if partial != last_partial:
                last_partial = partial
                if partial and (armed or WAKE.match(partial)):
                    report('partial', partial)
    return None
