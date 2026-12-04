#!/usr/bin/env bash
# Validate the plugin and the marketplace manifest. Run from anywhere; CI runs this too.
set -euo pipefail
cd "$(dirname "$0")/.."

fail=0

echo "== plugin"
# Point at plugin.json, not the directory: a directory holding a marketplace
# manifest resolves to the marketplace and the plugin goes unchecked.
if ! claude plugin validate .claude-plugin/plugin.json --strict; then fail=1; fi

echo "== marketplace"
if ! claude plugin validate .claude-plugin/marketplace.json --strict; then fail=1; fi

# Neither of the two commands above opens a SKILL.md; see the checker's docstring.
echo "== skills"
if ! python3 scripts/test-check-skill-frontmatter.py; then fail=1; fi
if ! python3 scripts/test-review-pr-skill.py; then fail=1; fi
if ! python3 scripts/check-skill-frontmatter.py skills; then fail=1; fi

echo "== scripts"
if ! python3 scripts/test-prune-plugin-entries.py; then fail=1; fi
if ! python3 scripts/test-chain-reference.py; then fail=1; fi
if ! python3 scripts/test-clean-predicate.py; then fail=1; fi
if ! python3 scripts/test-merge-gate.py; then fail=1; fi
if ! python3 scripts/test-copilot-loop.py; then fail=1; fi
if ! python3 scripts/test-review-pr.py; then fail=1; fi
if ! python3 scripts/test-workflow-file.py; then fail=1; fi
if ! python3 scripts/test-toolchain.py; then fail=1; fi
if ! python3 scripts/test-serve.py; then fail=1; fi
if ! python3 scripts/test-security-reviewers.py; then fail=1; fi
if ! python3 scripts/test-spec-slices.py; then fail=1; fi
if ! python3 scripts/test-spec.py; then fail=1; fi

# Neither manifest can see the other, so strict validation passes on a version
# disagreement that makes the marketplace advertise a release nobody shipped.
echo "== versions"
plugin_version=$(jq -r '.version' .claude-plugin/plugin.json)
marketplace_version=$(jq -r '.metadata.version' .claude-plugin/marketplace.json)
if [ "$plugin_version" = "$marketplace_version" ]; then
  echo "✔ plugin and marketplace agree on $plugin_version"
else
  echo "✘ plugin is $plugin_version but marketplace metadata is $marketplace_version"
  fail=1
fi

# The agent templates carry frontmatter too, and nothing else opens them. The
# skills themselves are checked by scripts/check-skill-frontmatter.py above.
frontmatter() { awk 'NR==1 && $0!="---" {exit} NR>1 && $0=="---" {exit} NR>1' "$1"; }

# Without this an empty glob is passed through literally and the loop runs once
# on a filename that does not exist, which reads as a failure rather than as
# nothing to check.
shopt -s nullglob

# /finalize-pr and /review-pr find agents by the role in their frontmatter, not by filename,
# and the adopter is asked to teach each one the domain in exactly one place.
# Both are properties of the shipped file, so both are checkable here.
echo "== agent templates"
for template in skills/*/templates/agents/*.md; do
  fm=$(frontmatter "$template")
  name=$(printf '%s\n' "$fm" | sed -n 's/^name:[[:space:]]*//p')
  desc=$(printf '%s\n' "$fm" | sed -n 's/^description:[[:space:]]*//p')
  placeholders=$(grep -c '{{DOMAIN}}' "$template" || true)
  ok=1
  [ -z "$name" ] && { echo "✘ $template: frontmatter has no name"; ok=0; }
  [ -z "$desc" ] && { echo "✘ $template: frontmatter has no description"; ok=0; }
  if [ "$placeholders" -ne 1 ]; then
    echo "✘ $template: $placeholders {{DOMAIN}} placeholders, expected exactly 1"
    ok=0
  fi
  if [ "$ok" -eq 1 ]; then echo "✔ $(basename "$template")"; else fail=1; fi
done

# A skill that cites a file it cannot open is a skill that silently skips a
# step, and nothing in a prose plugin fails loudly when that happens.
#
# .claude/worktrees holds a full checkout per in-flight slice, so walking it
# would judge this repo by another slice's half-written links.
echo "== references"
while IFS= read -r md; do
  while IFS= read -r target; do
    case "$target" in
      "" | http://* | https://* | mailto:* | \#*) continue ;;
    esac
    resolved="$(dirname "$md")/${target%%#*}"
    if [ ! -e "$resolved" ]; then
      echo "✘ $md links to $target, which is not on disk"
      fail=1
    fi
  done < <(grep -oE '\]\([^)]+\)' "$md" | sed -E 's/^\]\(//; s/ +"[^"]*"$//; s/\)$//')
done < <(find . -name '*.md' \
  -not -path './.git/*' \
  -not -path './.claude/worktrees/*' \
  -not -path './node_modules/*' | sort)

exit $fail
