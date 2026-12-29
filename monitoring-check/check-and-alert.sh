#!/bin/bash
# Runs check.py once, then opens or closes the alert issue.  Fails only if it couldn't do that.
# Needs GH_TOKEN, ISSUES (the API path of a repo's issues) and RUN_URL.  FORCE_FAILURE=true tests the alert.
set -euo pipefail

TITLE="lucos_monitoring is down or missing checks"

failed=false
if [ "${FORCE_FAILURE:-}" = true ]; then
  failed=true
  problems="- **This is a test:** the failure was forced by hand"
else
  problems=$(python3 "$(dirname "$0")/check.py") || failed=true
fi

# Only issues opened by this workflow's token count, as anyone can open one with the same title
open_issue=$(gh api "$ISSUES?state=open&per_page=100&creator=github-actions%5Bbot%5D" --jq "[.[] | select(.title == \"$TITLE\")][0].number // empty")

if [ "$failed" = true ] && [ -n "$open_issue" ]; then
  echo "Issue $open_issue is already open"
elif [ "$failed" = true ]; then
  gh api "$ISSUES" --jq .html_url -f title="$TITLE" -f 'assignees[]=lucas42' -f body="The check of https://monitoring.l42.eu from outside avalon has failed, @lucas42:

${problems:-- The check itself crashed}

Other alerts may not be getting through. [This run]($RUN_URL) has the details. This issue closes by itself the next time the check passes."
elif [ -n "$open_issue" ]; then
  gh api "$ISSUES/$open_issue/comments" --silent -f body="[The check has passed again]($RUN_URL), so I'm closing this."
  gh api "$ISSUES/$open_issue" --method PATCH --silent -f state=closed -f state_reason=completed
  echo "Closed issue $open_issue"
fi
