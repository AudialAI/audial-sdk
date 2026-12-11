"""Example: Vocal to Vocal, your recording sung or spoken again in another voice.

The voice is always one you supply. consent=True confirms: "This is my voice,
or I have permission from the person whose voice it is."
"""
import audial

# A dry sung vocal in the voice of another recording
result = audial.vox2vox(
    "path/to/my_take.wav",
    "path/to/voice.wav",
    consent=True,
)
print(f"Vocal: {result['vocal']}")
print(f"Pitch shift applied: {result['pitch_shift_applied']} semitones")

# A recording with music in it: the vocal is separated first, converted, and
# put back over the music as a second file
# result = audial.vox2vox(
#     "path/to/my_song.wav",
#     "path/to/voice.wav",
#     consent=True,
#     separate=True,
# )
# print(f"With music: {result['mix']}")

# Speech, or a new take of the same recording (change the seed)
# result = audial.vox2vox("path/to/line.wav", "path/to/voice.wav", consent=True,
#                         mode="speech", seed=7)

for warning in result["warnings"]:
    print(f"Note: {warning}")
