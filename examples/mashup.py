"""Example: Mix two songs into one: song A's beat under song B's vocal.

Only use songs you have the rights to. Each must be longer than 30 seconds and
at most 10 minutes. A mashup costs 4 credits; the Ableton project is free.
"""
import audial

result = audial.mashup(
    "path/to/beat.mp3",   # song A: gives the beat
    "path/to/vocal.mp3",  # song B: gives the vocal
    ableton_project=True,
)

print(f"Mashup: {result['mashup']}")
print(f"Song B's vocal: {result.get('vocal')}")
print(f"Tempo: {result['tempo']['bpm']} BPM; keys: {result['key']}")
for note in result["warnings"]:
    print(f"Note: {note}")
print(f"Ableton project: {result.get('ableton_project') or result.get('ableton_project_error')}")
