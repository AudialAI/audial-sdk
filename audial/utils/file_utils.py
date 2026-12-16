"""
File utility functions for the Audial SDK.
"""

import os
import re
from pathlib import Path
from typing import Optional
import requests
from tqdm import tqdm
import mimetypes

def get_file_extension(filename: str) -> str:
    """
    Get the extension of a file.
    
    Args:
        filename (str): The filename.
        
    Returns:
        str: The file extension.
    """
    return os.path.splitext(filename)[1].lower()

def download_file(url: str, destination: str) -> str:
    """
    Download a file from a URL to a local destination with progress bar.
    
    Args:
        url (str): The URL to download from.
        destination (str): The local path to save the file to.
        
    Returns:
        str: The path to the downloaded file.
    """
    # Create directory if it doesn't exist
    os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
    
    # Stream download with progress bar
    response = requests.get(url, stream=True)
    response.raise_for_status()
    
    total_size = int(response.headers.get('content-length', 0))
    block_size = 1024  # 1 Kibibyte
    
    with open(destination, 'wb') as file, tqdm(
        desc=os.path.basename(destination),
        total=total_size,
        unit='iB',
        unit_scale=True,
        unit_divisor=1024,
    ) as bar:
        for data in response.iter_content(block_size):
            size = file.write(data)
            bar.update(size)
    
    return destination

def download_execution_file(api_url: str, headers: dict, destination: str) -> str:
    """
    Save a result file from the API's file route to `destination`.

    `GET /files/{user}/execution/{exe}/{type}/{name}` answers JSON `{"url": ...}` pointing at the
    file, not the file itself: follow the link. A route that answers the bytes is saved as is.

    Raises:
        AudialError: If the route or the link cannot be read.
    """
    from audial.api.exceptions import AudialError

    response = requests.get(api_url, headers=headers, stream=True, timeout=30)
    if response.status_code != 200:
        raise AudialError(f"Failed to download the result file: HTTP {response.status_code}")
    if "json" in (response.headers.get("content-type") or "").lower():
        try:
            url = response.json().get("url")
        except (ValueError, AttributeError):
            url = None
        if not url:
            raise AudialError("Failed to download the result file: the API gave no link to it")
        try:
            return download_file(url, destination)
        except Exception as e:
            raise AudialError(f"Failed to download the result file: {e}") from e
    os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
    with open(destination, "wb") as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    return destination

def create_results_dir(base_dir: str, execution_id: str, result_type: str) -> str:
    """
    Create a directory for storing results.
    
    Args:
        base_dir (str): The base directory for results.
        execution_id (str): The execution ID.
        result_type (str): The type of result.
        
    Returns:
        str: The path to the created directory.
    """
    result_dir = os.path.join(base_dir, f"{execution_id}_{result_type}")
    os.makedirs(result_dir, exist_ok=True)
    return result_dir

def sanitize_filename(filename: str) -> str:
    """
    Sanitize a filename for execution-scoped uploads
    (PUT .../execution/{exeId}/{filetype}/{filename}).

    The server keys the stored file on this filename, so it is restricted to
    the stem [A-Za-z0-9_-] plus a lowercase extension: any other character
    (spaces, unicode, punctuation) is replaced with "_". A stem that sanitizes
    to nothing falls back to "file".

    Args:
        filename (str): The original filename (basename or full path).

    Returns:
        str: The sanitized filename, safe for the reference/midi/melody/
            word-timestamps upload endpoints.
    """
    filename = os.path.basename(filename)
    stem, ext = os.path.splitext(filename)
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", stem).strip("_") or "file"
    ext = re.sub(r"[^A-Za-z0-9]", "", ext).lower()
    return f"{stem}.{ext}" if ext else stem


def get_mime_type(file_path: str) -> str:
    """
    Get the MIME type of a file.
    
    Args:
        file_path (str): The path to the file.
        
    Returns:
        str: The MIME type of the file.
    """
    mime_type, _ = mimetypes.guess_type(file_path)
    if mime_type is None:
        # Default to binary data if MIME type can't be determined
        mime_type = 'application/octet-stream'
    return mime_type

# The names the API refuses in an audio slot (400 INVALID_INPUT), and the
# header every Standard MIDI File starts with (what the workers check).
MIDI_EXTENSIONS = (".mid", ".midi")
MIDI_HEADER = b"MThd"


def is_midi_file(file_path: str) -> bool:
    """
    Whether a local file is a MIDI file: by its name, as the API checks, or
    by its first four bytes, as the workers check (a .mid renamed .wav).

    Browsers and file pickers call a .mid "audio/midi", so one reaches audio
    slots easily; the API refuses it, and checking here saves the upload.

    Args:
        file_path (str): The path to the file.

    Returns:
        bool: True for a MIDI file. False for anything else, including a
            file that cannot be read (the caller reports a missing file).
    """
    if get_file_extension(file_path) in MIDI_EXTENSIONS:
        return True
    try:
        with open(file_path, "rb") as f:
            return f.read(len(MIDI_HEADER)) == MIDI_HEADER
    except OSError:
        return False
