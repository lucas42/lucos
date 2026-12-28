# Checking lucos_monitoring from outside avalon

If lucos_monitoring breaks, it can't tell anyone.  So [a GitHub workflow](../.github/workflows/check-monitoring.yml) runs `check.py` every 15 minutes.  If three attempts in a row fail, it opens an issue in this repo and assigns it to lucas42.  The next passing run closes that issue.

The check fails if any of these is true:

* `https://monitoring.l42.eu/api/status` doesn't return valid JSON within 10 seconds
* More than 10% of the systems in lucos_configy with an `/_info` endpoint have no `fetch-info` check.  This is skipped if the list can't be read from GitHub
* There are no `circleci` checks, no scheduled job checks, or no `fetch-info` checks
* More than half of the `fetch-info` checks aren't healthy

GitHub can run scheduled workflows late, or skip them, so this isn't a fast alarm.

## Testing

* **Unit tests:** `python3 -m unittest discover monitoring-check`.  The responses in `fixtures` were saved on 2026-12-28
* **The alert itself:** run the workflow by hand with `force_failure` ticked
