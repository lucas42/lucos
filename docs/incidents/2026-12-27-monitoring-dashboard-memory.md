# Incident: avalon slowed to a crawl by lucos_monitoring's memory use

| Field | Value |
|---|---|
| **Date** | 2026-12-27 |
| **Duration** | ~24 minutes (13:11 UTC to 13:35 UTC) |
| **Severity** | Partial degradation |
| **Services affected** | All services on avalon, slow or timing out intermittently. 11 systems alerted |
| **Detected by** | SRE, noticing slow commands on avalon during unrelated work. Monitoring had also alerted, from 13:18:56 |

Source issue: lucas42/lucos_monitoring#355

---

## Summary

lucos_monitoring grew to about 2.9 GB of avalon's 7.8 GB of memory. The host had to swap so much that its single disk couldn't keep up, and requests to services on it were slow or timed out for about 24 minutes. Restarting lucos_monitoring fixed it within two minutes.

The likely cause is a dashboard tab on a slow connection. Monitoring queued every dashboard update in memory for each open tab, with no limit. A long queue also held up updates to every other tab. Local tests with the real code reproduced both effects, and they fit the production logs. This isn't confirmed for production, because monitoring's memory wasn't inspected before the restart. A fix went live the same afternoon.

---

## Timeline

| Time (UTC) | Event |
|---|---|
| 2026-12-26 16:07:16 | lucos_monitoring v1.0.120 starts |
| 2026-12-27 12:46 | avalon looks normal: 5.0 GB of memory and 1.5 GB of swap in use |
| 13:05:24 | A dashboard tab opens a live update stream |
| 13:11 | First slow checks: monitoring logs a burst of failures, and failed requests start to appear in the router log |
| 13:14–13:21 | Worst period for users: between 40 and 154 failed requests a minute in the router log |
| 13:18:56 | First alert, for `lucos_campaigns`. Another 10 systems alert by about 13:23 (Loganne received some of these late, so exact times are uncertain) |
| 13:19:41 | The router closes the 13:05 stream because monitoring has sent it nothing for 60 seconds. It had delivered 10 MB |
| 13:20:07–13:23:21 | Three more dashboard streams open. The first two receive only heartbeats. The third receives about three updates before it ends at 13:32:02 |
| 13:28:30 | The last alert clears, but the host is still overloaded |
| 13:29 | SRE investigates after commands on avalon hang. Load is falling from about 25, which looks like recovery |
| 13:31:30 | Load is back up to 32, and tasks are waiting on the disk 98% of the time |
| 13:32 | 24 of 65 systems have checks failing. lucos_monitoring identified as the largest user of memory |
| 13:32:20 | Another dashboard stream opens, and receives only heartbeats |
| 13:33:34 | lucos_monitoring restarted |
| 13:33:54 | An open dashboard tries to reconnect during the restart and gets a 502. It makes no more stream requests |
| 13:35:31 | Load down to 5. Monitoring steady at about 190 MB |
| 13:37 | All 65 systems healthy. Incident resolved |
| 15:22:46 | The fix goes live. In production, a client that never reads is now dropped after about 63 seconds |

---

## Analysis

### Stage 1: an unlimited queue for each open tab

Each open dashboard has its own process in lucos_monitoring, which sends updates to the browser. At the time, three things combined:

1. **A send could wait forever.** There was no timeout when the browser stopped reading.
2. **New updates kept queuing meanwhile.** lucas42/lucos_monitoring#347 made monitoring discard out-of-date updates waiting to be rendered, but not those waiting to be sent. The unlimited send queue is older than that change, and its review didn't spot it.
3. **Each queued update was large.** The page is 137 KB, but took about 2.1 MB in the format it was queued in.

In a local test with the real code and 250 updates, a client that read normally left nothing queued and used a steady 30 MB. A client that never read left 231 updates queued and used 511 MB, still rising. At the usual 1.4 updates a second, that's up to about 2.5 GB in 15 minutes. That upper limit is for a tab that never reads. The 13:05 tab was still reading, but one reading at 12 KB/s would queue only slightly less.

The tab opened at 13:05 was probably on a slow connection. It took 16 seconds to load the page and its small files, several minutes before avalon had any problem. The dashboard is also known to have been open on a slow connection at around this time, though not at exactly which times.

The live update stream needs no login, so before the fix anyone could have caused the same problem on purpose by opening a connection and not reading from it. Nothing suggests that happened here. The fix covers that case too.

### Stage 2: one tab's queue held up all the others

The slow tab doesn't explain everything by itself. The router log shows that monitoring had stopped sending to the 13:05 tab, not that the tab had stopped reading. Tabs opened later received heartbeats but almost no updates. Monitoring only sends a heartbeat when a tab has nothing queued, so updates were barely reaching those tabs.

A second local test found a likely reason. Before each update, monitoring checks that every tab's process is still running. When a tab had a long queue, Erlang's memory clean-up of that queue could take seconds, and the check waited for it. Nobody got updates in the meantime.

The test had one tab reading at 12 KB/s and one healthy tab, with updates sent about seven times faster than in production:

| Memory available | Longest wait for the check | Updates to the healthy tab, per 10 seconds |
|---|---|---|
| Plenty | 3.3 seconds | 110 normally, 61 at worst |
| 400 MB, then swap | 3.0 seconds | 110 normally, 24 at worst |

The clean-up also needed a lot of extra memory while it ran. In the test, memory allocated by monitoring jumped from 1.1 GB to as much as 3.3 GB.

The process that renders updates can also build up its own queue while it's held up, but that's too small to explain the memory. In a separate test, 500 updates waiting there used about 40 MB, and they cleared in 65 milliseconds once it was free. Rendering an update took about 29 milliseconds, so slow rendering isn't a likely cause of the memory use. That was measured on a machine that wasn't swapping, so slow rendering on avalon may still have been part of why updates stopped.

**What's inferred:** on avalon, the clean-up had to read gigabytes back from a busy spinning disk, so it could have taken minutes rather than seconds. That would explain why monitoring went silent, and why it was still using 2.9 GB at 13:32:43, long after the 13:05 stream closed. In the local tests, memory was released within 10 seconds of the slow tab closing, so the long delay itself hasn't been reproduced.

### Stage 3: one container could slow the whole host

avalon runs most lucos services on 7.8 GB of memory and one spinning disk. When monitoring used up the spare memory, other services were swapped out, and every request to them needed the disk. The overload also slowed monitoring's own checks and its events to Loganne.

### Stage 4: the alerts pointed at the victims

All 11 alerts were for services that had become slow. None pointed to memory, swap or lucos_monitoring, and all had cleared by 13:28:30 while the host was still overloaded. Earlier checks on host memory and swap were removed in April because of false alarms (lucas42/lucos_docker_health#72).

Alert emails did get through: the mail log shows 22 sent, matching the 11 alerts and 11 recoveries exactly.

### Stage 5: an open dashboard didn't recover after the restart

A tab that was open during the restart got a 502 when it tried to reconnect. Browsers don't retry a live stream after an error response, so it stopped updating. The page now reconnects by itself. The old tab made no more stream requests before the page was next loaded at 13:43. The page doesn't say when its connection is lost: statuses look current until their data is more than 5 minutes old.

---

## What Was Tried That Didn't Work

- **Blaming the network.** The first hung commands were put down to a slow connection from the agent sandbox. That connection was slow too, which hid the problem on avalon for several minutes.
- **Suspecting the disk.** avalon's previous disk failed in September (lucas42/lucos#294), so that was checked first. The disk was busy with swapping, not failing.
- **Blaming the slow tab alone.** The first draft of this report said the 13:05 stream closed because the tab couldn't keep up. The router's error message shows that monitoring had gone silent, which led to the second test in Stage 2.
- **Asking the running service for its memory breakdown.** The command reported that the node wasn't running, so there's no direct record of the queue.

---

## Follow-up Actions

| Action | Issue / PR | Status |
|---|---|---|
| Send each dashboard tab only the newest update, share one copy between tabs, and disconnect tabs that stop reading. Tested locally: 20 stalled tabs peak at 33 MB, and a slow tab no longer holds up a healthy one | lucas42/lucos_monitoring#355 | Done |
| Make the dashboard reconnect by itself after an error response | lucas42/lucos_monitoring#355 | Done |
| Limit lucos_monitoring to 1 GB of memory, including swap | lucas42/lucos_monitoring#355 | Done |
| Decide whether the dashboard should say when it has lost its connection | lucas42/lucos_monitoring#356 | Open |
| Alert when avalon spends sustained time stalled on memory | lucas42/lucos_docker_health#147 | Open |
| Add "what limits this queue when the reader is slow or stops?" to code review checks | lucos_claude_config commit 1a90d0e | Done |

---

## Sensitive Findings

**Were sensitive data, credentials, or security-relevant details involved in this incident?**

[x] No — nothing in this report has been redacted.
[ ] Yes — see note below.
