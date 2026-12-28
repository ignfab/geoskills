#!/usr/bin/env bash
# Install every skill with the Skills CLI into a temporary folder and compare each copy with
# its source. Run it from anywhere; it needs Node.js and network access to the npm registry,
# and changes nothing in the repository or in your own agent folders.
set -euo pipefail

cli=skills@1.12.2
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/home" "$work/project"
cd "$work/project"

if ! HOME="$work/home" DISABLE_TELEMETRY=1 npx --yes "$cli" add "$root" \
    --skill '*' --agent claude-code --yes --copy >"$work/install.log" 2>&1; then
  cat "$work/install.log" >&2
  exit 1
fi

expected=0
for skill in "$root"/skills/*/*/; do
  name=$(basename "$skill")
  diff -r --exclude=__pycache__ "$skill" ".claude/skills/$name" \
    || { echo "$name: missing or different after installation" >&2; exit 1; }
  expected=$((expected + 1))
done
installed=$(find .claude/skills -mindepth 2 -maxdepth 2 -name SKILL.md | wc -l)
if [ "$installed" -ne "$expected" ]; then
  echo "$installed skills installed, $expected expected" >&2
  exit 1
fi
echo "OK: $installed skill(s) installed by $cli, identical to their source."
