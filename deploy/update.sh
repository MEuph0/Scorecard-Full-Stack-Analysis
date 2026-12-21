#!/usr/bin/env bash
# Put the newest code on the server, and go back if it doesn't work.
#   sudo bash /opt/scorecard/deploy/update.sh            current branch
#   sudo bash /opt/scorecard/deploy/update.sh main       switch to main
set -euo pipefail

# Everything sits in a function because git replaces this file while it runs.
# bash reads a function completely before running it, so that is safe.
main() {
  [[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
  cd "$(dirname "$0")/.."
  local branch="${1:-$(git branch --show-current)}" old old_branch
  old="$(git rev-parse HEAD)"
  old_branch="$(git branch --show-current)"
  [[ -n "$branch" ]] || { echo "Name a branch, for example: update.sh main" >&2; exit 1; }

  git fetch -q origin "+refs/heads/$branch:refs/remotes/origin/$branch"
  git checkout -q -B "$branch" "origin/$branch"
  echo "Updating ${old:0:7} -> $(git rev-parse --short HEAD) ($branch)"

  if bash deploy/apply_config.sh && bash deploy/health_check.sh; then
    echo "Updated."
  else
    echo "The new version failed. Going back to ${old:0:7}." >&2
    journalctl -u scorecard-web -n 20 --no-pager >&2 || true
    git checkout -q -B "${old_branch:-main}" "$old"
    bash deploy/apply_config.sh && bash deploy/health_check.sh
    exit 1
  fi
}
main "$@"; exit
