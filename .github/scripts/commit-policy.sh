#!/bin/sh
# Commit policy for the Autonoetic repository (see mvp1/README.md, section 10).
#
#   1. Commit authors must be listed in .github/commit-authors.txt.
#   2. Commit messages must not contain Claude/Anthropic co-author lines or any
#      AI attribution ("Generated with ..."), including in squash and merge messages.
#
# Usage:
#   commit-policy.sh --message-file <file>   # used by .githooks/commit-msg
#   commit-policy.sh --author <name>         # used by .githooks/pre-commit
#   commit-policy.sh --range <rev-range>     # used by CI: checks every commit in the range
set -eu

ROOT=$(git rev-parse --show-toplevel)
ALLOW_LIST="$ROOT/.github/commit-authors.txt"
PATTERN='co-authored-by:.*(claude|anthropic)|noreply@anthropic\.com|generated (with|by) \[?claude'

fail() {
  echo "commit-policy: $*" >&2
}

allowed_author() {
  [ -f "$ALLOW_LIST" ] || { fail "missing $ALLOW_LIST"; return 1; }
  grep -v '^[[:space:]]*#' "$ALLOW_LIST" | sed 's/[[:space:]]*$//' | grep -Fxq -- "$1"
}

check_author() {
  # $1 = author name, $2 = label for messages
  if ! allowed_author "$1"; then
    fail "$2: author '$1' is not in .github/commit-authors.txt."
    return 1
  fi
}

check_message_file() {
  # $1 = file holding the commit message, $2 = label for messages
  if grep -Eiq "$PATTERN" "$1"; then
    fail "$2: Claude/Anthropic co-author or AI attribution lines are not allowed:"
    grep -Ein "$PATTERN" "$1" >&2 || true
    return 1
  fi
}

case "${1:-}" in
  --message-file)
    check_message_file "$2" "commit message"
    ;;
  --author)
    check_author "$2" "commit"
    ;;
  --range)
    status=0
    tmp=$(mktemp)
    for sha in $(git rev-list "$2"); do
      short=$(git rev-parse --short "$sha")
      check_author "$(git log -1 --format=%an "$sha")" "$short" || status=1
      case "$(git log -1 --format=%ae "$sha")" in
        *anthropic*) fail "$short: author email is not allowed."; status=1 ;;
      esac
      git log -1 --format=%B "$sha" > "$tmp"
      check_message_file "$tmp" "$short" || status=1
    done
    rm -f "$tmp"
    if [ "$status" -eq 0 ]; then
      echo "commit-policy: all commits in $2 pass."
    fi
    exit "$status"
    ;;
  *)
    echo "usage: $0 --message-file <file> | --author <name> | --range <rev-range>" >&2
    exit 2
    ;;
esac
