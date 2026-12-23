"""Example: Sing over your own beat.

Give your instrumental, the lyrics and a style. You get your beat back
untouched with the vocals on it, and the vocal alone. The beat must be 30 s to
6 min long. Only use a beat you have the rights to.
"""
import audial

result = audial.add_vocals(
    "path/to/beat.mp3",
    "I walk the line between the night and day\nAnd every road leads back to you",
    prompt="warm soul, female",
    vocal_language="en",
)

print(f"Beat with vocals: {result['mix']}")
print(f"Vocal alone: {result['vocal']}")
print(f"Tempo: {result['bpm']} BPM; key: {result['key']}")
for note in result["warnings"]:
    print(f"Note: {note}")

# An Ableton Live project of the run: the beat and the vocals on their own tracks (free).
project = audial.mashup_export(result["exe_id"])
print(f"Ableton project: {project['ableton_project']}")
