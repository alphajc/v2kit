#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
REPO="${1:-alphajc/v2ray-grpc-tls}"
case "$REPO" in *[!a-zA-Z0-9_./-]*|/*|*/../*) echo 'Invalid OWNER/REPO' >&2; exit 1;; esac
[[ "$REPO" =~ ^[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+$ ]] || { echo 'Use OWNER/REPO' >&2; exit 1; }
export GIT_SSH_COMMAND='ssh -F /dev/null -o BatchMode=yes -o ConnectTimeout=12'
REMOTE="git@github.com:$REPO.git"
if ! git -c credential.helper= ls-remote "$REMOTE" >/dev/null 2>&1; then
  if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
    gh repo create "$REPO" --private
  else
    echo "Create an empty private GitHub repository first: https://github.com/new?name=${REPO#*/}&visibility=private" >&2
    echo 'Do not initialize README, license or .gitignore; then rerun this command.' >&2
    exit 2
  fi
fi
if git remote get-url origin >/dev/null 2>&1; then
  [ "$(git remote get-url origin)" = "$REMOTE" ] || { echo 'Existing origin differs; refusing replacement.' >&2; exit 1; }
else
  git remote add origin "$REMOTE"
fi
git -c credential.helper= push -u origin main
printf 'Pushed: https://github.com/%s\n' "$REPO"
