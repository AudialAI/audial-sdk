"""
add_vocals for the Audial SDK.

Add Vocals: you give your own instrumental (the beat), lyrics and a style, and
get the beat back untouched with vocals sung over it, plus the vocal alone.
"""

import os
from typing import Any, Callable, Dict, Optional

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
    _STAGES,
    _failure,
    _poll,
    _run_of,
    _song,
    _summary,
)
from audial.utils.config import get_results_folder
from audial.utils.file_utils import download_file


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

    Only use a beat you have the rights to.

    Args:
        beat: The instrumental: a local audio file, or the analysis_id of a
            beat you analysed with segment() (reused, nothing uploaded again).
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
            files_folder: Folder the files were saved to.

    Raises:
        AudialError: The lyrics are empty, the format is not mp3 or wav, or the
            beat is neither an existing file nor an analysis id.
        SubscriptionRequiredError / AudialLimitReached: No free runs or credits left.
        AudialAPIError: The run was refused, failed, was cancelled, or timed out.
    """
    if not isinstance(lyrics, str) or not lyrics.strip():
        raise AudialError("lyrics must be the words to sing")
    if audio_format not in MASHUP_FORMATS:
        raise AudialError(f"format must be one of {', '.join(MASHUP_FORMATS)}, got {audio_format!r}")
    if not isinstance(vocal_language, str) or not vocal_language.strip():
        raise AudialError("vocal_language must be a language code such as 'en'")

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
    result["files_folder"] = folder
    print(f"Done! Saved to {folder}")
    return result
