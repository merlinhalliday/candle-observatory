# Observatory researcher

The original study owns the benchmark and its observations. A private Linux account runs an independent investigation each day at 04:15 UTC. The job is a systemd oneshot with a 20-minute timeout. A separate minute timer reads the registered studies. Both share one CPU core equivalent and a 2 GiB memory budget.

The [research brief](RESEARCH_BRIEF.md) is the durable prompt. [Experiment registration](EXPERIMENTS.md) describes the public feed and the private ledger. Each daily run starts fresh, reads its own memory and returns Markdown. Only completed runs publish a report. A .partial file is an interrupted or failed run. Use the log to check failures. A timeout limits wall time and does not establish a token quota.

## From Windows

Use your existing SSH alias named merlin. The helper suppresses configured SSH forwards for each command. In PowerShell, run `.\Research.cmd status`. The launcher sets RemoteSigned only for its own PowerShell process. If your current policy permits local scripts, `.\Research.ps1 status` works directly.

| Command | Effect |
|---|---|
| status | Show login, disk, job state and timers. An activating oneshot is running. |
| run | Request one extra session while enabled. Concurrent launches are coalesced. |
| latest | Print the last completed report. |
| findings | Read the researcher's living discoveries file. |
| experiments | List independent registrations and settlement counts. |
| logs | Inspect recent service messages. |
| download | Save a ZIP under %LOCALAPPDATA%\MerlinResearch. Includes notes, reports and small code files. Excludes bulk data, packages and credentials. |
| stop | Disable the research target across reboots and stop the agent and experimental services. |
| start | Enable the target, resuming both timers. A missed daily run may start immediately. |
| login | Authenticate on the machine via device login if needed. |

The original website, collector, scoring job and benchmark timer remain independent. After a pause, missed experimental observations remain missing. Treat downloaded code as research material and review before running.

## Host layout and maintenance

Deployment uses Ubuntu 24.04, Python 3.12, systemd, the existing Observatory installation and a separate unprivileged user named scholar. The deployed Codex CLI and matching code mode host are version 0.179.0 from the [official release](https://github.com/openai/codex/releases/tag/rust-v0.179.0). Verify each asset digest before installing updates. Keep both executables together under /usr/local/bin.

- Install the root-owned Python files and Markdown under /opt/scholar. Keep an empty study.sqlite mount point there. The daily service binds the live database read-only into its private namespace. Use short, indexed queries since lengthy SQLite reads can delay imports.
- Install the units under /etc/systemd/system. The mount uses a dedicated 5 GiB ext4 image at /var/lib/scholar-work.img. Enable the mount first, then give the scholar user ownership of its mounted work directory. Keep lab/ and records/ in this filesystem. Never recreate the image on upgrade.
- Create the isolated Python environment under lab/venv. The experiment service uses the existing Observatory environment and imports trusted collector code only. It reads JSON definitions, never arbitrary lab code. The two-request-per-second limit applies to the scheduled feed reader. Independent interactive research requests must observe provider limits.
- Keep the model configuration in the scholar user's .codex/config.toml. Sign in separately with device authentication. Verify the selected model and medium effort after any CLI upgrade. No alternate model is configured.
- Ubuntu restricts user namespaces. Install bubblewrap and a group-executable copy of the packaged bwrap at /opt/scholar/bin/bwrap, owned by root with group scholar and mode 0750. Keep this copy updated with distro security fixes. The supplied AppArmor profile grants user namespace creation to that copy. Load it with apparmor_parser. Keep the host-wide restrictions in place.
- Check the named permission profile with codex sandbox before enabling scholar.target. The model must be able to write to lab, reach public internet data and read the study. It must not be able to read the login directory, write records, or edit the production repository. The unit denies private network ranges and allows the local DNS stub.
- Run `python -m pytest -q` from the repository root before deployment. After changes, reload systemd and verify the timers, findings, report export and stop controls.

Reports, wallet mappings, state, credentials and experimental data stay off GitHub. The research scripts are not a trading client.
