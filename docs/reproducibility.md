# Rebuilding the NASA corpus

The repository keeps source metadata and file hashes in Git, while the downloaded PDFs and HTML files stay under the ignored `corpus/nasa/raw/` directory.

There are two separate questions to answer when rebuilding the corpus:

1. Do the local files match the recorded snapshot?
2. Can the same files still be downloaded from NASA today?

The first question is answered by `sources/nasa.lock.json`. Each SHA-256 value identifies the exact bytes expected for a file. The second depends on NASA continuing to serve those bytes at the recorded URLs.

## Python environment

The reference run used Windows and Python 3.10.11. `requirements-lock.txt` records the installed package versions from that environment. `requirements.txt` is the shorter, portable list of direct dependencies.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt
python -m pytest -q
```

## Verify the snapshot and build an index

```powershell
python scripts\sync_sources.py
python scripts\sync_sources.py
python scripts\sync_and_index.py --variant heading
python scripts\index_status.py --variant heading
```

The first synchronization downloads missing files and validates all 18 hashes. When the complete snapshot is already present, the second run is a no-op that verifies local state. It does not check whether NASA has published a newer revision under a different URL.

The current snapshot ID is `nasa-nodis-procedural-2026-07-13`. A changed file should be captured under a new snapshot ID and reviewed before its lockfile replaces the old one.

## Save the exact files elsewhere

A lockfile can detect a missing or changed file, but it cannot keep NASA's server available. To preserve the exact snapshot, build an archive after synchronization succeeds:

```powershell
python scripts\package_nasa_snapshot.py `
  --output outputs\source-snapshots\nasa-nodis-procedural-2026-07-13.zip
```

The script verifies the manifest, document count, and hashes before writing the archive. It includes the manifest, lockfile, all 18 source files, and a small archive manifest.

The ZIP is intentionally ignored by Git. If this project is published, the archive can be attached to a release or placed in versioned object storage. Record its download URL and SHA-256 in the release notes.

## Restore an archive

Extract the archive into a clean repository root, then run:

```powershell
python scripts\sync_sources.py `
  --manifest sources\nasa.yaml `
  --lock sources\nasa.lock.json `
  --raw-dir corpus\nasa\raw
python scripts\sync_and_index.py --variant heading --force-rebuild
python scripts\run_nasa_eval.py --split development --config improved
```

When all expected files are present and match the lock, `sync_sources.py` does not download them again.

## Evaluation note

The existing holdout has been run and inspected. Keep it for regression testing, but do not use its two failures to tune this configuration and then describe the same result as unseen. A material retrieval change needs new development cases and another untouched holdout.
