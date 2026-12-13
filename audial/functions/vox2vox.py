"""
vox2vox ("Vocal to Vocal") for the Audial SDK: a recording sung or spoken again in
another voice.
"""

import os
import time
import uuid
from typing import Any, Callable, Dict, Optional, Tuple, Union

from audial.api.proxy import AudialProxy
from audial.api.constants import (
    EXECUTION_STATE_CANCELLED,
    EXECUTION_STATE_COMPLETED,
    EXECUTION_STATE_FAILED,
    FILETYPE_ORIGINAL,
    FILETYPE_REFERENCE,
    VOX2VOX_CONSENT_SENTENCE,
    VOX2VOX_DEFAULT_MAX_WAIT,
    VOX2VOX_DEFAULT_POLL_INTERVAL,
    VOX2VOX_MIX_FILE,
    VOX2VOX_MODES,
    VOX2VOX_PITCH_AUTO,
    VOX2VOX_PITCH_MAX,
    VOX2VOX_PITCH_MIN,
    VOX2VOX_QUALITIES,
    VOX2VOX_SEED_MAX,
    VOX2VOX_VOCAL_FILE,
)
from audial.api.exceptions import AudialAPIError, AudialValidationError
from audial import warmup as warmup_module
from audial.utils.config import get_results_folder
from audial.utils.file_utils import download_file, is_midi_file


def _is_int(value: Any) -> bool:
    """A whole number, and not a bool (True is an int in Python, not in JSON)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _one_of(values) -> str:
    return ", ".join(f'"{v}"' for v in values)


def check_vox2vox_input(
    source_file: str,
    reference_file: str,
    consent: Any,
    mode: Any,
    pitch: Any,
    quality: Any,
    seed: Any,
    separate: Any,
    *,
    file_labels: Tuple[str, str] = ("source_file", "reference_file"),
) -> None:
    """
    The API's checks on a vox2vox request, run before anything is uploaded.

    Args:
        file_labels: How an error names the recording and the voice. The
            CLI passes what its user typed ("--voice", not "reference_file").

    Raises:
        AudialValidationError: With the API's wording, the field named as
            the SDK's parameter (``consent=True``, not ``vox2vox.consent``).
    """
    if consent is not True:
        raise AudialValidationError(
            f'Vocal to Vocal needs consent: set consent=True to confirm "{VOX2VOX_CONSENT_SENTENCE}"'
        )
    if not isinstance(mode, str) or mode not in VOX2VOX_MODES:
        raise AudialValidationError(f"mode must be one of {_one_of(VOX2VOX_MODES)}")
    if pitch != VOX2VOX_PITCH_AUTO and not (
        _is_int(pitch) and VOX2VOX_PITCH_MIN <= pitch <= VOX2VOX_PITCH_MAX
    ):
        raise AudialValidationError(
            f'pitch must be "{VOX2VOX_PITCH_AUTO}" or a whole number of semitones '
            f"from {VOX2VOX_PITCH_MIN} to {VOX2VOX_PITCH_MAX}"
        )
    if not isinstance(quality, str) or quality not in VOX2VOX_QUALITIES:
        raise AudialValidationError(f"quality must be one of {_one_of(VOX2VOX_QUALITIES)}")
    if seed is not None and not (_is_int(seed) and 0 <= seed <= VOX2VOX_SEED_MAX):
        raise AudialValidationError(f"seed must be a whole number from 0 to {VOX2VOX_SEED_MAX}")
    if not isinstance(separate, bool):
        raise AudialValidationError("separate must be True or False")

    for field, path in zip(file_labels, (source_file, reference_file)):
        if not isinstance(path, str) or not os.path.isfile(path):
            raise AudialValidationError(f"File not found: {path}")
        if is_midi_file(path):
            raise AudialValidationError(
                f"{field} must be audio (wav, mp3, flac…); {os.path.basename(path)} is a MIDI file"
            )


def vox2vox(
    source_file: str,
    reference_file: str,
    *,
    consent: bool = False,
    mode: str = "singing",
    pitch: Union[str, int] = VOX2VOX_PITCH_AUTO,
    quality: str = "standard",
    seed: Optional[int] = None,
    separate: bool = False,
    results_folder: Optional[str] = None,
    api_key: Optional[str] = None,
    max_wait: float = VOX2VOX_DEFAULT_MAX_WAIT,
    poll_interval: float = VOX2VOX_DEFAULT_POLL_INTERVAL,
    on_progress: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> dict:
    """
    Vocal to Vocal: the same performance in another voice. The words, timing,
    phrasing and melody of the recording stay; only the voice changes.

    The voice is always one you supply. Every run needs ``consent=True``,
    which confirms: "This is my voice, or I have permission from the person
    whose voice it is."

    Args:
        source_file: Path to your recording, sung or spoken: 1 s to 5 min.
            A dry vocal works best; if it has music behind it, pass
            ``separate=True``.
        reference_file: Path to a recording of the voice to use: at least
            3 s. Of a longer one the clearest 15 s are used, and ``warnings``
            says so.
        consent: Must be True (see above). Anything else is refused before
            anything is uploaded.
        mode: "singing" (default) or "speech".
        pitch: "auto" (default) or a whole number of semitones from -24 to
            24. In singing, "auto" moves the recording by whole octaves only,
            so it sits in the voice's range and stays in key with its music;
            a number shifts by that many semitones and changes the key. In
            speech, "auto" follows the voice's own pitch.
        quality: "fast", "standard" (default) or "high". Higher is slower.
        seed: A whole number from 0 to 2147483647. The same seed gives the
            same take; change it for a new take.
        separate: True when the recording has music in it: the vocal is
            separated first, converted, and put back over the music as
            ``mix.wav``. If the vocal can't be separated the run fails.
        results_folder: Where to save output files. Default: audial_results/
        api_key: API key override.
        max_wait: Maximum seconds to wait for completion.
        poll_interval: Seconds between execution status polls.
        on_progress: Called with the execution record after every poll.
            Carries the API's `warmup` object when the job had to wait for a
            machine to start (see audial.warmup), and while the vocal is
            being separated, ``stems: {state: "running", exeId}``.

    Returns:
        dict with keys:
            execution: Full execution record from the API.
            files: {folder, files}: the downloaded files, saved in
                ``<results_folder>/<exeId>_vox2vox/``.
            vocal: Local path to ``vox.wav``, the converted vocal: 44.1 kHz,
                the same length and start as the vocal it came from.
            mix: Local path to ``mix.wav``, the converted vocal over the
                original music; None unless ``separate=True``.
            metadata: generation_metadata (duration_s, sample_rate,
                pitch_shift_applied, engine_version, separated, warnings);
                {} if the API sent none.
            pitch_shift_applied: Semitones the recording was moved by (0 or
                +/-12 for "auto" in singing; can be fractional in speech), or
                None.
            warnings: Plain sentences, e.g. that a long voice recording was
                cut to its clearest 15 s. [] when there are none.

    Raises:
        AudialValidationError: Missing consent, an unknown mode or quality,
            a pitch or seed out of range, a file that doesn't exist, or a
            MIDI file in either slot. Raised before anything is uploaded.
        SubscriptionRequiredError: If the account has used its free runs and
            has no plan (HTTP 402).
        AudialAPIError: If the API refuses the run (`code` "AUDIO_INVALID"
            for a recording that is too short, too long, silent or
            unreadable), the run fails or is cancelled, or it times out.
    """
    check_vox2vox_input(source_file, reference_file, consent, mode, pitch, quality, seed, separate)

    proxy = AudialProxy(api_key=api_key)
    results_dir = results_folder or get_results_folder()

    print("Starting vox2vox...")

    # Step 1: Upload both files. The id used for the upload paths is only a
    # storage-path placeholder -- the run call below creates its own
    # execution, which typically has a different exeId.
    upload_exe_id = str(uuid.uuid4())

    print(f"Uploading recording: {source_file}")
    original_data = proxy.upload_execution_file(source_file, upload_exe_id, FILETYPE_ORIGINAL)
    print(f"Recording uploaded: {original_data.get('filename')}")

    print(f"Uploading voice: {reference_file}")
    reference_data = proxy.upload_execution_file(reference_file, upload_exe_id, FILETYPE_REFERENCE)
    print(f"Voice uploaded: {reference_data.get('filename')}")

    # Step 2: Run vox2vox (the API creates its own execution)
    print("Running vox2vox...")
    response = proxy.run_vox2vox(
        original_file=original_data,
        reference_file=reference_data,
        consent=consent,
        mode=mode,
        pitch=pitch,
        quality=quality,
        seed=seed,
        separate=separate,
    )

    exe_id = None
    if isinstance(response, dict):
        exe_id = response.get("exeId") or response.get("exe_id")
    if not exe_id:
        raise AudialAPIError("No execution ID returned from vox2vox")
    print(f"Execution ID: {exe_id}")

    # Step 3: Poll for completion
    print("Waiting for vox2vox to complete...")
    start_time = time.time()
    consecutive_errors = 0
    end_states = (EXECUTION_STATE_COMPLETED, EXECUTION_STATE_FAILED, EXECUTION_STATE_CANCELLED)
    exe_data = response if response.get("state") in end_states else None
    warmup_module.notify(on_progress, response)

    while exe_data is None:
        elapsed = time.time() - start_time
        if elapsed > max_wait:
            raise AudialAPIError(f"vox2vox timed out after {max_wait}s")

        time.sleep(poll_interval)

        try:
            candidate = proxy.get_execution(exe_id)
            consecutive_errors = 0
        except Exception:
            consecutive_errors += 1
            if consecutive_errors <= 3 or consecutive_errors % 10 == 0:
                print(f"  Polling error ({consecutive_errors}, {int(elapsed)}s elapsed), retrying...")
            continue

        warmup_module.notify(on_progress, candidate)

        state = candidate.get("state", "")
        if state == EXECUTION_STATE_COMPLETED:
            print("vox2vox completed!")
            exe_data = candidate
        elif state in (EXECUTION_STATE_FAILED, EXECUTION_STATE_CANCELLED):
            exe_data = candidate
        else:
            stems = candidate.get("stems")
            if isinstance(stems, dict) and stems.get("state") == "running":
                print(f"  Separating the vocal… ({int(elapsed)}s elapsed)")
            else:
                print(f"  Status: {state} ({int(elapsed)}s elapsed)")

    if exe_data.get("state") == EXECUTION_STATE_FAILED:
        raise AudialAPIError(f"vox2vox failed: {exe_data.get('error', 'Unknown error')}")
    if exe_data.get("state") == EXECUTION_STATE_CANCELLED:
        raise AudialAPIError("vox2vox was cancelled")

    # Step 4: Download vox.wav, and mix.wav when the vocal was separated.
    output_folder = os.path.join(results_dir, f"{exe_id}_vox2vox")
    downloaded: Dict[str, str] = {}

    generated = exe_data.get("generated", {})
    if isinstance(generated, dict):
        for key, file_info in generated.items():
            if isinstance(file_info, dict) and file_info.get("url"):
                os.makedirs(output_folder, exist_ok=True)
                # Only the name: a stored name never chooses the folder.
                filename = os.path.basename(str(file_info.get("filename") or key))
                output_path = os.path.join(output_folder, filename)
                print(f"Downloading: {filename}")
                download_file(file_info["url"], output_path)
                downloaded[filename] = output_path

    gen_metadata = exe_data.get("generation_metadata")
    if not isinstance(gen_metadata, dict):
        gen_metadata = {}
    warnings = gen_metadata.get("warnings")

    result = {
        "execution": exe_data,
        "files": {"folder": output_folder if downloaded else None, "files": downloaded},
        "vocal": downloaded.get(VOX2VOX_VOCAL_FILE),
        "mix": downloaded.get(VOX2VOX_MIX_FILE),
        "metadata": gen_metadata,
        "pitch_shift_applied": gen_metadata.get("pitch_shift_applied"),
        "warnings": list(warnings) if isinstance(warnings, list) else [],
    }

    for warning in result["warnings"]:
        print(f"Note: {warning}")
    print(f"Done! {len(downloaded)} file(s) saved to {result['files'].get('folder')}")
    return result
