# Incident: prune-backups failed whenever a second prune ran at the same time, and blamed the network

| Field | Value |
|---|---|
| **Date** | 2026-07-04 to 2026-11-22 (intermittent) |
| **Duration** | Failed or short `prune-backups` runs on 10 days between 2026-07-04 and 2026-11-22; check red for 9h36m on 2026-08-28 and 13h20m on 2026-11-22 |
| **Impact** | No user-facing outage and no backups lost. Failed prune runs, and a failure message (`host unreachable`) that sent diagnosis the wrong way for four and a half months |
| **Severity** | Reliability (monitoring and diagnosis) |
| **Services affected** | lucos_backups (`prune-backups`, against the copies on xwing, aurora, salvare and avalon) |
| **Detected by** | SRE ops check (the `prune-backups` monitoring check) |

---

## Summary

**What happened.** On 10 days between July and November, the production `prune-backups` job failed, or pruned less than expected, because a second prune was deleting the same backups at the same moment. The job can't cope with files vanishing underneath it: GNU `find` and BusyBox `rm -rf` both exit with errors when an entry disappears mid-walk, and the run counts the whole host as failed. It then reported every failed host as `host unreachable`, so each occurrence was read as a network problem, and later as the job racing itself. Neither was true.

**Where the second prune came from.** A development copy of `lucos_backups` on lucas42's laptop, which runs the same schedule as production (prune at 04:49) and takes its host list from configy. Whenever the laptop was running it, its prune overlapped production's. It was identified on 2026-11-22 and stopped.

**What it did and didn't damage.** Nothing was lost. Every prune applied the same retention rule, so the two runs were deleting the same already-expired backups, and a full ladder check on xwing and salvare found every kept backup present. Aurora couldn't be checked (see "Not verified").

**The fix that matters** is making `prune-backups` handle a concurrent deletion, and name its failures accurately, so the next collision (from whatever source) neither breaks the run nor points at the network: lucas42/lucos_backups#365.

---

## Terms used in this report

- **Retention rule**: `toKeep` in `src/classes/backup.py`. It keeps every daily backup for a week, backups whose day of the month is divisible by 6 for five weeks, the 6th of each month for a year, and 6 January after that. A backup with only one instance (a one-off file) is never pruned.
- **Cohort**: all the backups from one date, across every volume and repository. A cohort becomes prunable all at once, so two prunes on the same day target the same cohort.

---

## Timeline

| Time (UTC) | Event |
|---|---|
| 2026-07-04 04:49 | First recorded collision. The development copy's prune deletes 747 (a two-cohort day: exactly what the rule allows). Production's prune fails on vanished files: the first occurrence on lucas42/lucos_backups#365 |
| 2026-07-05, 07-06 | Collisions again. Production fails on 07-05 and prunes only 257 on 07-06 against a ~380 baseline |
| 2026-08-18 → 08-30 | Development prunes on eight days. Production fails on 08-20, 08-27 and 08-28 and prunes below baseline on 08-21 (271) and 08-23 (263) |
| 2026-08-28 | The check is red for 9h36m. Diagnosed, wrongly, as the job racing itself; a `-ignore_readdir_race` fix was proposed on #365 |
| 2026-10-20 | Another development session (its own prune fails on aurora's photos snapshot) |
| 2026-11-21 04:49 | Collision. Production's `rm -rf` of aurora's expired photos snapshot loses its own top-level directory mid-run (1,484 ENOENT lines), and xwing's listing sees files vanish. Reported as `Prune failed for: aurora.lan/lucos_photos_photos, xwing.s.l42.eu (host unreachable)` |
| 2026-11-22 04:49–04:50 | Same again (448 ENOENT lines on aurora). xwing's directories change at 04:50:30 and 04:50:33, after production's run had finished at 04:50:26.94 |
| 2026-11-22 04:51 | `prune-backups` turns red (two consecutive failed runs) |
| 2026-11-22 ~16:30 | SRE ops check concludes there is a second deleter. One probe wrongly ruled out the development environment (see "What Was Tried That Didn't Work") |
| 2026-11-22 ~17:30 | lucas42 suggests the laptop's development copies. The router log confirms a `lucos_backups` client from the home network since 2026-11-20 17:03 |
| 2026-11-22 ~17:45 | Retention ladder verified intact on xwing and salvare. lucas42 stops the laptop's containers |
| 2026-11-22 18:11:39 | Ad-hoc `prune-backups` rerun clean; check healthy |
| 2026-11-22 after 18:11 | lucas42 supplies the development container's log: 14 sessions since 07-04, covering every #365 failure date |
| 2026-11-23 04:55:04 | First scheduled prune since: success, 403 pruned (the normal one-cohort count). Every run recorded since has succeeded. The direct traffic evidence for that morning was lost to later restarts, so this rests on the outcome |
| 2026-11-30 21:40 → 22:58 | The development stack comes back, presumably after an OrbStack restart (the containers were stopped, not removed, and use `restart: always`). Its `lucos_backups` fetched configy at 22:03. lucas42 stops it again; verified gone at its 23:03 slot. It never reached a scheduled prune, so no collision |

---

## Analysis

### Why a concurrent prune breaks the run

`prune-backups.py` handles one host at a time. For each, it lists the backups, works out which the retention rule no longer keeps, and deletes them. It assumes nothing else is deleting on that host while it runs. When something is:

- GNU `find`, walking a tree another process is deleting, exits 1 on any entry that disappears mid-walk.
- BusyBox `rm -rf` on aurora reports `unable to remove … No such file or directory` for entries already gone, and at the end fails on its own top-level directory.

Either exception ends that host's prune, and the run fails. Nothing was at risk from the deletions themselves: both runs applied the same rule, so a file the production run found missing had been deleted for the same reason it was about to delete it. `Backup.prune()` counts every `rm` it issues, whether or not the target still existed, because `rm -f`/`rm -rf` succeed silently on something already gone. That's why the two runs' counts overlap rather than add up, and why every count stayed within what the rule allows:

| Kind of day | Development count | Production on comparable days |
|---|---|---|
| One cohort due | 374; 396 ×5 | 371–396 |
| Two cohorts due (07-04, 08-28) | 747, 791 | 745–792 |
| One cohort plus a year-old cohort (07-05) | 462 | 525–564 on later one-year days |
| Nothing due (08-25) | 0 | — |

### Why it took four and a half months to diagnose

**One label for every failure.** The per-host `except Exception` in `prune-backups.py` reports any failure as `host unreachable`. A vanished file, a permissions error and a dead network all read the same, and the label pointed every reader at the network. `create-backups.py` has the same pattern (lucas42/lucos_backups#483).

**A plausible wrong explanation.** On 2026-08-28 the failures were put down to the job racing itself. That was never possible, since it handles one host at a time and lists before deleting. The reading came from `docker logs` ordering: stdout is buffered and stderr isn't, so the interleaving doesn't reflect execution order. Two later observations ruled it out: a deletion timestamped after the production process had exited, and an `rm -rf` whose own directory vanished under it.

**The second runner was invisible to production monitoring.** The development copy reports to Loganne and schedule-tracker on the laptop, not production's. The production run's own failures were the only production-side signal, which is why #365 keeps a concurrent deletion visible rather than silently tolerating it (see Follow-up Actions).

### Contributing factor: where the second runner came from

The second prune was a development copy of lucos_backups on lucas42's laptop. A development copy runs the same logic and schedule as production by design, and lucas42 has rejected making its core logic depend on the environment (lucas42/lucos_backups#476). It reached the production hosts because the development credential store held a key the hosts accept (lucas42/lucos_backups#442). It ran whenever the laptop's OrbStack was running, because the compose file uses `restart: always`. lucas42's view (via chat) is that keeping development containers from auto-starting isn't practical without separate development and production configuration for every container, and that he doesn't consider it the primary cause.

Besides pruning, the copy ran `create-backups` at 03:25 on the same days, writing archives under production's filenames. These were taken without pausing the databases (its image predates paused capture, added 2026-09-13), but production's own 15:25 run overwrote every one the same day. Every retained archive carrying a development-run date has an afternoon mtime from production's run. So this did no lasting harm. Its prunes were also correct only because the retention rule hasn't changed since 2024-11; a development build with an in-progress rule change would have pruned to that rule instead.

**What isn't this incident.** avalon is missing every monthly 6th from 2025-12 to 2026-09 for 8 volumes. The retention rule never removes 6ths, so neither prune could have done it, and the shape matches the 2026-09 disk loss and restore (inferred from the shape, not traced).

### Not verified

- **Aurora's retention ladder and archive timestamps.** No agent has access to aurora, which goes through lucas42. The residual risk is bounded: both prunes applied the same rule, and the combined counts match it every day.
- **Whether the development copy wrote snapshot directories on aurora**, and whether those raced production's same-day replacement. Its log, which was filtered to archive and prune lines, shows neither way.
- **Sessions before 2026-07-04.** 07-04 is the first in the supplied log and the first #365 failure.
- **The four seconds between the development prune's end (04:50:26, laptop clock) and xwing's directory changes (04:50:30–33) on 11-22.** It fits only if the laptop's VM clock ran slightly slow, which wasn't checked.

---

## What Was Tried That Didn't Work

- **"The job races itself."** The 2026-08-28 diagnosis, based on misleading log interleaving. Ruled out above.
- **"The dev environment can't authenticate: its key is a placeholder."** The SRE parsed the development `.env` line by line, saw only the first line of a 7-line key, and published "a 36-character placeholder" on lucas42/lucos_backups#365, which ruled out the actual source for about an hour. `creds-shape` would have reported the true shape, and the SRE persona now requires it for credential-content claims.
- **A duplicate cron entry in the production container.** `cat /etc/crontabs/* ; crontab -l` printed the `prune-backups` line twice, but both read the same file. One crontab, one `crond`.
- **sshd auth logs.** Neither the SRE's nor the sysadmin's account can read them, so `journalctl` printing "No entries" is not a negative. The laptop's own log identified the second runner instead.

---

## Follow-up Actions

| Action | Issue / PR | Status |
|---|---|---|
| Make `prune-backups` cope with a concurrent deletion: treat an entry that is already gone as done and keep pruning the rest of the host. Give every failure its real cause, keeping `host unreachable` for a failed SSH connection. How visible a concurrent deletion should remain once it's handled (a distinct failure, a non-failing warning, or a log line) is still to be settled with lucas42 on the ticket | lucas42/lucos_backups#365 | Open; direction pending lucas42 |
| `create-backups` has the same fixed `host unreachable` label, and its failure message names failed volumes without a cause, so the 2026-11-27 failure couldn't be diagnosed once the logs had been cleared | lucas42/lucos_backups#483 | Open |
| Stop storing the production backups key in the development store, and rotate it. This is what stops a development copy reaching the production hosts again, so it removes the source of the collisions | lucas42/lucos_backups#442 | Open, High (for reliability) |
| One-off check of avalon, xwing and salvare for anything left behind by the development copy's access | lucas42/lucos#337 | Awaiting lucas42: lucos-security recommends closing it as not planned, if he accepts the risk on that ticket |
| Sweep for other production-grade credentials in the development store, and warn when a development value equals production's | lucas42/lucos_creds#603, lucas42/lucos_creds#646 | Open |
| *Considered and rejected:* make a non-production lucos_backups refuse to act on production hosts | lucas42/lucos_backups#476 | Closed by lucas42: development logic shouldn't depend on an `environment == production` flag |
| Router nightly schedule-tracker report rejected since 2026-05-15 (found during this investigation, unrelated) | lucas42/lucos_router#114 | Open |

---

## Sensitive Findings

**Were sensitive data, credentials, or security-relevant details involved in this incident?**

[ ] No — nothing in this report has been redacted.
[x] Yes — see note below.

The development credential store held a copy of the production `lucos-backups` SSH key, which is root-equivalent on avalon, xwing and salvare through the `docker` group. `rotate-ssh-key.sh` put it there, from an unknown date before 2026-10-19, which is only when it was first verified. It was readable by anything with development-store access: everyone who pulled lucos_backups' development `.env` (including lucas42's laptop), and the agent personas, which already have equivalent access to production hosts (lucas42/lucos_agent_coding_sandbox#102). lucas42's view (via chat) is that this adds no real exposure, since those with access already have sudo or equivalent on the production hosts. lucos-security reassessed the related follow-ups on 2026-12-01 (see the #442 and #337 rows). This report gives only the key's shape, never its value or fingerprint. Backup filenames from the evidence (photo file names and one-off archive names) have been left out, and only counts are given.
