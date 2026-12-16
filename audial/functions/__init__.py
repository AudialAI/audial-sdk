"""
Core functions for the Audial SDK.
"""

from audial.functions.stem_split import stem_split
from audial.functions.analyze import analyze
from audial.functions.segment import segment
from audial.functions.audio_features import audio_features
from audial.functions.tags import tags
from audial.functions.lyrics import lyrics
from audial.functions.master import master
from audial.functions.samples import generate_samples
from audial.functions.midi import generate_midi
from audial.functions.sound2vital import sound2vital
from audial.functions.sound2serum import sound2serum
from audial.functions.text2vox import text2vox
from audial.functions.vox2vox import vox2vox
from audial.functions.mashup import mashup, mashup_export

__all__ = [
    "stem_split",
    "analyze",
    "segment",
    "audio_features",
    "tags",
    "lyrics",
    "master",
    "generate_samples",
    "generate_midi",
    "sound2vital",
    "sound2serum",
    "text2vox",
    "vox2vox",
    "mashup",
    "mashup_export",
]