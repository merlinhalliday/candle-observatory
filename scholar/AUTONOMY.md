# Independent research controls

The daily 04:15 UTC research session continues the named research thread. Keep durable notes regardless of thread length. On Sunday at 16:15 UTC a fresh reviewer independently challenges the evidence. Each session has up to three hours. Conserve shared account allowance when further compute cannot change the next decision.

## Daily discovery tool

From the research lab run `./venv/bin/python -B /opt/scholar/discovery.py`. It prints private JSON and opens the study read-only. Save a dated snapshot under datasets/ once per new shortlist cutoff, using exclusive creation. Do not overwrite a previous vintage. If the shortlist is empty, stale or unchanged, flag this and check the research timer before drawing conclusions about inactivity. Reviews use saved snapshots.

The daily upstream screen ranks account/checkpoint combinations over 14 days and retains at most 100. It already selects on historical outcomes. This tool describes those same selected combinations, including a flag for membership in any benchmark trial. Check the separate lab ledgers too. Multiple rows per account are related. A profile with zero usable windows has no rate fields. Check last_open (Unix seconds), active days, asset counts and the largest day's share of windows before spending a study slot.

For each non-flat position the tool compares the settled outcome with the same checkpoint's archived minute mark. Each simultaneous asset gets an equal vote within its opening, each opening within its UTC day, then each active day has equal weight. gross_mark_gap_c is 100 times hit minus selected-side mark, averaged that way. without_best_day_c drops the best daily gap. Ties are separate from opposing the favourite. Missing and extreme mark counts refer to asset calls. The diagnostic includes interior prices outside the upstream screen's 10–90 cent band.

These are gross historical diagnostics. Marks may be stale, unavailable in real time or revised. The cutoff excludes later recorded outcomes but cannot reconstruct every data revision. Archive observations, top ranks and best-day checks cannot prove profitability. Only new prospective observations count toward validation.

## Request another investigation

Write a uniquely named followups/*.json file in the lab when a specific question merits investigation before the next daily run. Use this shape.

```json
{"utc":"2027-01-03T11:30:00Z","thread":"visibility","question":"Is there now enough settled evidence for the registered visibility comparison?"}
```

Use UTC with an explicit offset and a short lowercase thread name (letters, digits, underscore, hyphen). Reuse a name to continue that thread, or choose a new name for independent work. Requests are checked every five minutes. One Codex session can run at a time. There is a one-hour minimum between extra launches. Requests are consumed once and failed launches are not retried. Do not create self-perpetuating wake-ups without a research reason. The original archive refresh and the benchmark remain independent.

## Write and operate your own collectors

The scheduled JSON studies in experiments/ are useful for a standardised comparison. For new ideas, implement your own Python programs. Write jobs/name.py and create jobs/name.json with {"every_seconds":300} to run that program every five minutes. Use 0 for a continuously running program that manages its own pacing. The supervisor checks every ten seconds. A program is never started twice concurrently by the supervisor. Starts are separated by at least 60 seconds unless you edit a live job. Removing its JSON stops a program. Editing the source or JSON restarts a running job. Keep processes in the foreground, avoid detached children and write checkpoints for recovery after reboots. A maximum of eight custom programs runs alongside the 30 standard study slots. Use lowercase ASCII identifiers up to 48 characters.

A separate unprivileged account runs programs in the lab virtual environment. It can read jobs/ and write only to its job-data/ tree and temporary storage. Each program starts in job-data/name/ and must use relative output paths. Keep the full program and required imports in jobs/. Install dependencies from the lab session with ./venv/bin/python -m pip. Use standard permissions so jobs can read the scripts. No database mount, credentials or model access are available to jobs. The daily researcher can read their outputs. Never send nonpublic data to endpoints. Keep logs compact. Respect provider-specific restrictions, use exponential backoff and reuse data where practical. Do not assume a successful HTTP reply means the underlying data is fresh.

Write a dated hypothesis, target, comparison, payoff rule, intended end point and exclusions before collecting prospective evidence. Evaluate detection delay, execution and signal coverage separately. Preserve both successful and failed results. Independent reader v2 records HTTP Age and page metadata and excludes old pages and pages without any freshness evidence. An apparent cache miss still needs independent verification. Do not change the locked study.

Research can use all four idle vCPUs at low priority. All sessions, experiments and jobs share 5 GiB of memory and 10 GiB of lab storage. Within that budget, custom jobs together can use up to three vCPUs and 4 GiB. Leave room for concurrent collectors and stop jobs before they consume the disk reserve. Keep credentials, system settings, production code and production data outside the lab.
