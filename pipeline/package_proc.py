"""Build the code file the Snowflake procedure imports (pipeline/snowflake_proc.py, sql/17_snowflake_daily_task.sql).

  python3 -m pipeline.package_proc            -> dist/boost_detector_code.zip (git-ignored) and the list of files to upload

The zip holds code only: detector/, pipeline/, reconcile/ (with the organic curves) and sql/. No data, no models.
MANIFEST.json inside names the git commit and the SHA-256 of every file, so a run can say which code it ran.
Models are uploaded on their own (they are private and never in git).
"""
import argparse
import glob
import hashlib
import json
import os
import subprocess
import zipfile

PARTS = ["detector/*.py", "pipeline/*.py", "reconcile/*.py", "reconcile/*.csv", "sql/*.sql"]
MODELS = "models/boost_detector_v2_3_*.joblib"


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def build(out="dist/boost_detector_code.zip"):
    files = sorted(f for p in PARTS for f in glob.glob(p))
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", *files], capture_output=True, text=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = None, None
    manifest = {"commit": commit, "uncommitted_changes": dirty, "files": {f: sha(f) for f in files}}
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f)
        z.writestr("MANIFEST.json", json.dumps(manifest, indent=1))
    return out, manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="dist/boost_detector_code.zip")
    a = ap.parse_args()
    out, m = build(a.out)
    print(f"wrote {out}: {len(m['files'])} files, commit {m['commit']}"
          + (" (WITH UNCOMMITTED CHANGES: commit first)" if m["uncommitted_changes"] else ""))
    models = sorted(glob.glob(MODELS))
    print("upload to the stage (sql/17 step 2):")
    print(" ", out)
    for f in models:
        print(" ", f, sha(f)[:16])
    if len(models) != 6:
        print(f"WARNING: {len(models)} v2.3 model files found, 6 needed")


if __name__ == "__main__":
    main()
