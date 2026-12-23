"""
add_vocals for the Audial SDK.

Add Vocals: you give your own instrumental (the beat), lyrics and a style, and
get the beat back untouched with vocals sung over it, plus the vocal alone.
"""

import os
import re
from typing import Any, Callable, Dict, List, Optional

from audial import warmup as warmup_module
from audial.api.constants import (
    ADD_VOCALS_DEFAULT_MAX_WAIT,
    EXECUTION_STATE_COMPLETED,
    EXECUTION_STATE_FAILED,
    MASHUP_DEFAULT_POLL_INTERVAL,
    MASHUP_FORMATS,
)
from audial.api.exceptions import AudialAPIError, AudialError
from audial.api.proxy import AudialProxy
from audial.functions.mashup import (
    EXECUTION_STATE_CANCELLED,
    _failure,
    _poll,
    _run_of,
    _song,
    _summary,
)
from audial.utils.config import get_results_folder
from audial.utils.file_utils import download_file

# What each stage of an Add Vocals run means, for the progress line.
_STAGES = {
    "generating": "writing and singing the vocals",
    "preparing": "reading the beat and the vocals",
    "planning": "lining the vocals up with the beat",
    "rendering": "mixing the vocals onto the beat",
}

# A link (https://..., and any other scheme://...), which is never uploaded for you.
_LINK = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


def _warnings(run: Dict[str, Any]) -> List[str]:
    """The run's notes as the API words them for the beat and the vocals (the render's list)."""
    render = run.get("render") if isinstance(run.get("render"), dict) else {}
    found = render.get("warnings") if isinstance(render.get("warnings"), list) else []
    return list(dict.fromkeys(w for w in found if isinstance(w, str) and w))


def add_vocals(
    beat: str,
    lyrics: str,
    prompt: Optional[str] = None,
    vocal_language: str = "en",
    audio_format: str = "mp3",
    results_folder: Optional[str] = None,
    api_key: Optional[str] = None,
    max_wait: int = ADD_VOCALS_DEFAULT_MAX_WAIT,
    poll_interval: int = MASHUP_DEFAULT_POLL_INTERVAL,
    on_progress: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """
    Sing over your own beat: Audial writes and sings vocals for your lyrics and
    style, and gives you the beat back untouched with the vocals on it, plus
    the vocal alone.

    Only use a beat you have the rights to. The beat must be 30 s to 6 min
    long. A run costs 4 credits, from your monthly credits and then your
    top-ups; a failed one gives them back. On a free account a run uses all
    your free runs, as a mashup does. It takes several minutes.

    For an Ableton Live project of the run (your beat and the vocals on their
    own tracks; free), call audial.mashup_export(result["exe_id"]) after it
    finishes, or run `audial mashup-export <run id>`.

    Args:
        beat: The instrumental: a local audio file, or the analysis_id of a
            beat you analysed with segment() (reused, nothing uploaded again).
            A link is not taken: download the file first.
        lyrics: The words to sing.
        prompt: The style of the singing, e.g. "warm soul, female". Optional.
        vocal_language: Language code of the lyrics. Default "en".
        audio_format: "mp3" (default) or "wav".
        results_folder: Where to save the files. Default: audial_results/
        api_key: API key override.
        max_wait: Maximum seconds to wait. The first run after an idle period
            also waits for workers to start.
        poll_interval: Seconds between polls.
        on_progress: Called with the execution record after every poll.

    Returns:
        dict with keys:
            exe_id: The run's execution id.
            mix: Local path of your beat with the vocals on it, named
                "<beat name>_with_vocals.<format>".
            vocal: Local path of the vocal alone, "<beat name>_vocals.<format>".
            bpm: The beat's tempo, when reported.
            key: The beat's key, when reported.
            warnings: Plain notes on the result, e.g. that the vocals were
                not shifted because the beat's key is unknown (a list, empty
                when there are none).
            files_folder: Folder the files were saved to.

    Raises:
        AudialError: The lyrics are empty, the format is not mp3 or wav, or the
            beat is a link, or neither an existing file nor an analysis id.
        SubscriptionRequiredError / AudialLimitReached: No free runs or credits left.
        AudialAPIError: The run was refused, failed, was cancelled, or timed
            out (the message names the run id: it may still finish). `code`
            says why it was refused or failed:
            ADD_VOCALS_NOT_AVAILABLE (Add Vocals is not open to the account
            yet), BEAT_LENGTH_UNKNOWN (the beat's length can't be read),
            SONG_TOO_SHORT (the beat is under 30 s), SONG_TOO_LONG (over
            6 min), GENERATION_FAILED (the vocals could not be made: try again,
            or change the style), NO_VOCALS (nothing was sung).
    """
    if not isinstance(lyrics, str) or not lyrics.strip():
        raise AudialError("lyrics must be the words to sing")
    if audio_format not in MASHUP_FORMATS:
        raise AudialError(f"format must be one of {', '.join(MASHUP_FORMATS)}, got {audio_format!r}")
    if not isinstance(vocal_language, str) or not vocal_language.strip():
        raise AudialError("vocal_language must be a language code such as 'en'")
    given = os.path.expanduser(str(beat)) if isinstance(beat, (str, os.PathLike)) else ""
    if _LINK.match(given.strip()) and not os.path.isfile(given):
        raise AudialError("Give the beat as a file on this computer; links aren't taken — download it first.")

    proxy = AudialProxy(api_key=api_key)
    results_dir = results_folder or get_results_folder()

    print("Starting Add Vocals...")
    beat_ref = _song(proxy, beat, "the beat")
    started = proxy.start_add_vocals(
        beat_ref, lyrics, prompt=prompt, vocal_language=vocal_language, format=audio_format
    )
    exe_id = started.get("exeId") if isinstance(started, dict) else None
    if not exe_id:
        raise AudialAPIError("No run id returned")
    print(f"Run ID: {exe_id}")
    warmup_module.notify(on_progress, started)

    def finished(record: Dict[str, Any]) -> bool:
        state = record.get("state")
        if state in (EXECUTION_STATE_FAILED, EXECUTION_STATE_CANCELLED):
            raise _failure(record, "Add Vocals", "Add Vocals")
        files = (_run_of(record).get("render") or {}).get("files")
        return state == EXECUTION_STATE_COMPLETED and isinstance(files, dict) and bool(files.get("mashup"))

    def describe(record: Dict[str, Any]) -> str:
        stage = _run_of(record).get("stage") or record.get("state") or "working"
        return f"Status: {_STAGES.get(stage, stage)}"

    record = _poll(proxy, exe_id, finished, "Add Vocals", max_wait, poll_interval, on_progress, describe, noun="run")
    print("Add Vocals completed!")
    run = _run_of(record)
    links = run["render"]["files"]

    stem = os.path.splitext(os.path.basename(os.path.expanduser(str(beat))))[0] or exe_id
    folder = os.path.join(results_dir, f"{exe_id}_add_vocals")
    result: Dict[str, Any] = {"exe_id": exe_id}
    for key, label, suffix in (("mashup", "mix", "with_vocals"), ("mashup_vocal", "vocal", "vocals")):
        url = links.get(key)
        if not isinstance(url, str) or not url:
            continue
        name = f"{stem}_{suffix}.{audio_format}"
        path = os.path.join(folder, name)
        print(f"Downloading: {name}")
        download_file(url, path)
        result[label] = path

    summary = _summary(run)
    result["bpm"] = (summary.get("tempo") or {}).get("bpm")
    result["key"] = (summary.get("key") or {}).get("song_a")
    result["warnings"] = _warnings(run)
    result["files_folder"] = folder
    print(f"Done! Saved to {folder}")
    return result
