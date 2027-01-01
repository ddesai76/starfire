#!/usr/bin/env bash

# release.sh:     STAMP, CHECK, COMMIT, TAG AND PUSH A STARFIRE GARNET RELEASE
# AUTHOR:         DANIEL DESAI
# UPDATED:        2027-01-01
# VERSION:        5.3.3
#
# garnet/release.sh 5.N.N ["commit message"], from main with the release's work in place (new files git-added first; Linux: GNU sed).
# Stamps garnet/starfire.py's VERSION line (its codename kept: edit it there for a new one) and UPDATED, runs the regression, commits,
# pushes and tags v<VERSION>. release.yml then runs the regression on Linux, Windows and macOS, publishes the release with both
# binaries, and rebuilds signet-lang.org, whose /starfire tagline follows the release.

set -euo pipefail
cd "$(dirname "$0")"

V=${1:?usage: garnet/release.sh 5.N.N [message]}
[[ $V =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "release.sh: $V isn't N.N.N" >&2; exit 1; }
OLD=$(sed -n 's/^# VERSION: *\([0-9.]*\).*/\1/p' starfire.py | head -1)
NAME=$(sed -n 's/^# VERSION: *[0-9.]* *(\(.*\)).*/\1/p' starfire.py | head -1)
MSG=${2:-"Starfire $V"}
TODAY=$(date +%F)
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || { echo "release.sh: not on main" >&2; exit 1; }
! git rev-parse -q --verify "refs/tags/v$V" >/dev/null || { echo "release.sh: v$V is already tagged" >&2; exit 1; }
[ "$V" != "$OLD" ] || { echo "release.sh: starfire.py is already $V" >&2; exit 1; }
# The release's work must be in place: 5.1.0 went out as its version stamp alone
[ -n "$(git status --porcelain --untracked-files=no)" ] || { echo "release.sh: nothing changed: apply the release's work first" >&2; exit 1; }
NEW=$(git ls-files --others --exclude-standard -- static tests ../signet.py ../SIGNET.md)   # run from garnet/
[ -z "$NEW" ] || { echo "release.sh: git add these first (git add -u skips new files):" >&2; echo "$NEW" >&2; exit 1; }

sed -i -e "1,8s/^# VERSION: .*/# VERSION:        $V${NAME:+ ($NAME)}/" -e "1,8s/^# UPDATED: .*/# UPDATED:        $TODAY/" starfire.py
git --no-pager diff --stat

# The regression from source: a failure stops here, before anything is committed (release.yml tests the binaries)
python3 tests/regress.py starfire.py

git add -u
git commit -m "$MSG"
git --no-pager log --oneline -1
git push origin main
git tag "v$V"
git push origin "v$V"
echo "release.sh: v$V pushed; release.yml runs the regression, publishes the release and rebuilds signet-lang.org"
