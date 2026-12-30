# Observatory researcher

The original study owns the benchmark and its observations. A private Linux account runs an independent investigation each day at 04:15 UTC. The Codex services share a lock and a three-hour timeout per run. The research slice can use all idle CPUs with a scheduling weight of 10 and a shared memory limit of 5 GiB. A separate minute timer reads registered studies and an isolated supervisor runs lab programs. Those programs share a limit of three CPUs and 4 GiB within the research slice. See [research controls](AUTONOMY.md).

The [research brief](RESEARCH_BRIEF.md) is the durable prompt. [Experiment registration](EXPERIMENTS.md) describes the public feed and the private ledger. The daily session resumes a saved Astra High thread. Sunday reviews start fresh. A request can select its own named thread. The harness stores only thread identifiers and cumulative counters in threads.json. Codex retains its own session files in its private home. Only completed runs publish a report. A .partial file is an interrupted or failed run. Use the log to check failures. A timeout limits wall time and does not establish a token quota. Usage logging begins with the new harness. Interrupted runs may have no final usage event.

## From Windows

Use your existing SSH alias named merlin. The helper suppresses configured SSH forwards for each command. In PowerShell, run `.\Research.cmd status`. The launcher sets RemoteSigned only for its own PowerShell process. If your current policy permits local scripts, `.\Research.ps1 status` works directly.

| Command | Effect |
|---|---|
| status | Show login, disk, job state and timers. An activating oneshot is running. |
| run | Request one extra session while enabled. Concurrent launches are coalesced. |
| usage | Show recent per-session token counts. Input includes the cached portion. Reasoning counts are a subset of output. |
| review | Launch an independent review now. |
| jobs | List program declarations and follow-ups in the queue. |
| latest | Print the last completed report. |
| findings | Read the researcher's living discoveries file. |
| experiments | List independent registrations and settlement counts. |
| logs | Inspect recent service messages. |
| download | Save a ZIP under %LOCALAPPDATA%\MerlinResearch. Includes notes, reports and small code files. Excludes bulk data, packages and credentials. |
| stop | Disable the research target across reboots and stop the agent and experimental services. |
| start | Enable the target, resuming all timers and the job supervisor. A missed daily run may start immediately. |
| login | Authenticate on the machine via device login if needed. |

The original website, collector, scoring job and benchmark timer remain independent. After a pause, missed experimental observations remain missing. Treat downloaded code as research material and review before running.

## Running private programs

Create the dedicated scholar-job account with no login shell. Grant it traverse access only to the scholar home, work and lab directories, plus read and traverse ACLs on lab/jobs and lab/venv, including default ACLs on subdirectories. Ensure the virtual environment executables remain executable. Make lab/job-data owned by scholar-job, with read and traverse ACLs for scholar inherited by output directories. Keep the agent's settings and records private. Create lab/followups and lab/jobs for scholar. Follow-up and reviewer units share the same access policy as the daily unit. Activate the units via scholar.target and verify all four timers plus scholar-jobs.service.

The nominal context setting is 872,000 with a smaller effective model budget. Thread resumption and larger contexts may increase usage. No explicit token cap or fallback billing credential is configured. The CLI's session store is outside the lab disk image. Monitor it along with free disk. An invalid session ID or lost authentication must be investigated by the operator before using that thread again.

## Host layout and maintenance

Deployment uses Ubuntu 24.04, Python 3.12, systemd, the existing Observatory installation and a separate unprivileged user named scholar. The deployed Codex CLI and matching code mode host are version 0.179.0 from the [official release](https://github.com/openai/codex/releases/tag/rust-v0.179.0). Verify each asset digest before installing updates. Keep both executables together under /usr/local/bin.

- Install the root-owned Python files and Markdown under /opt/scholar. Keep an empty study.sqlite mount point there. The daily service binds the live database read-only into its private namespace. Use short, indexed queries since lengthy SQLite reads can delay imports.
- Install the units under /etc/systemd/system. The mount uses a preallocated 20 GiB ext4 image at /var/lib/scholar-work.img. Enable the mount first, then give the scholar user ownership of its mounted work directory. Keep lab/ and records/ in this filesystem. Never recreate the image on upgrade.
- Create the isolated Python environment under lab/venv. The experiment service uses the existing Observatory environment and imports trusted collector code only. It reads JSON definitions, never arbitrary lab code. The two-request-per-second limit applies to the scheduled feed reader. Independent interactive research requests must observe provider limits.
- Keep the model configuration in the scholar user's .codex/config.toml. Sign in separately with device authentication. Verify the selected model and medium effort after any CLI upgrade. No alternate model is configured.
- Ubuntu restricts user namespaces. Install bubblewrap and a group-executable copy of the packaged bwrap at /opt/scholar/bin/bwrap, owned by root with group scholar and mode 0750. Keep this copy updated with distro security fixes. The supplied AppArmor profile grants user namespace creation to that copy. Load it with apparmor_parser. Keep the host-wide restrictions in place.
- Check the named permission profile with codex sandbox before enabling scholar.target. The model must be able to write to lab, reach public internet data and read the study. It must not be able to read the login directory, write records, or edit the production repository. The unit denies private network ranges and allows the local DNS stub.
- Run `python -m pytest -q` from the repository root before deployment. After changes, reload systemd and verify the timers, findings, report export and stop controls.

Reports, wallet mappings, state, credentials and experimental data stay off GitHub. The research scripts are not a trading client.

## Training storage

Install `var-lib-scholar-work-lab-scratch.mount` alongside the work mount. On a new host only, preallocate a private 30 GiB /var/lib/scholar-scratch.img with fallocate and format the new image as ext4 with nodiscard. Never format an existing image. Enable and start the unit, verify the mount point, then give scholar ownership of the mounted root with mode 0700. The harness cleans only the session subdirectory while holding its exclusive turn lock. The ordinary lab remains usable when this mount is unavailable.

Use `Research.cmd status` for current disk figures and `Research.cmd latest` for the most recent session's forecast. The harness keeps up to eight days of readings in records/capacity.json. Thresholds and retention guidance are in AUTONOMY.md. If the shared host is shrinking, inspect the main study and unrelated services too. SQLite may reuse freed pages without reducing its file size. Plan expansion or a tested migration before the 10 GiB host stop threshold.

Retired before-*.sqlite migration snapshots in /var/lib/observatory are archived individually with zstd and SHA-256 sidecars. To recover, copy an archive and its sidecar into an empty private directory with adequate space. Run `zstd -d before-net.sqlite.zst` then `sha256sum -c before-net.sqlite.sha256` using the corresponding basename. Inspect the restored copy offline. Never replace the live study with a migration snapshot.
