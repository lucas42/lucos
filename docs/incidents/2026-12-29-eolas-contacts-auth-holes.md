# Incident: Two routes on eolas and contacts could be used without logging in

| Field | Value |
|---|---|
| **Date** | 2026-12-29 (found and fixed) |
| **Duration** | eolas: reads from September 2025, creating records from May 2026. contacts: 2013, and more seriously from June 2019. Both until 2026-12-29 |
| **Severity** | Security |
| **Services affected** | lucos_eolas, lucos_contacts |
| **Detected by** | lucos-security, by reading the code during other work |

Source issue: lucas42/lucos#359

---

## Summary

Two services let people in without valid credentials. On lucos_eolas, a request with an unexpected type of `Authorization` header skipped the API key check, so anyone could read its data or create records. That data is mostly general reference data, such as places, languages and festivals, but it also includes personal notes, some of which name people. On lucos_contacts, an old route called `/identify` had no login, and could be used to work out people's contact details.

Both were found and fixed on 2026-12-29, within about 20 minutes.

**We don't know whether either was used before then.** We found no sign of it, but the router's logs only go back to 24 December 2026, so earlier use can't be ruled out. For eolas, even those logs couldn't show it.

---

## Timeline

| Time (UTC) | Event |
|---|---|
| April 2013 or earlier | contacts: `/identify` exists with no login. It finds a contact from an exact account ID |
| June 2019 | contacts: a change lets the caller search on any field |
| September 2025 | eolas: the first routes using the API key check go live. An unexpected type of `Authorization` header skips the check |
| 2026-04-08 | eolas: a review notices the gap, treats it as pre-existing, and approves the change (lucas42/lucos_eolas#149) |
| 2026-05-27 | eolas: creating records without a key becomes possible, when these routes are exempted from CSRF checks (lucas42/lucos_eolas#267) |
| 2026-06-07 | eolas: permission checks are added for each key, but only inside the check that could be skipped (lucas42/lucos_eolas#298) |
| 2026-12-24 14:43 | The oldest router log we have starts here, when the router's container was last replaced |
| 2026-12-29, about 13:10 | lucos-security finds the eolas hole while answering questions about API keys for lucas42/lucos_creds#664 |
| 2026-12-29, about 13:15 | lucos-security finds the contacts hole while checking for the same problem elsewhere, and confirms it in production using a made-up address |
| 2026-12-29 13:24 | eolas fix merged (lucas42/lucos_eolas#416). Until the new version starts at 13:29, a read-only test shows production still letting the request through |
| 2026-12-29 13:26 | contacts fix merged (lucas42/lucos_contacts#876). The new version starts at 13:32 |
| 2026-12-29 | Both confirmed closed in production: eolas answers 401, and `/identify` answers 404 |

---

## Analysis

### eolas: the check skipped anything it didn't recognise

The code checked the key if the `Authorization` header's type was `Bearer` or `key`. For any other type, it did nothing and carried on to the page. It should have refused.

Every route using this check was affected: reading single records, lists of records or the whole dataset, and creating new records. Editing and deleting go through eolas' admin pages, which have a separate login and weren't affected.

### contacts: a forgotten route with no login

`/identify` was written to find the contact with a given account, such as an email address or phone number. It never had a login. From June 2019, it passed whatever search terms it was given straight to the database.

It didn't display contact details. It answered whether something matched and, if so, redirected to that contact's page, which does need a login. But with repeated guesses, someone could have worked out details piece by piece.

We found nothing in lucos that still used it, so the fix was to remove it.

### Why nobody noticed

- **Reviews look at what changed.** Nobody had gone through all of a service's routes and asked who can use each one.
- **When a review did spot the eolas gap, nothing came of it.** It was described as pre-existing and possibly worth a separate issue, but none was raised. The test was renamed to say that unknown types "pass through", so the gap then had a passing test.
- **Later reviews were wrong about it.** When the CSRF protection was removed, both reviews said that nothing could get past the key check. One had listed what happens in each case, but missed the case of an unknown type.
- **Automated scanning didn't report either.** CodeQL runs on both repos, but doesn't know which routes are meant to be protected.

### Was either used?

| | What the logs since 24 December show | What they can't show |
|---|---|---|
| **contacts** | 32 requests to `/identify`, all on 29 December between 13:15 and 13:33, all made by lucos-security while testing the hole and the fix | Anything before 24 December |
| **eolas, creating records** | No requests to that route | Anything before 24 December |
| **eolas, reading** | Nothing either way. The router doesn't log the `Authorization` header, so a bypass looks like a normal request | Whether it was used at all |

---

## What Was Tried That Didn't Work

Both fixes worked first time. Two dates in the first write-up (lucas42/lucos#359) were wrong, and are corrected here from each repo's history: `/identify` has accepted any search field since June 2019, not October 2022, and the eolas routes went live in September 2025, not August.

---

## Follow-up Actions

| Action | Issue / PR | Status |
|---|---|---|
| Go through every internet-facing route and check who can use it | lucas42/lucos#360 | Open |
| Test that every eolas route refuses requests without valid credentials | lucas42/lucos_eolas#417 | Open |
| The same for contacts | lucas42/lucos_contacts#877 | Open |
| The same for photos | lucas42/lucos_photos#741 | Open |
| Keep router logs for 90 days, so that we can check for use next time | lucas42/lucos_router#121 | Open |
| In code review, always block or raise a way past authentication, even if the change didn't introduce it | lucos_claude_config commit d0db3626 | Done |

---

## Sensitive Findings

[ ] No — nothing in this report has been redacted.
[x] Yes — see note below.

This was a security incident involving personal data: contact details in lucos_contacts, and personal notes in lucos_eolas. The report leaves out example requests, the contents of the logs and any of that data. No credentials were exposed.
