"""
mashup and mashup_export for the Audial SDK.

A mashup is two whole songs made into one: Song A gives the beat (its
instrumental), Song B gives the vocal, beatmatched and in key. It costs 4
credits; a failed mashup gives them back. An Ableton Live project of a finished
mashup (mashup_export) is free.
"""

import os
import re
import time
from typing import Any, Callable, Dict, Optional
from urllib.parse import unquote, urlparse

from audial import warmup as warmup_module
from audial.api.constants import (
    EXECUTION_STATE_COMPLETED,
    EXECUTION_STATE_FAILED,
    MASHUP_DEFAULT_MAX_WAIT,
    MASHUP_DEFAULT_POLL_INTERVAL,
    MASHUP_EXPORT_DEFAULT_MAX_WAIT,
    MASHUP_EXPORT_FORMAT_ALS,
    MASHUP_FORMATS,
)
from audial.api.exceptions import AudialAPIError, AudialError
from audial.api.proxy import AudialProxy
from audial.utils.config import get_results_folder
from audial.utils.file_utils import download_file

EXECUTION_STATE_CANCELLED = "cancelled"

# An analysis id (an execution id): letters, digits, '_' and '-', no path parts. A song given
# as a short bare word is more likely a mistyped file name, so a song's id is at least 6 long.
_ANALYSIS_ID = re.compile(r"[A-Za-z0-9_-]{6,128}")
_EXECUTION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")

# What each stage of a mashup means, for the progress line (add_vocals has its own words).
_STAGES = {
    "preparing": "analysing both songs and splitting their stems",
    "planning": "lining up the songs",
    "rendering": "making the mashup",
}


def _song(proxy: AudialProxy, song: str, label: str) -> Dict[str, Any]:
    """A song as the API takes it: an uploaded file, or an earlier analysis by its id."""
    if not isinstance(song, (str, os.PathLike)) or not str(song):
        raise AudialError(f"{label} must be a file path or an analysis id")
    value = os.path.expanduser(str(song))
    if os.path.isfile(value):
        print(f"Uploading {label}: {os.path.basename(value)}")
        uploaded = proxy.upload_file(value)
        if not isinstance(uploaded, dict) or not uploaded.get("url"):
            raise AudialAPIError(f"The upload of {label} returned no file link")
        original = {
            "filename": uploaded.get("filename") or os.path.basename(value),
            "url": uploaded["url"],
        }
        return {"original": original}
    if _ANALYSIS_ID.fullmatch(value):
        return {"exeId": value}
    raise AudialError(f"File not found: {value}")


def _filename(url: str, fallback: str) -> str:
    """The file's name from its link (storage links %2F-encode the path)."""
    name = unquote(urlparse(url).path).rsplit("/", 1)[-1]
    return name or fallback


def _poll(
    proxy: AudialProxy,
    exe_id: str,
    done: Callable[[Dict[str, Any]], bool],
    what: str,
    max_wait: float,
    poll_interval: float,
    on_progress: Optional[Callable[[Dict[str, Any]], Any]],
    describe: Callable[[Dict[str, Any]], str],
    noun: str = "mashup",
) -> Dict[str, Any]:
    """Poll the mashup's execution until `done(record)`, reporting what changes."""
    started = time.time()
    errors = 0
    last = None
    while True:
        elapsed = time.time() - started
        if elapsed > max_wait:
            raise AudialAPIError(
                f"{what} timed out after {max_wait:.0f}s. It may still finish: "
                f"look for {noun} {exe_id} later."
            )
        time.sleep(poll_interval)
        try:
            record = proxy.get_execution(exe_id)
            errors = 0
        except AudialAPIError as e:
            errors += 1
            if errors <= 3 or errors % 10 == 0:
                print(f"  Polling error ({errors}, {int(elapsed)}s elapsed): {e}; retrying...")
            continue
        warmup_module.notify(on_progress, record)
        if done(record):
            return record
        line = describe(record)
        if line != last:
            print(f"  {line} ({int(elapsed)}s elapsed)")
            last = line


def _run_of(record: Dict[str, Any]) -> Dict[str, Any]:
    run = record.get("mashupRun") if isinstance(record, dict) else None
    return run if isinstance(run, dict) else {}


def _failure(
    record: Dict[str, Any], what: str = "mashup", cancelled: str = "The mashup"
) -> AudialAPIError:
    run = _run_of(record)
    code = run.get("errorCode") if isinstance(run.get("errorCode"), str) else None
    if record.get("state") == EXECUTION_STATE_CANCELLED:
        return AudialAPIError(f"{cancelled} was cancelled.", code=code)
    error = record.get("error") or "Unknown error"
    message = f"{what} failed: {error}" + (f" ({code})" if code else "")
    return AudialAPIError(message, code=code)


def _summary(run: Dict[str, Any]) -> Dict[str, Any]:
    """Tempo, key, length and warnings of a finished mashup, from its plan and render."""
    plan = run.get("plan") if isinstance(run.get("plan"), dict) else {}
    render = run.get("render") if isinstance(run.get("render"), dict) else {}
    out: Dict[str, Any] = {}
    tempo = plan.get("tempo")
    if isinstance(tempo, dict):
        edits = render.get("edits") if isinstance(render.get("edits"), dict) else {}
        out["tempo"] = {
            "bpm": edits.get("tempo_bpm", tempo.get("a_bpm")),
            "song_a_bpm": tempo.get("a_bpm"),
            "song_b_bpm": tempo.get("b_bpm"),
        }
    key = plan.get("key")
    if isinstance(key, dict):
        out["key"] = {
            "song_a": key.get("a"),
            "song_b": key.get("b"),
            "match": key.get("compat"),
            "song_b_semitones": key.get("b_semitones"),
        }
    if isinstance(render.get("duration_s"), (int, float)):
        out["duration_s"] = render["duration_s"]
    warnings = [w for w in (plan.get("warnings") or []) + (render.get("warnings") or []) if isinstance(w, str)]
    out["warnings"] = list(dict.fromkeys(warnings))
    return out


def mashup(
    song_a: str,
    song_b: str,
    format: str = "mp3",
    ableton_project: bool = False,
    results_folder: Optional[str] = None,
    api_key: Optional[str] = None,
    max_wait: float = MASHUP_DEFAULT_MAX_WAIT,
    poll_interval: float = MASHUP_DEFAULT_POLL_INTERVAL,
    on_progress: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """
    Make a mashup of two whole songs: Song A's beat (its instrumental) under
    Song B's vocal, beatmatched and in key.

    Only use songs you have the rights to. Each song must be longer than 30
    seconds and at most 10 minutes. A mashup costs 4 credits, from your monthly
    credits and then your top-ups; a failed one gives them back. On a free
    account a mashup uses all your free runs.

    Args:
        song_a: The song that gives the beat: a local audio file, or the
            analysis_id of a song you analysed with segment() (reused, nothing
            uploaded again).
        song_b: The song that gives the vocal, in the same form.
        format: "mp3" (default) or "wav".
        ableton_project: Also make an Ableton Live project (Live 11 or later)
            of the mashup: Song A and Song B on their own tracks, warped to
            Song A's bars. Free. See mashup_export().
        results_folder: Where to save the files. Default: audial_results/
        api_key: API key override.
        max_wait: Maximum seconds to wait. Mashups usually take a few minutes;
            the first after an idle period also waits for workers to start.
        poll_interval: Seconds between polls.
        on_progress: Called with the execution record after every poll.

    Returns:
        dict with keys:
            mashup_id: The mashup's execution id (for mashup_export()).
            execution: The mashup's execution record.
            files: {folder, files}, the downloaded files by name.
            mashup: Local path of the mashup.
            vocal: Local path of Song B's vocal as placed in the mashup.
            tempo: {bpm, song_a_bpm, song_b_bpm}.
            key: {song_a, song_b, match, song_b_semitones}.
            duration_s: The mashup's length in seconds.
            warnings: Plain notes on the result (e.g. a large tempo change).
            ableton_project: Local path of the zipped Live project, when asked for.
            ableton_project_error: Why the project could not be made, when
                asked for and it failed (the mashup itself is still returned).

    Raises:
        AudialError: A song is neither an existing file nor an analysis id, or
            the format is not mp3 or wav.
        SubscriptionRequiredError / AudialLimitReached: No free runs or credits left.
        AudialAPIError: The mashup was refused (`code` says why, e.g.
            SONG_TOO_SHORT, SONG_TOO_LONG, MASHUP_NOT_AVAILABLE), failed (NO_BEAT,
            NO_GRID, NO_VOCALS, PREPARE_FAILED, MASHUP_FAILED), was cancelled, or
            timed out.
    """
    if format not in MASHUP_FORMATS:
        raise AudialError(f"format must be one of {', '.join(MASHUP_FORMATS)}, got {format!r}")

    proxy = AudialProxy(api_key=api_key)
    results_dir = results_folder or get_results_folder()

    print("Starting mashup...")
    a = _song(proxy, song_a, "song A")
    b = _song(proxy, song_b, "song B")
    started = proxy.run_mashup(a, b, format=format)
    exe_id = started.get("exeId") if isinstance(started, dict) else None
    if not exe_id:
        raise AudialAPIError("No mashup id returned")
    print(f"Mashup ID: {exe_id}")
    warmup_module.notify(on_progress, started)

    def finished(record: Dict[str, Any]) -> bool:
        state = record.get("state")
        if state in (EXECUTION_STATE_FAILED, EXECUTION_STATE_CANCELLED):
            raise _failure(record)
        files = (_run_of(record).get("render") or {}).get("files")
        return state == EXECUTION_STATE_COMPLETED and isinstance(files, dict) and bool(files.get("mashup"))

    def describe(record: Dict[str, Any]) -> str:
        stage = _run_of(record).get("stage") or record.get("state") or "working"
        return f"Status: {_STAGES.get(stage, stage)}"

    record = _poll(proxy, exe_id, finished, "mashup", max_wait, poll_interval, on_progress, describe)
    print("Mashup completed!")
    run = _run_of(record)
    links = run["render"]["files"]

    folder = os.path.join(results_dir, f"{exe_id}_mashup")
    downloaded: Dict[str, str] = {}
    result: Dict[str, Any] = {"mashup_id": exe_id, "execution": record}
    for key, label in (("mashup", "mashup"), ("mashup_vocal", "vocal")):
        url = links.get(key)
        if not isinstance(url, str) or not url:
            continue
        name = _filename(url, f"{key}.{format}")
        path = os.path.join(folder, name)
        print(f"Downloading: {name}")
        download_file(url, path)
        downloaded[name] = path
        result[label] = path
    result.update(_summary(run))

    if ableton_project:
        try:
            project = mashup_export(
                exe_id, results_folder=results_dir, api_key=api_key, poll_interval=poll_interval
            )
            result["ableton_project"] = project["ableton_project"]
            downloaded.update(project["files"]["files"])
        except AudialError as e:
            result["ableton_project_error"] = str(e)
            print(f"The Ableton project could not be made: {e}")

    result["files"] = {"folder": folder if downloaded else None, "files": downloaded}
    print(f"Done! {len(downloaded)} file(s) saved to {result['files']['folder']}")
    return result


def mashup_export(
    mashup_id: str,
    results_folder: Optional[str] = None,
    api_key: Optional[str] = None,
    max_wait: float = MASHUP_EXPORT_DEFAULT_MAX_WAIT,
    poll_interval: float = MASHUP_DEFAULT_POLL_INTERVAL,
) -> Dict[str, Any]:
    """
    Make an Ableton Live project of a finished mashup: a zip with a Live set
    (Live 11 or later), Song A and Song B on their own tracks, warped to Song
    A's bars, with Song A's sections as locators. Free: it never uses a credit.
    At most 10 an hour per mashup.

    Args:
        mashup_id: The `mashup_id` mashup() returned, or the `exe_id`
            add_vocals() returned (the project then has your beat and the
            vocals on their own tracks).
        results_folder: Where to save the zip. Default: audial_results/
        api_key: API key override.
        max_wait: Maximum seconds to wait (usually under a minute).
        poll_interval: Seconds between polls.

    Returns:
        dict with keys:
            mashup_id: The mashup's id.
            ableton_project: Local path of the zipped Live project.
            files: {folder, files}.
            warnings: Plain notes on the project, if any.

    Raises:
        AudialAPIError: Refused (`code` ALS_NOT_AVAILABLE, MASHUP_NOT_READY,
            EXPORT_LIMIT, EXECUTION_NOT_FOUND, FILES_EXPIRED), failed, or timed out.
    """
    if not isinstance(mashup_id, str) or not _EXECUTION_ID.fullmatch(mashup_id):
        raise AudialError("mashup_id must be the mashup_id mashup() returned")
    proxy = AudialProxy(api_key=api_key)
    results_dir = results_folder or get_results_folder()

    print("Making the Ableton project...")
    answer = proxy.export_mashup(mashup_id, MASHUP_EXPORT_FORMAT_ALS)
    state = answer.get("export") if isinstance(answer, dict) else None
    before = state.get("count", 0) if isinstance(state, dict) else 0
    before = before if isinstance(before, int) else 0

    def export_of(record: Dict[str, Any]) -> Dict[str, Any]:
        exports = _run_of(record).get("exports")
        als = exports.get(MASHUP_EXPORT_FORMAT_ALS) if isinstance(exports, dict) else None
        return als if isinstance(als, dict) else {}

    def finished(record: Dict[str, Any]) -> bool:
        als = export_of(record)
        if als.get("state") == "running" or als.get("requestedAt"):
            return False
        count = als.get("count") if isinstance(als.get("count"), int) else 0
        if count > before and isinstance(als.get("file"), dict) and als["file"].get("url"):
            return True
        if als.get("error"):
            raise AudialAPIError(f"The Ableton project failed: {als['error']}")
        return False

    record = _poll(
        proxy,
        mashup_id,
        finished,
        "The Ableton project",
        max_wait,
        poll_interval,
        None,
        lambda record: f"Status: {export_of(record).get('state') or 'waiting'}",
    )
    als = export_of(record)
    url = als["file"]["url"]
    name = als["file"].get("filename") or _filename(url, f"{mashup_id}.zip")
    folder = os.path.join(results_dir, f"{mashup_id}_mashup")
    path = os.path.join(folder, name)
    print(f"Downloading: {name}")
    download_file(url, path)
    warnings = [w for w in als.get("warnings") or [] if isinstance(w, str)]
    return {
        "mashup_id": mashup_id,
        "ableton_project": path,
        "files": {"folder": folder, "files": {name: path}},
        "warnings": warnings,
    }
