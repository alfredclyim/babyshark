# GROK — Baby Shark local storage cleanup

## Objective
User explicitly requests deletion of old versions to save MacBook storage. Remove obsolete local generated files and duplicate review packages safely. Do not implement animation or start BS02-B.

Repo: https://github.com/alfredclyim/babyshark
Directory: ~/projects/babyshark
Branch: codex/bs01-blue-shark-rig
Baseline: 9b0c21e0f8b4980e21aff021c628c8208edd393c (BS02-A-R1 implementation). A task-doc-only descendant is expected. Inspect git status and ancestry. No reset, force push, history rewrite or git clean.

## Current state
BS01-B02 accepted reusable library (23 actions), project output/BS01-B02/BlueShark_AnimationLibrary.aep, including its collected dependencies. BS01-A02-R3 accepted side swimming. BS02-A accepted constant beat map at 115.0016 BPM; output/BS02-A/song_timing.json and other timing data remain required by refinement. BS02-A-R1 latest human-review candidate, not approved for singing: 0 confirmed syllables, 0 ASR words, meter unresolved, candidate 7.79–27.84 s. Keep output/BS02-A-R1/ and latest Desktop review ZIP babyshark-bs02-a-r1-review.zip intact. Do not start BS02-B.

## Protected files
- All 11 original Illustrator sources and their hashes, original song (Baby shark extended 2.mp3, SHA256 27aaa1c7809f69ddf8d940767d0e2ad672366cb21aa4685fad43497ee66636f0), original source assets, prepared artwork, any unique private source files, project source code, Git history, manifests and QA reports.
- Current BS01-B02 AEP, collected assets, all footage it references (including any dependencies outside its directory), latest accepted side-view source project and assets, unique editable earlier AEPs and any unverified AEP dependencies. Prior preservation requirements still apply to AEPs and original art. Do not remove these in this cleanup.
- BS02-A canonical timing map, CSV/metadata/QA and relevant evidence needed to reproduce R1, entire BS02-A-R1 output and latest review ZIP. Keep private paths and assets out of Git.

## Execution
1. Inventory sizes using du and filesystem free space before deletion. Limit to this project output directories and Desktop babyshark-specific review packages; do not scan unrelated user folders or delete global Adobe caches. Identify exact path, size, purpose, dependency and reproducibility for each candidate.
2. Verify the current library project and all its collected/linked assets using existing dependency checks and manifest (do not assume older assets are unused). Verify protected source hashes, canonical BS02-A/R1 timing files and latest review archive integrity. If dependency or source status is unknown, retain the file.
3. Delete permanently only demonstrably obsolete generated review videos, old rendered previews/contact sheets, scratch exports and temporary staging directories, and superseded Desktop review ZIPs whose unique content is preserved locally or verified reproducible from retained source/project assets. Preserve unique QA evidence and any accepted reference demo that cannot be regenerated. Never delete any file merely because its directory name is old. Compare ZIP contents before removing; do not delete the latest R1 ZIP. No deletion outside explicit verified absolute paths; no wildcards, symlink traversal, broad recursive cleanup or emptying Trash. If an old package contains the only copy of unique material, keep it and report. Do not create a duplicate local backup just to claim savings.
4. For legacy AEPs/rig folders that occupy significant space, list their sizes and dependency status separately as candidates for future consolidation, but do not delete them now. A new verified self-contained replacement or user-approved external archive is required before removing unique project baselines.
5. Recheck source hashes, current AEP and dependencies, timing JSON and latest ZIP; rerun relevant validation. Report deleted paths, exact bytes freed, before/after volume free space, retained large files, and any blocked candidates. Write private output/STORAGE_CLEANUP_REPORT.md. No new media or ZIP needed. Commit/push not needed for local generated-file deletion; do not commit private inventory. Keep tracked files unchanged; report final git status. Stop after cleanup.
