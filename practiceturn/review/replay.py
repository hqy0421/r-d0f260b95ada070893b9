"""Historical take review and deterministic partner cue audio."""

import io
import math
import struct
import wave


def find_event(room, event_id):
    for take in room["takes"]:
        for event in take["events"]:
            if event["id"] == event_id:
                return event
    raise KeyError(event_id)


def review(room, audio_events):
    return [
        {"number": take["number"], "status": take["status"], "entries": [
            dict(event, audio="cue" if event["kind"] == "partner"
                 else "recording" if event["id"] in audio_events else None)
            for event in take["events"]
        ]}
        for take in room["takes"]
    ]


def cue_audio(event):
    """Produce two reference pitches and a beat per phrase character."""
    words = event["hint"] or event["text"]
    rate = 8000
    beats = min(max(len(words), 2), 12)
    first_pitch = 330 + sum(map(ord, event["line_id"])) % 7 * 30
    accent = 48 + sum(map(ord, words)) % 96
    frames = bytearray()
    for beat in range(beats):
        pitch = first_pitch + (accent if beat == 0 else 0)
        for sample in range(rate // 8):
            envelope = min(sample / 50, 1.0, max(0, (650 - sample) / 100))
            value = round(4200 * envelope * math.sin(2 * math.pi * pitch * sample / rate))
            frames.extend(struct.pack("<h", value))
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(frames)
    return output.getvalue()
