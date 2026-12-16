#!/usr/bin/env bash
# Rebuild the consensus snapshot site and publish it to consensus.bluemagicai.com.
#
# Two steps, each owned elsewhere:
#   1. scripts/export_consensus_page.py renders every week in consensus/ (index.html for
#      the newest, week-YYYY-MM-DD.html for the rest) and writes nothing when there are
#      no weeks.
#   2. dbmf-tracker's deploy/publish_pages.py --key consensus pushes them to the public
#      consensus-dashboard repo the way the surveys page goes up: noindex + robots.txt,
#      the view beacon (p=consensus, allowlisted in src/routing.py) and GoatCounter
#      (/consensus), one force-pushed commit, and NOTHING pushed when no page changed.
#      Every older week goes up as an --extra, every run: the publish writes exactly the
#      files it is given, so a week left out would be deleted from the site.
#
# A new week reaches the site when its JSON is merged and pulled on the VPS; the cron line
# (server-side/publish-consensus.cron) publishes within the hour, or run this by hand
# right after the pull. Needs no store, no params.yaml and nothing from .env.
# docs/consensus-publishing.md has the whole picture.
#
#   scripts/publish_consensus.sh              # rebuild and publish if changed
#   scripts/publish_consensus.sh --dry-run    # rebuild, say what would be pushed
#
# Extra arguments go to publish_pages.py. CONSENSUS_PAGES_DIR overrides the clone (default
# consensus-dashboard beside the workspace: ~/code/ on the Mac, /root/ on the VPS);
# DBMF_TRACKER overrides the publisher checkout (default the workspace's dbmf-tracker).
set -euo pipefail

cd "$(dirname "$0")/.." || exit 1
REPO="$(pwd)"
_git_common="$(git -C "$REPO" rev-parse --git-common-dir 2>/dev/null || true)"
case "$_git_common" in
    "") _CHECKOUT="$REPO" ;;
    /*) _CHECKOUT="$(cd "$_git_common/.." && pwd)" ;;
    *)  _CHECKOUT="$(cd "$REPO/$_git_common/.." && pwd)" ;;
esac
_WORKSPACE="$(cd "$_CHECKOUT/.." && pwd)"

_PY="$REPO/.venv/bin/python"
[ -x "$_PY" ] || _PY="$_CHECKOUT/.venv/bin/python"
PAGES_DIR="${CONSENSUS_PAGES_DIR:-$(cd "$_WORKSPACE/.." && pwd)/consensus-dashboard}"
PUBLISHER="${DBMF_TRACKER:-$_WORKSPACE/dbmf-tracker}/deploy/publish_pages.py"
[ -f "$PUBLISHER" ] || { echo "publish_consensus.sh: no publisher at $PUBLISHER" >&2; exit 1; }

_tmp="$(mktemp -d)"
trap 'rm -rf "$_tmp"' EXIT
echo "publish_consensus.sh: $(date '+%Y-%m-%d %H:%M %Z') rendering"
_files="$(PYTHONPATH="$REPO/src" "$_PY" scripts/export_consensus_page.py "$_tmp")"
_extras=()
for _f in $_files; do
    [ "$_f" = "index.html" ] || _extras+=(--extra "$_tmp/$_f=$_f")
done
# publish_pages.py is stdlib only; any python3 runs it.
"$_PY" "$PUBLISHER" --dashboard "$_tmp/index.html" --key consensus \
    --cname consensus.bluemagicai.com --pages-dir "$PAGES_DIR" ${_extras[@]+"${_extras[@]}"} "$@"
