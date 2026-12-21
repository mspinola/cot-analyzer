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
# The weeks come from origin/main, not the checkout: each run fetches main and renders the
# consensus/ folder as merged, so a week is live within the hour of its pull request
# merging, with no git pull on the VPS (the renderer code is still the checkout's, which
# only changes with a pull and a restart like any deploy). If the fetch fails, it falls back
# to the checkout's consensus/ and says so. --local renders the checkout's files instead
# (a hand preview of an unmerged week). Needs no store, no params.yaml, nothing from .env.
# docs/consensus-publishing.md has the whole picture.
#
#   scripts/publish_consensus.sh              # rebuild and publish if changed
#   scripts/publish_consensus.sh --dry-run    # rebuild, say what would be pushed
#   scripts/publish_consensus.sh --local      # use this checkout's consensus/, not main's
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

_local=0
_args=()
for _a in "$@"; do
    if [ "$_a" = "--local" ]; then _local=1; else _args+=("$_a"); fi
done

_tmp="$(mktemp -d)"
_weeks="$(mktemp -d)"
trap 'rm -rf "$_tmp" "$_weeks"' EXIT
if [ "$_local" -eq 0 ] && git -C "$REPO" fetch -q origin main 2>/dev/null \
        && git -C "$REPO" archive FETCH_HEAD consensus | tar -x -C "$_weeks" 2>/dev/null \
        && [ -d "$_weeks/consensus" ]; then
    export CONSENSUS_DIR="$_weeks/consensus"
    echo "publish_consensus.sh: weeks from origin/main ($(git -C "$REPO" rev-parse --short FETCH_HEAD))"
elif [ "$_local" -eq 0 ]; then
    echo "publish_consensus.sh: could not read origin/main; using the checkout's consensus/" >&2
fi
echo "publish_consensus.sh: $(date '+%Y-%m-%d %H:%M %Z') rendering"
_files="$(PYTHONPATH="$REPO/src" "$_PY" scripts/export_consensus_page.py "$_tmp")"
_extras=()
for _f in $_files; do
    [ "$_f" = "index.html" ] || _extras+=(--extra "$_tmp/$_f=$_f")
done
# publish_pages.py is stdlib only; any python3 runs it.
"$_PY" "$PUBLISHER" --dashboard "$_tmp/index.html" --key consensus \
    --cname consensus.bluemagicai.com --pages-dir "$PAGES_DIR" ${_extras[@]+"${_extras[@]}"} ${_args[@]+"${_args[@]}"}

# The weekly email, once the week is live: send_consensus_email.py mails a week only once,
# only when CONSENSUS_EMAIL=1 (in .env on the VPS), and never on a dry run or a --local
# preview. Same CONSENSUS_DIR, so it mails the week that was just published. A failed send
# does not fail the publish; the next hourly run retries it.
_dry=0
for _a in ${_args[@]+"${_args[@]}"}; do [ "$_a" = "--dry-run" ] && _dry=1; done
if [ "$_dry" -eq 0 ] && [ "$_local" -eq 0 ]; then
    PYTHONPATH="$REPO/src" "$_PY" "$REPO/scripts/send_consensus_email.py" \
        --env-file "$( [ -f "$REPO/.env" ] && echo "$REPO/.env" || echo "$_CHECKOUT/.env" )" \
        || echo "publish_consensus.sh: consensus email failed; the next run retries" >&2
fi
