#!/usr/bin/env python3
"""Build the installable extension zip.

    python tools/build.py            # -> dist/audiolink-<version>.zip

Downloads the (tiny) PyAudioWPatch wheels used for Windows live capture from PyPI, checks their
SHA-256 against PyPI's metadata, writes them next to the add-on and lists them in the manifest,
then calls Blender's own `extension build`.  Blender only installs the wheel that matches the
user's platform and Python, so one zip works everywhere.

Set BLENDER=/path/to/blender if it is not on PATH.  Use --no-wheels for a pure-Python zip.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "audiolink")
DIST = os.path.join(ROOT, "dist")
WHEEL_PKG = "PyAudioWPatch"
WHEEL_TAGS = ("cp311-cp311-win_amd64", "cp312-cp312-win_amd64", "cp313-cp313-win_amd64",
              "cp314-cp314-win_amd64")


def fetch_wheels(dest):
    meta = json.load(urllib.request.urlopen("https://pypi.org/pypi/%s/json" % WHEEL_PKG, timeout=30))
    names = []
    for f in meta["urls"]:
        if f["packagetype"] != "bdist_wheel" or not any(t in f["filename"] for t in WHEEL_TAGS):
            continue
        data = urllib.request.urlopen(f["url"], timeout=60).read()
        if hashlib.sha256(data).hexdigest() != f["digests"]["sha256"]:
            sys.exit("checksum mismatch for " + f["filename"])
        os.makedirs(dest, exist_ok=True)
        with open(os.path.join(dest, f["filename"]), "wb") as fh:
            fh.write(data)
        names.append(f["filename"])
        print("  wheel", f["filename"])
    if not names:
        sys.exit("no wheels found")
    return sorted(names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-wheels", action="store_true")
    args = ap.parse_args()
    blender = os.environ.get("BLENDER") or shutil.which("blender")
    if not blender:
        sys.exit("blender not found: set BLENDER=/path/to/blender")

    stage = tempfile.mkdtemp(prefix="audiolink-build-")
    pkg = os.path.join(stage, "audiolink")
    shutil.copytree(SRC, pkg, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "wheels"))
    manifest = os.path.join(pkg, "blender_manifest.toml")
    text = open(manifest).read()
    if not args.no_wheels:
        names = fetch_wheels(os.path.join(pkg, "wheels"))
        text += "\nwheels = [\n%s]\n" % "".join('  "./wheels/%s",\n' % n for n in names)
        # `wheels` must sit before the [permissions] table in TOML
        m = re.search(r"\nwheels = \[.*?\]\n", text, re.S)
        block = m.group(0); text = text.replace(block, "\n")
        text = text.replace("\n[permissions]", block + "\n[permissions]")
    open(manifest, "w").write(text)
    version = re.search(r'^version = "(.+)"', text, re.M).group(1)

    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, "audiolink-%s.zip" % version)
    subprocess.check_call([blender, "--command", "extension", "build", "--source-dir", pkg,
                           "--output-filepath", out])
    shutil.rmtree(stage, ignore_errors=True)
    print("built", out)


if __name__ == "__main__":
    main()
