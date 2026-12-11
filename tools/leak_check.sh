#!/usr/bin/env bash
# Fails if secret-looking strings appear in the tracked tree or anywhere in git history.
# Add your own personal patterns (email, phone, hostnames) to tools/leak_patterns.local,
# one extended regex per line; that file is gitignored so the patterns never get published.
set -u
cd "$(dirname "$0")/.."
PAT='sk-ant-|ghp_[A-Za-z0-9]{20}|github_pat_|xox[bp]-|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|password *= *["'"'"'][^"'"'"']+'
# CI: put the same patterns (one per line) in a repository secret named LEAK_PATTERNS.
if [ -n "${LEAK_PATTERNS:-}" ]; then
  while IFS= read -r l; do [ -n "$l" ] && PAT="$PAT|$l"; done <<< "$LEAK_PATTERNS"
fi
if [ -f tools/leak_patterns.local ]; then
  while IFS= read -r l; do [ -n "$l" ] && PAT="$PAT|$l"; done < tools/leak_patterns.local
fi
fail=0
echo "== tracked tree =="
if git grep -nIiE "$PAT" -- . ':(exclude)tools/leak_check.sh'; then fail=1; else echo "clean"; fi
echo "== git history =="
hist=$(git log -p --all --no-color 2>/dev/null | awk '
  /^diff --git / { skip = ($0 ~ /tools\/leak_check\.sh/); next }
  skip { next }
  /^[+-]/ && !/^(\+\+\+|---)/ { print }
' | grep -E -i "$PAT")
if [ -n "$hist" ]; then echo "$hist"; fail=1; else echo "clean"; fi
[ "$fail" -eq 0 ] && echo "leak check passed" || echo "LEAK CHECK FAILED"
exit "$fail"
