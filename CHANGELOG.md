# Changelog

## 2.5.2

The `stem_split` fix of 2.5.1 now works against the real API.

- The stem split request's errors now carry the HTTP status and the API's code (`AudialAPIError.status_code`,
  `.code`). In 2.5.1 they had neither, so a refusal such as 403 `VERAUDIO_NOT_AVAILABLE` still went on to polling.
- A split request that got no answer from the API (a timeout, or a gateway 502, 503 or 504) still goes on to
  polling, since the split may be running.

## 2.5.1

`stem_split` passes on the API's answer at once.

- A refused split (for example 403 `VERAUDIO_NOT_AVAILABLE` on an account the Veraudio models aren't open to, or a
  400 for a bad request) raises `AudialAPIError` with the API's sentence, status and code. It used to be swallowed,
  and the SDK then polled for up to 15 minutes.
- A split whose run fails raises at the first poll that sees it, with the run's error.
- The SDK's own errors keep their type (`AudialAPIError`, `AudialAuthError`) instead of being rewrapped.
- When the analysis finds no key, `Cmaj` is sent instead of `C`, which the API refuses (it needs a mode).

## 2.5.0

MIDI from one separated stem.

- `generate_midi(file_path, stem=...)` and the CLI's `--stem` say which stem the file is: `"bass"`, `"drums"`,
  `"vocals"` or `"other"`. One stem per call; any other value raises `ValueError` before anything is uploaded.
- Each call costs 2 credits (4 if the stem is longer than 5 minutes), or one free run. Stems over 10 minutes are
  refused with no charge.
- `bpm` is sent only when you give one, so the tempo is detected from the audio. It used to be sent as 120 when
  left out.
- A call with `stem` starts its own run (the API refuses an `exeId` there) and raises at once when the API
  refuses it (too long, too few credits). An `other` stem gives one .mid file with all its notes.
- `stem_split(algorithm=...)` and the CLI's `--algorithm` take Audial's Veraudio stem models: `"veraudio1.1"`,
  `"veraudio1.3"` and `"veraudio1.5"` (medium, high and highest quality). They cost 2, 3 and 4 credits for each
  stem asked for (16 for all four at 1.5) and need a subscription; `primaudio` and `quintessound` stay at 1 credit a
  split. A failed split gives back the credits of the stems it did not deliver. An account that can't use Veraudio
  gets `AudialAPIError` with the API's sentence, not an authentication error.

## 2.4.1

- `stem_split(algorithm=...)` and the CLI's `--algorithm` now reach the API: the request always said `primaudio`
  before, so `quintessound` was never used.

## 2.4.0

Affiliate program: join, read your status, get the payout setup link and leave, from Python or the command line.

- `audial.affiliate_terms()` (needs no sign-in), `audial.affiliate_status()`,
  `audial.affiliate_join(code=None, accept_terms=False, terms_version=None)`, `audial.affiliate_payout_link(country=None)` and
  `audial.affiliate_leave(confirm=False)`.
- The person must agree to the terms themselves: `affiliate_join` raises `AudialError` before any request unless
  `accept_terms=True`, and sends `terms_version` as given, or the current version when it is None. `affiliate_leave` raises unless `confirm=True`.
- The person finishes Stripe's identity and bank form themselves, through the link `affiliate_payout_link` returns.
  The code is reserved at join and turns on after payout setup.
- API refusals are `AudialAPIError` with the API's `code` (`CODE_TAKEN`, `CODE_INVALID`, `ALREADY_AFFILIATE`,
  `TERMS_OUTDATED`, `NOT_AFFILIATE`, `COUNTRY_NOT_SUPPORTED`, `RECONNECT_REQUIRED`, `AFFILIATES_NOT_AVAILABLE`, ...).
- CLI: `audial affiliate terms|join|status|payouts|leave`, each with `--json` and `--api-key`.

## Unreleased (docs only)

The docs give credits as the API counts them again (2026-12-28): every call uses 1 credit, a song
run (any `batch_size` from 1 to 8) and a Text to Vocal render included; a mashup or Add Vocals uses
4, and the BPM and key check is free. On the free runs, songs and Text to Vocal are full length
(a Text to Vocal melody up to 2 minutes), so there is no 30-second preview and no 402
`FREE_PREVIEW_LIMIT`.

- API_DOCUMENTATION.md: the "Credits and Free Runs" section has every function's cost; the text2vox
  section says it runs on the free runs too (it is not subscription-only).
- README: the costs and a short Music Generation section.

## 2.3.0 (unreleased)

Add Vocals: your own instrumental back untouched, with vocals sung over it for your lyrics and style.

- `audial.add_vocals(beat, lyrics, prompt=None, vocal_language="en", audio_format="mp3", ...)`.
  `beat` is a local audio file (uploaded) or the analysis id of a beat you analysed with `segment()`.
  Results are saved to `<results_folder>/<exeId>_add_vocals/` as `<beat name>_with_vocals.<fmt>` and
  `<beat name>_vocals.<fmt>`.
- The beat must be 30 s to 6 min. A run costs 4 credits; on a free account it uses all the free runs.
- Returns `exe_id`, `mix` and `vocal` (local paths), `bpm`, `key`, `warnings` (plain notes on the
  result, worded for the beat and the vocals; empty when there are none) and `files_folder`. Empty
  lyrics, an unknown format, a link or a missing beat raise `AudialError` before anything is
  uploaded; a refused, failed, cancelled or timed-out run raises `AudialAPIError` with the API's
  message and `code` (`ADD_VOCALS_NOT_AVAILABLE`, `BEAT_LENGTH_UNKNOWN`, `SONG_TOO_SHORT`,
  `SONG_TOO_LONG`, `GENERATION_FAILED`, `NO_VOCALS`). It waits up to 2100 s by default, as a mashup does;
  a timeout names the run id.
- `audial.mashup_export(exe_id)` makes an Ableton Live project of a finished run (free).
- CLI: `audial add-vocals BEAT (--lyrics TEXT | --lyrics-file PATH) [--style TEXT] [--language CODE]
  [--format mp3|wav]` (4 credits); it prints the notes and the `audial mashup-export <run id>` line. A
  lyrics file that is not UTF-8 text gets a plain error instead of a traceback.
- Progress lines speak of the beat and the vocals: "writing and singing the vocals", "reading the beat
  and the vocals", "lining the vocals up with the beat", "mixing the vocals onto the beat". Mashup's
  progress words are unchanged.

## 2.2.0

Vocal to Vocal: your recording, sung or spoken again in another voice you supply. The words, timing,
phrasing and melody stay; only the voice changes.

- `audial.vox2vox(source_file, reference_file, *, consent, mode="singing", pitch="auto",
  quality="standard", seed=None, separate=False, ...)`. The recording (1 s to 5 min) is uploaded
  as filetype `original` and the voice (at least 3 s; the clearest 15 s of a longer one are
  used) as `reference`. Results are saved to `<results_folder>/<exeId>_vox2vox/`: `vox.wav`,
  plus `mix.wav` (the converted vocal over the original music) with `separate=True`.
- The result has `execution` and `files` like every function, plus `vocal` and `mix` (local
  paths), `metadata` (`generation_metadata`), `pitch_shift_applied` and `warnings`.
- `consent=True` is required: it confirms "This is my voice, or I have permission from the
  person whose voice it is." Without it, an unknown `mode` or `quality`, a `pitch` other than
  `"auto"` or -24 to 24, a `seed` outside 0 to 2147483647, a non-bool `separate`, a missing
  file or a MIDI file in either slot raises `AudialValidationError` before anything is
  uploaded. A file the API finds too short, too long, silent or unreadable raises
  `AudialAPIError` with `code == "AUDIO_INVALID"`. A run cancelled while it waits raises
  `AudialAPIError` ("vox2vox was cancelled") at once instead of polling until `max_wait`.
- Each run uses one credit (separation included); a call refused before the job starts uses none.
- CLI: `audial vox2vox RECORDING --voice REF --consent [--speech] [--pitch auto|N]
  [--quality fast|standard|high] [--seed N] [--separate]`. Bad input is refused before the
  cold-start check, so it makes no API call, and its error names the argument as typed
  (`--voice`, not `reference_file`).
- `audial.status("vox2vox")` and `on_progress` report its machine's warm-up like text2vox's.
- Fixed: the text2vox example with melody audio used `lyrics_mode="per_note"`, which the API
  and the SDK refuse (per-note lyrics need a MIDI melody). It now sends plain lyrics.

## 2.1.0

Mashups.

- `audial.mashup(song_a, song_b)` mixes two whole songs into one: song A gives the beat, song B
  the vocal, beatmatched and in key. Each song is a file or the `analysis_id` of an earlier
  `segment()`. It waits for the mashup, downloads it and song B's placed vocal, and returns the
  tempo, the keys and any warnings. 4 credits; a failed mashup gives them back.
- `ableton_project=True`, or `audial.mashup_export(mashup_id)` later, adds a zipped Ableton Live
  project (Live 11 or later): song A and song B on their own tracks, warped to song A's bars.
  Free.
- A refusal or failure raises `AudialAPIError` with the API's `code` (`SONG_TOO_SHORT`,
  `NO_VOCALS`, `NO_BEAT`, ...). A 403 that carries a code (`MASHUP_NOT_AVAILABLE`) is no longer
  reported as an authentication failure for these calls.
- CLI: `audial mashup A B [--format wav] [--ableton]` and `audial mashup-export <mashup id>`.

## 2.0.4

Documentation only; no code changes.

- Credits are described as they are counted: on the 2 free runs an analysis and everything added
  to it (features, tags, lyrics, a sample pack) count as one run; on a plan each add-on is its own
  credit, and `analyze` never uses one. The README, API documentation, docstrings, CLI help and
  examples said add-ons were always included.
- The version test pins 2.0.4 (2.0.3 left it at 2.0.2).

## 2.0.3

- `master()` and `generate_midi()` save the mastered audio and the MIDI file themselves. Up to
  2.0.2 they saved the API's JSON reply (`{"url": ...}`, under 200 bytes) under the result's file
  name and reported success. A link that cannot be downloaded now raises `AudialError`.

## 2.0.2

Documentation only; no code changes.

- The README opens with a table of common tasks and the function for each, says every account
  gets 2 free runs (it said every function needs a subscription), and treats the User ID as
  needed only with an older key that does not start with `aud_`.
- PyPI keywords cover BPM and key, song structure, lyrics with word timestamps, audio to MIDI and
  Serum and Vital presets. The logo shows on PyPI.

## 2.0.1

Short loops (documentation and the CLI; the API change is server-side, so 2.0.0 already gets it).

- A clip of 30 s or less is analysed as a loop: `structure` is `"loop"`, there is one section
  labelled `LOOP` with its `bars`, and the tempo is fitted so the clip is a whole number of bars.
  A loop's `grid` also holds the downbeat at the clip end, so `grid.bar_count` is its bars + 1.
  `audial segment` prints a loop's own beats and bars.
- `generate_samples()` on a loop adds drum loops under `drum_loops/` (16, 8, 4 and 1 beats, as
  many as fit).
- A clip under 1.5 s is refused before anything runs: `AudialAPIError` with `code ==
  "AUDIO_INVALID"`. A clip with no steady beat fails with a plain message.

## 2.0.0

Analysis results are in analysis format 5, the same object the API serves and the website's JSON
button saves: every fact appears once, every section carries its own numbers, nothing only
means something inside Audial, and units are stated (times in seconds, `energy` and
`danceability` 0 to 1, `loudness_lufs` in LUFS). Older analyses are served in format 5 too.
This release breaks 1.x scripts that read analysis results; how to update one is below.

- `segment()` returns `{analysis_id, analysis, execution, files, warnings?}`. `analysis` is the
  format 5 merged view: `format_version` (5), `duration`, `bpm`, `tempo_mode`,
  `time_signature`, `key`, `camelot`, `structure`, `bar1`, `grid`, `lead_in`, `sections`
  (`label`, `start`, `end`, `start_bar`, `bars`, `fills`, and once audio features have run
  `energy`, `danceability`, `loudness_lufs`), and once their add-on has run `features`, `tags`,
  `description` and `lyrics`. The `audio_segmentation` and `segmentation` keys are gone.
  `analysis.json` holds the format 5 object itself, with no wrapper.
- `expand_beats` is now False by default, and no `FutureWarning` is shown. With
  `expand_beats=True`, `analysis` also has `beat_times` and `bar_times`.
- `audio_features()` returns `{key, camelot, features, sections, warnings}`: the analysis's key,
  the `features` block (`energy`, `danceability`, `loudness_lufs`, `mode`, `mode_confidence`,
  `tatum`) and each section's `label`, `start`, `end`, `energy`, `danceability` and
  `loudness_lufs`.
- `tags()` returns `{genres, instruments, moods, stems, description, warnings}`. A part of
  `stems` (`drums`, `bass`, `melody`, `vocals`) is `{instruments, moods}`, or `{"silent": True}`
  when that part is silent. Artist tags are gone.
- `lyrics()` returns `{vocal_start, lines, warnings}`. `vocal_start` replaces
  `first_vocal_beat_time`. `lyrics` (the text: the words of `lines` joined), `is_instrumental`
  (no vocals: `vocal_start` is None and `lines` is empty), `segments` and `section_lyrics` are
  gone.
- The three add-ons read their values from the merged view, so they match `segment()` and the
  website; `warnings` comes from the run.
- `audial.grid.beats_of`, `beat_times`, `bar_times` and `expand` take a format 5 analysis (or the
  whole `segment()` result) as well as a `grid`, a format 4 file (with or without its wrapper)
  or a format 2/3 file. Beats per bar come from `time_signature` (4 when there is none); a
  format 4 grid's `beats_per_bar` is still read. New `audial.grid.beats_per_bar()`.
- `audial segment`, `audial features`, `audial tags` and `audial lyrics` print the new fields
  (the key, loudness per section, genres and each part's tags, when the vocals start).

### Updating a 1.x script

| 1.x | 2.0 |
|---|---|
| `result["audio_segmentation"]`, `result["segmentation"]` | `result["analysis"]` |
| `["mode"]` (dance or song) | `["structure"]` |
| `["song_analysis"]["key"]` | `["key"]` (and `["camelot"]`) |
| `["song_analysis"]["energy"]`, `danceability`, `mode`, `mode_confidence`, `tatum` | `["features"][...]` |
| `["song_analysis"]["loudness"]` | `["features"]["loudness_lufs"]` |
| `["segment_analysis"][i]["energy"]` | `["sections"][i]["energy"]` (`loudness` is `loudness_lufs`) |
| `["song_analysis"]["genre"]`, `song_tags.full` | `["tags"]["genres"]`, `["tags"]["instruments"]`, `["tags"]["moods"]` |
| `song_tags.<part>` | `["tags"]["stems"][part]` (`{"silent": True}` when silent) |
| `["song_analysis"]["description"]` | `["description"]` |
| `["song_analysis"]["lyrics_lines"]` | `["lyrics"]["lines"]` |
| `["first_vocal_beat_time"]` | `["lyrics"]["vocal_start"]` |
| `["song_start"]` | `["bar1"]` (`lead_in` covers the time before it) |
| `phrases`, `mood`, `filtered_segments`, `segment_classifications`, `bar_analysis`, `timebase`, `mode_source`, artist tags | gone |
| `grid["beats_per_bar"]` | `audial.grid.beats_per_bar(analysis)` (from `time_signature`) |
| `beat_times`, `bar_times` (added by default) | `audial.grid.beats_of(result)`, or `expand_beats=True` |
| `audio_features()["song"]` | `audio_features()["features"]`, with `["key"]` beside it |
| `tags()["genre"]`, `tags()["song_tags"]` | `tags()["genres"]`, `["instruments"]`, `["moods"]`, `["stems"]` |
| `lyrics()["first_vocal_beat_time"]`, `["is_instrumental"]`, `["lyrics"]` | `lyrics()["vocal_start"]`, `not lyrics()["lines"]`, the words of `lines` joined |

## 1.8.0

- New `AudialLimitReached` (a subclass of `AudialAPIError`), raised when the account has used
  all its API calls for the month (HTTP 402, code `API_LIMIT_REACHED`). It has `limit`, `used`,
  `resets_at` (a UTC `datetime`) and `upgrade_url`, and its message is one line, e.g.
  "Monthly API limit reached (100/100). Resets 2026-12-23. More calls: https://audialmusic.ai/product/pricing".
  It is final until the reset, so the SDK makes one request and does not retry. The free
  allowance running out is still `SubscriptionRequiredError`.
- A 429 (5 calls a minute per account) now waits at least as long as the `Retry-After` header
  says before the SDK retries; without the header the old backoff applies.
- New `audial.usage()` returns the `api` block of `/functions/allowance`: `plan`,
  `monthlyLimit`, `used`, `remaining`, `topupRemaining`, `resetsAt` (ms). `None` if absent.

## 1.7.1

- `generate_music()` now returns the run's generation metadata in `result["metadata"]`. Until
  now it was always `{}`: the SDK looked for it under `analysis`, where the API doesn't store it.
- When you leave out the lyrics for text to music (and `instrumental` is False), Audial writes
  lyrics from your prompt and sings them. They come back in
  `result["metadata"]["written_lyrics"]`, and `generate_music()` prints them. Before, the
  vocals had no words. Pass `instrumental=True` for no vocals.
- `result["metadata"]["audio_seconds"]` has the length of each file.
- Docs: `audio_duration` goes up to 360 s (not 600); longer values are capped. Without it the
  length follows the lyrics, and a cover follows its reference.

## 1.7.0

- `audial.tags()` returns the tags exactly as the Audial website shows them: `genre` (display
  names, with no `---`: use them as they are), `song_tags`, `description` and `warnings`.
- `song_tags` has five parts: `full` (the mix, with `artist_tags`), `drums`, `bass`, `melody` and
  `vocals`. A part whose stem is silent has `"silent": True` and empty lists. Tracks analysed
  before this release have the first three parts only.
- `description` is a short written description of the track, `""` when there is none.
- `tags_version`, `source` and `extra_tags` are no longer returned.
- `audial tags` prints the description first, then the genres as they are, then each part.

## 1.6.0

- Analysis is faster and needs only the mix.
- Features, tags and lyrics are separate calls on an analysis.
- Lyrics now come with word timings.
- Analysis files describe beats with a tempo map (`grid`); the SDK still returns `beat_times`
  and `bar_times`.
- Energy and danceability were rebuilt and now differ between tracks and sections.
- Loudness now follows the broadcast standard over both channels and reads 3–6 LU higher than
  before.

### In the SDK

- `audial.segment(file)` is one call that answers in about half a minute and returns an
  `analysis_id`. Without `features` it no longer makes features, tags or lyrics: add them with
  `audial.audio_features(analysis_id)`, `audial.tags(analysis_id)` and
  `audial.lyrics(analysis_id)`, or pass `features=[...]` as before (the `segmentation` pipeline,
  which takes longer).
- `segment()` returns the analysis with every add-on so far (`audio_segmentation`, also under its
  1.5 name `segmentation`) and saves it as `analysis.json`.
- New `segment()` parameters: `edm` (dance or song section names) and `expand_beats`.
  `expand_beats=True`, the default in 1.6, adds `beat_times` and `bar_times` computed from `grid`.
  2.0 makes it opt-in, and a one-time `FutureWarning` says so.
- `segment()` keeps its 1.5 parameters and their order. `components` and `analysis_type` are
  accepted and ignored (deprecated). The new `edm`, `expand_beats` and `max_wait` are keyword-only.
- Tags, lyrics and sample packs read the analysis's stems, which are made automatically. While
  they are being made the API answers `409 STEMS_NOT_READY`; the add-on functions keep trying for
  up to `wait_s` seconds (default 600).
- `audial.generate_samples(analysis_id=...)` makes a sample pack from an analysis's stems and
  sections. `file_path` is optional when `analysis_id` is given.
- `audial.grid`: `expand()`, `beat_times()`, `bar_times()` and `beats_of()` for the tempo map.
- `AudialAPIError.code` holds the API's error code (`STEMS_NOT_READY`, `ADDON_UNAVAILABLE`, …).
- CLI: `audial features`, `audial tags` and `audial lyrics` take an analysis id or a file (a file
  is analysed first). `audial segment` runs the fast analysis unless `--features` is given, and
  gains `--edm`/`--no-edm` and `--json`. `audial generate-samples --analysis-id`. `python -m
  audial` runs the CLI.
- Pipelines report the API's step names: `segmentation` then `add-ons`, and `prepare` then
  `sample-pack`.
