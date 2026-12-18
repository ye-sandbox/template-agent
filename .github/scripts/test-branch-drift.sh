#!/usr/bin/env bash
# Exercise drift failures against disposable local refs; never mutate source refs.
set -euo pipefail
SOURCE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/branch-drift-test.XXXXXX")"
trap 'rm -rf "$TEST_ROOT"' EXIT INT TERM

git init --quiet "$TEST_ROOT/repo"
for branch in main greenfield brownfield blackbox harvester infra baremetal; do
  source_ref=""
  for candidate in "refs/heads/$branch" "refs/remotes/origin/$branch"; do
    if git -C "$SOURCE_ROOT" rev-parse --verify "$candidate" >/dev/null 2>&1; then
      source_ref="$candidate"
      break
    fi
  done
  if [ -z "$source_ref" ]; then
    echo "Missing source branch: $branch" >&2
    exit 1
  fi
  git -C "$TEST_ROOT/repo" fetch --quiet --no-tags "$SOURCE_ROOT" "$source_ref:refs/remotes/origin/$branch"
done

mkdir -p "$TEST_ROOT/repo/.github/scripts"
cp "$SOURCE_ROOT/.github/scripts/check-branch-drift.sh" "$TEST_ROOT/repo/.github/scripts/check-branch-drift.sh"
cd "$TEST_ROOT/repo"
export GIT_AUTHOR_NAME="Contract Test" GIT_COMMITTER_NAME="Contract Test"
export GIT_AUTHOR_EMAIL="test@example.invalid" GIT_COMMITTER_EMAIL="test@example.invalid"
export GIT_INDEX_FILE="$TEST_ROOT/index"
PASSED=0

expect() {
  local expected="$1" signature="$2" actual=0
  bash .github/scripts/check-branch-drift.sh > "$TEST_ROOT/output" 2>&1 || actual=$?
  if [ "$actual" -ne "$expected" ] || ! grep -Fq "$signature" "$TEST_ROOT/output"; then
    cat "$TEST_ROOT/output" >&2
    echo "FAIL: expected exit $expected and diagnostic '$signature'; got $actual" >&2
    exit 1
  fi
  PASSED=$((PASSED + 1))
  echo "PASS: $signature"
}

prepare() {
  git read-tree origin/greenfield
  git show "origin/greenfield:$1" > "$TEST_ROOT/content"
}

publish() {
  local path="$1" blob tree commit
  blob="$(git hash-object -w "$TEST_ROOT/content")"
  git update-index --add --cacheinfo 100644 "$blob" "$path"
  tree="$(git write-tree)"
  commit="$(printf '%s\n' 'test: mutate disposable contract' | git commit-tree "$tree" -p origin/greenfield)"
  git update-ref refs/heads/greenfield "$commit"
}

expect 0 '0 drift detected'

# Missing .env.example
prepare .env.example
git update-index --force-remove .env.example
tree="$(git write-tree)"
commit="$(printf '%s\n' 'test: remove .env.example' | git commit-tree "$tree" -p origin/greenfield)"
git update-ref refs/heads/greenfield "$commit"
expect 1 "missing .env.example"

# Missing .env in .gitignore
prepare .gitignore
grep -vx '\.env' "$TEST_ROOT/content" > "$TEST_ROOT/next"
mv "$TEST_ROOT/next" "$TEST_ROOT/content"
publish .gitignore
expect 1 "missing mandatory safety rule: '.env'"

# Tier 2 ceremony leaked in .agent/TASK.md
prepare .agent/TASK.md
printf '\n- [ ] **[01.9]** `[BATCH: B1]` ceremony\n' >> "$TEST_ROOT/content"
publish .agent/TASK.md
expect 1 "TASK.md contains Tier 2 orchestration ceremony"

# Missing '- [ ]' checklist items in .agent/TASK.md
prepare .agent/TASK.md
sed 's/^- \[ \]/- /' "$TEST_ROOT/content" > "$TEST_ROOT/next"
mv "$TEST_ROOT/next" "$TEST_ROOT/content"
publish .agent/TASK.md
expect 1 "TASK.md missing '- [ ]' checklist items"

# Task heading ban in .agent/NOTES.md
prepare .agent/NOTES.md
printf '\n## [Task 01.1] Forbidden heading\n' >> "$TEST_ROOT/content"
publish .agent/NOTES.md
expect 1 "violates heading ban with task-specific heading"

# Stale spec anchor reference in .agent/NOTES.md
prepare .agent/NOTES.md
printf '\nSee .agent/scratch/specs/00-00.md\n' >> "$TEST_ROOT/content"
publish .agent/NOTES.md
expect 1 "NOTES.md still references removed '.agent/scratch/specs/' anchors"

# Missing No Agent Attribution Trailers directive
prepare AGENTS.md
sed '/No Agent Attribution Trailers/d' "$TEST_ROOT/content" > "$TEST_ROOT/next"
mv "$TEST_ROOT/next" "$TEST_ROOT/content"
publish AGENTS.md
expect 1 "AGENTS.md missing core directive marker 'No Agent Attribution Trailers'"

# Missing Hermetic Skills directive
prepare AGENTS.md
sed '/Hermetic Skills/d' "$TEST_ROOT/content" > "$TEST_ROOT/next"
mv "$TEST_ROOT/next" "$TEST_ROOT/content"
publish AGENTS.md
expect 1 "AGENTS.md missing core directive marker 'Hermetic Skills'"

# Broken init.sh syntax
prepare init.sh
printf '\nif [ ; then\n' >> "$TEST_ROOT/content"
publish init.sh
expect 1 "Syntax error in init.sh"

echo "Branch drift regression tests: $PASSED passed"
