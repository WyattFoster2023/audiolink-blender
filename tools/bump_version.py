#!/usr/bin/env python3
"""python tools/bump_version.py 0.2.0  -> updates the manifest and stamps CHANGELOG.md.

Then:  git commit -am "Release 0.2.0" && git tag v0.2.0 && git push --follow-tags
The release workflow does the rest (build, GitHub Release, update index)."""
import os
import re
import sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
    sys.exit(__doc__)
v = sys.argv[1]
m = os.path.join(root, "src", "audiolink", "blender_manifest.toml")
s = open(m).read()
s = re.sub(r'^version = ".*"', 'version = "%s"' % v, s, count=1, flags=re.M)
open(m, "w").write(s)
c = os.path.join(root, "CHANGELOG.md")
t = open(c).read()
if "## Unreleased" in t:
    t = t.replace("## Unreleased", "## %s" % v, 1)
else:
    t = t.replace("# Changelog\n", "# Changelog\n\n## %s\n- (describe changes)\n" % v, 1)
open(c, "w").write(t)
print("bumped to", v, "- edit CHANGELOG.md, then commit and tag v" + v)
