"""
MIDI generation implementation for Audial SDK.
"""

from typing import Any, Callable, Dict, List, Optional, Union
import os
import time
import json
from urllib.parse import urlparse

import requests
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from audial.api.proxy import AudialProxy
from audial.api.constants import API_BASE_URL
from audial.api.exceptions import AudialError, AudialAPIError
from audial import warmup as warmup_module
from audial.utils.config import get_api_key, get_results_folder, get_user_id
from audial.utils.file_utils import download_execution_file

MIDI_STEMS = ("bass", "drums", "vocals", "other")


def generate_midi(
    file_path: Union[str, List[str]],
    bpm: Optional[float] = None,
    stem: Optional[str] = None,
    results_folder: Optional[str] = None,
    api_key: Optional[str] = None,
    max_wait: float = 900,
    on_progress: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """
    Generate MIDI data from one or more audio files.
    
    Args:
        file_path (str or List[str]): Path to one or more audio files.
        bpm (float, optional): The song's tempo, written into the MIDI so it lines up in a DAW.
            Leave it out to let Audial detect it from the audio.
        stem (str, optional): Which separated stem the file is: "bass", "drums", "vocals" or
            "other". Audial's MIDI engine makes MIDI from one stem per request and needs it;
            accounts still on the older MIDI tool ignore it.
        results_folder (str, optional): Folder to save results. Uses default if None.
        api_key (str, optional): API key to use. Uses default if None.
        max_wait: Seconds to wait for the job before raising AudialAPIError. Default 900
            (cold-started workers can take several minutes).
        on_progress (callable, optional): Called with the execution record
            after every status poll. Carries the API's `warmup` object when
            the job had to wait for a worker to start; see audial.warmup.

    Returns:
        Dict[str, Any]: Results data including paths to downloaded files.
        
    Raises:
        AudialAPIError: If the job does not finish within ``max_wait`` seconds.
        AudialError: If MIDI generation fails.
    """
    if stem is not None and stem not in MIDI_STEMS:
        raise ValueError(f"stem must be bass, drums, vocals or other, not {stem!r}")

    # Initialize configuration
    api_key = api_key or get_api_key()
    user_id = get_user_id()
    results_dir = results_folder or get_results_folder()
    
    # Ensure results directory exists
    os.makedirs(results_dir, exist_ok=True)
    
    # Initialize proxy
    proxy = AudialProxy(api_key)
    
    # Convert single file_path to list for consistent handling
    if isinstance(file_path, str):
        file_paths = [file_path]
    else:
        file_paths = file_path
    
    # Execute workflow
    try:
        # A stem request starts its own run: the API answers with it, and refuses an exeId.
        exe_id = None if stem is not None else proxy.create_execution('midi')["exeId"]
        
        # Upload all files concurrently
        files_info = []
        file_upload_results = {}  # Map to store results by index

        # Helper function for uploading a file
        def upload_file(idx, file_path):
            try:
                print(f"Uploading file {idx+1}/{len(file_paths)}: {file_path}")
                file_data = proxy.upload_file(file_path)
                filename = file_data.get("filename")
                print(f"File uploaded: {filename}")
                return {
                    "index": idx,
                    "name": filename,
                    "url": file_data["url"]
                }
            except Exception as e:
                print(f"Error uploading file {idx+1}: {str(e)}")
                raise

        # Use ThreadPoolExecutor for concurrent uploads
        with ThreadPoolExecutor(max_workers=8) as executor:
            # Start all uploads
            futures = {
                executor.submit(upload_file, idx, path): idx 
                for idx, path in enumerate(file_paths)
            }
            
            # Process uploads as they complete
            for future in as_completed(futures):
                try:
                    result = future.result()
                    file_upload_results[result["index"]] = result
                except Exception as e:
                    raise AudialError(f"File upload failed: {str(e)}")

        # Ensure files are added to files_info in the original order
        for idx in range(len(file_paths)):
            if idx in file_upload_results:
                result = file_upload_results[idx]
                files_info.append({
                    "name": result["name"],
                    "url": result["url"]
                })

        print(f"Uploaded {len(files_info)} file(s)")
        
        # Without a BPM the API detects the tempo from the audio (it used to be sent as 120).
        if bpm is None:
            print("No BPM specified: Audial will detect the tempo")
        else:
            print(f"Using specified BPM: {bpm}")

        print("Starting MIDI generation...")
        midi_request = {
            "userId": user_id,
            "files": files_info,
        }
        if bpm is not None:
            midi_request["bpm"] = bpm
        if stem is not None:
            midi_request["stem"] = stem
        
        # Run MIDI generation and get initial result
        midi_result = None
        try:
            midi_result = proxy.run_generate_midi(exe_id, midi_request)
            
            if isinstance(midi_result, dict):
                result = midi_result
            else:
                result = None
            if exe_id is None:
                exe_id = (result or {}).get("exeId")
                if not exe_id:
                    raise AudialError("The API started no MIDI run for this stem")
        except Exception as e:
            # A refused stem request (too long, too few credits, ...) started nothing to wait for.
            if stem is not None:
                raise
            print(f"Warning: MIDI generation request returned an error: {str(e)}")
            print("Will continue to check execution status in case processing is still occurring...")
            result = None
        
        # Polling configuration
        max_retries = 20
        backoff = 5  # Initial backoff in seconds
        max_backoff = 30  # Maximum backoff in seconds
        max_processing_time = max_wait
        start_time = time.time()
        
        # Function to check if we have MIDI data in the result
        def has_midi_data(data):
            return (data and isinstance(data, dict) and 
                    'midi' in data and isinstance(data['midi'], dict) and 
                    len(data['midi']) > 0)
        
        # If we don't have MIDI data yet, poll for it
        if not has_midi_data(result):
            
            for attempt in range(max_retries):
                # Check for timeout
                current_time = time.time()
                elapsed = current_time - start_time
                if elapsed > max_processing_time:
                    raise AudialAPIError(f"MIDI generation timed out after {max_wait}s")
                
                try:
                    # Check general execution status
                    exec_data = proxy.get_execution(exe_id)
                    warmup_module.notify(on_progress, exec_data)
                    
                    # Check for MIDI data in main execution response
                    if has_midi_data(exec_data):
                        result = exec_data
                        break
                    
                    # If execution completed but no MIDI data yet, still continue polling
                    if exec_data.get('state') == 'completed':
                        print("Execution completed, but no MIDI data yet. Will check again.")
                    elif exec_data.get('state') == 'failed':
                        error = exec_data.get("error", "Unknown error")
                        raise AudialError(f"MIDI generation failed: {error}")
                    
                    # Wait before next attempt
                    wait_time = min(max_backoff, backoff * (1 + attempt * 0.1))
                    print(f"Waiting {wait_time:.1f} seconds before next check (elapsed: {int(elapsed)}s)")
                    time.sleep(wait_time)
                    
                except AudialError as e:
                    # Re-raise AudialError exceptions
                    raise e
                except Exception as e:
                    print(f"Error checking status: {str(e)}")
                    time.sleep(backoff)
        
        # Final check - we should have a result
        if not result or not isinstance(result, dict):
            raise AudialError("Failed to retrieve execution results")
                
        # Try to construct MIDI URLs based on the frontend pattern
        midi_urls = []
        
        # First check for MIDI data in the response
        if 'midi' in result and isinstance(result['midi'], dict):
            for midi_key, midi_info in result['midi'].items():
                if isinstance(midi_info, dict) and 'url' in midi_info:
                    midi_urls.append(midi_info['url'])
        
        # If no MIDI URLs found, construct them based on the file patterns
        if not midi_urls:
            
            for file_info in files_info:
                # Get original filename (without extension) and replace spaces with underscores
                orig_filename = file_info.get('name', '')
                if orig_filename:
                    # Get the filename without extension and replace spaces with underscores
                    name_without_ext = os.path.splitext(orig_filename)[0].replace(' ', '_')
                    
                    # Construct the URL following the pattern from the frontend
                    midi_filename = f"{name_without_ext}_basic_pitch.mid"
                    midi_url = f"https://storage.googleapis.com/audial-dev-v2.firebasestorage.app/{user_id}%2Fexecution%2F{exe_id}%2Fmidi%2F{midi_filename}"
                    midi_urls.append(midi_url)
                    print(f"Constructed MIDI URL: {midi_url}")
        
        if not midi_urls:
            raise AudialError("No MIDI URLs found or could be constructed")
        
        
        # Download the MIDI files with retry logic
        print("Downloading MIDI files...")
        # Use the first file's name for the folder (or combine them if multiple)
        if len(file_paths) == 1:
            original_filename = os.path.basename(file_paths[0])
            result_folder = os.path.join(results_dir, f"{original_filename}_midi")
        else:
            # Multiple files - use a combined name or just "multi_files"
            result_folder = os.path.join(results_dir, f"multi_files_midi")
        os.makedirs(result_folder, exist_ok=True)
        
        downloaded_files = {}

        # Use the execution ID we already have from the result
        result_exe_id = result.get("exeId")

        for midi_key, midi_info in result.get("midi", {}).items():
            try:
                # Get the filename directly from the result data
                filename = midi_info.get("filename")
                if not filename:
                    print(f"No filename in MIDI info for {midi_key}, skipping")
                    continue
                
                file_path = os.path.join(result_folder, filename)
                
                # Construct API URL directly
                api_url = f"{API_BASE_URL}/files/{user_id}/execution/{result_exe_id}/midi/{filename}"
                print(f"Downloading: {api_url} to {file_path}")
                
                # Use the same headers as in your other API calls
                headers = {
                    # "Authorization": f"Bearer {api_key}",
                    "x-api-key": api_key,
                    "x-user-id": user_id
                }
                
                download_execution_file(api_url, headers, file_path)
                downloaded_files[filename] = file_path
            except Exception as e:
                print(f"Error downloading MIDI file: {str(e)}")
        
        # Return results
        if downloaded_files:
            print(f"Successfully downloaded {len(downloaded_files)} MIDI files")
            return {
                "execution": result,
                "files": {
                    "folder": result_folder,
                    "files": downloaded_files
                }
            }
        else:
            # If we couldn't download any files but have URLs, include them in the error
            urls_str = "\n".join([f"- {url}" for url in midi_urls])
            raise AudialError(f"Failed to download MIDI files. You may need to manually download from these URLs:\n{urls_str}")
    
    except AudialAPIError:
        # Preserve AudialAPIError (e.g. timeout) as-is rather than rewrapping it.
        raise
    except Exception as e:
        # Handle errors
        raise AudialError(f"MIDI generation failed: {str(e)}")