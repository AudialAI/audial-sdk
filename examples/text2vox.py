"""Example: Sing lyrics in the timbre of a reference voice clip.

A render uses 2 credits. On the free runs the melody may be up to 30 seconds long
(see Credits and Free Runs in API_DOCUMENTATION.md).
Exactly one of midi_file / melody_audio_file must be given.
"""
import audial

# Driven by a MIDI file
result = audial.text2vox(
    reference_file="path/to/voice_clip.wav",
    lyrics="la la la la",
    midi_file="path/to/melody.mid",
)
print(f"Generated files: {list(result['files']['files'].keys())}")

# Driven by melody audio instead. Per-note lyrics count syllables against MIDI
# notes, so they need midi_file; with melody audio the lyrics are plain text and
# lyrics_mode stays "auto" (per_note, strict_pitch and no_pitch_bends are refused).
# result = audial.text2vox(
#     reference_file="path/to/voice_clip.wav",
#     lyrics="la la la la",
#     melody_audio_file="path/to/melody.wav",
# )

metadata = result.get("metadata")
if metadata:
    print(f"Duration: {metadata.get('duration_s')}s, sample rate: {metadata.get('sample_rate')}")
