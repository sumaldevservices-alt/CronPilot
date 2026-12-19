<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=gradient&customColorList=6,13,19,24,28&height=230&section=header&text=CronPilot&fontSize=78&fontColor=ffffff&fontAlignY=38&desc=zero-dependency%20VPS%20scheduler%20%C2%B7%20cron%20%C2%B7%20timeouts%20%C2%B7%20webhooks&descAlignY=60&descAlign=50&animation=twinkling" width="100%" alt="CronPilot banner" />

<a href="https://github.com/sumaldevservices-alt/CronPilot">
  <img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=21&duration=2800&pause=1000&color=22D3EE&center=true&vCenter=true&width=700&lines=Real+5-field+cron+expressions+%2B+%40every;Run+scripts+with+timeouts+and+capture+logs;Every+run+stored+in+SQLite+history;POST+a+webhook+only+when+something+fails;One+file+%C2%B7+stdlib+only+%C2%B7+no+daemon+to+babysit" alt="Typing SVG" />
</a>

<br/>

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Dependencies-None-brightgreen?style=for-the-badge)](.)
[![SQLite](https://img.shields.io/badge/SQLite-history-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://sqlite.org)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-MIT-F5A623?style=for-the-badge&logo=open-source-initiative&logoColor=white)](LICENSE)

<p><b>A tiny, dependency-free job scheduler for your VPS. Jobs live in one plain JSON file, schedules are real cron expressions (or simple <code>@every</code> intervals), every run is logged to SQLite, and failures can POST to a webhook.</b></p>

</div>

<img src="https://user-images.githubusercontent.com/74038190/212284100-561aa473-3905-4a80-b561-0d28506553ee.gif" width="100%" height="2" alt="Divider" />

## ✨ Features

| Feature | What it does |
| :--- | :--- |
| ⏰ **Real cron schedules** | Full 5-field cron with `*`, `*/step`, `a-b`, `a-b/step`, `a,b,c`, single `a/step`, and `JAN`-`DEC` / `SUN`-`SAT` names. When both day-of-month and day-of-week are set, a day matches if **either** matches (Vixie cron behaviour). |
| ⚡ **Simple intervals + shortcuts** | `@every 30s`, `@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly` and `@daily HH:MM` for "every day at 23:45". |
| 🧱 **Every run logged** | Start/finish time, duration, exit code, timeout flag and the last 4000 characters of stdout + stderr are stored in SQLite (WAL mode). |
| 🚨 **Failure webhooks** | When a job exits non-zero or times out, CronPilot POSTs a JSON payload to the job's `notify` URL (stdlib `urllib`, 5s timeout, errors ignored). |
| ⏱️ **Timeouts** | Every job runs with a timeout (default 300s). A timed-out job is killed and flagged as a timeout in history and in the webhook. |
| 🔁 **Self-reloading daemon** | The daemon re-reads `cronpilot.json` whenever the file changes — add, edit or remove a job without restarting. |
| 🖥️ **CLI** | `list`, `add`, `remove`, `test` (preview next runs), `run-now`, `history` — all from `python -m cronpilot`. |
| 📦 **Zero dependencies** | Only the Python standard library. Works on Python 3.10+. |
| 🐳 **Docker** | Mount your `cronpilot.json` and a history volume, then `docker compose up -d`, or copy the systemd unit below. |

---

## 🏗️ How it works

```mermaid
flowchart LR
    C["📄 cronpilot.json"] --> D["🔁 daemon loop (cli.py)"]
    D -->|"schedule due"| E["⚡ Executor (runner.py)"]
    E -->|"subprocess + timeout"| S["🛠️ your command"]
    E --> H[("🗄️ SQLite history")]
    E -->|"failed or timed out"| W["🚨 POST notify webhook"]
    D -->|"schedule removed / renamed"| C
```

```text
CronPilot/
├── cronpilot/
│   ├── __init__.py      # package exports
│   ├── __main__.py      # python -m cronpilot
│   ├── schedule.py      # cron / @every parsing + next-run computation
│   ├── config.py        # cronpilot.json load, validate, save
│   ├── history.py       # SQLite run history (WAL)
│   ├── runner.py        # subprocess execution, timeouts, webhooks
│   └── cli.py           # argparse CLI + daemon loop
├── tests/test_cronpilot.py
├── requirements.txt     # (no third-party dependencies)
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## ⚡ Quick Start

```bash
git clone https://github.com/sumaldevservices-alt/CronPilot.git
cd CronPilot

python -m cronpilot add nightly-backup \
  --schedule "@daily 03:00" \
  --command "/home/ubuntu/scripts/backup.sh" \
  --timeout 1800 \
  --notify "https://hooks.example.com/cronpilot"

python -m cronpilot list
python -m cronpilot test nightly-backup
python -m cronpilot run-now nightly-backup
python -m cronpilot daemon
```

That writes `cronpilot.json` in the current directory and `cronpilot-history.sqlite3` next to it.

### The config file

```json
{
  "jobs": [
    {
      "name": "nightly-backup",
      "schedule": "@daily 03:00",
      "command": "/home/ubuntu/scripts/backup.sh",
      "cwd": "/home/ubuntu",
      "timeout": 1800,
      "enabled": true,
      "notify": "https://hooks.example.com/cronpilot"
    },
    {
      "name": "ping-health",
      "schedule": "@every 5m",
      "command": ["curl", "-fsS", "https://example.com/healthz"],
      "timeout": 15
    }
  ]
}
```

- **`command`** — a string runs through the shell (`/bin/sh -c`); a list of strings is executed directly as argv, with no shell. Use a list when you want to avoid shell quoting.
- **`cwd`** — optional working directory; must exist when the config is loaded.
- **`timeout`** — seconds (default `300`); the process is killed when it runs over.
- **`enabled`** — set to `false` to keep a job in the file without scheduling it.
- **`notify`** — optional `http://`/`https://` webhook URL.

Config changes on disk are picked up by the daemon automatically. A broken config prints an error and the daemon keeps running with the previous jobs.

---

## ⏰ Schedule syntax

| Expression | Meaning |
| :--- | :--- |
| `*/15 * * * *` | Every 15 minutes |
| `0 3 * * *` | Every day at 03:00 |
| `30 9 * * MON-FRI` | Weekdays at 09:30 |
| `0 0 1 * *` | First day of every month at midnight |
| `0 0 13 * FRI` | The 13th of the month **or** any Friday (Vixie cron rule) |
| `@every 90s` | Every 90 seconds — `s`, `m`, `h` or `d` |
| `@hourly` | Top of every hour |
| `@daily` / `@midnight` | Midnight every day |
| `@weekly` | Sunday at midnight |
| `@monthly` | First of the month at midnight |
| `@yearly` / `@annually` | January 1st at midnight |
| `@daily 23:45` | Every day at 23:45 local time |

Cron fields are `minute hour day-of-month month day-of-week` (Sunday is `0` or `7`). Month names `JAN`-`DEC` and weekday names `SUN`-`SAT` are supported.

> Schedules use your machine's **local time**. `@every` intervals are counted from the moment the daemon starts, and from the end of each run after that. If a job runs longer than its cron period, missed occurrences are skipped rather than queued.

---

## 🖥️ CLI

| Command | What it does |
| :--- | :--- |
| `python -m cronpilot list` | List jobs with schedule, state and command |
| `python -m cronpilot add NAME --schedule S --command C [--cwd DIR] [--timeout N] [--notify URL] [--disabled]` | Validate and add a job to the config file |
| `python -m cronpilot remove NAME` | Remove a job from the config file |
| `python -m cronpilot test NAME [--count N]` | Validate a schedule and print the next N run times (default 5) |
| `python -m cronpilot run-now NAME` | Run a job immediately, print status + output, exit `0` on success / `1` on failure |
| `python -m cronpilot history [--job NAME] [--limit N] [--json]` | Show recent runs from SQLite (default 20) |
| `python -m cronpilot daemon [--config PATH]` | Run the scheduler loop (reloads the config when it changes) |

All commands accept `--config PATH`; the default is `$CRONPILOT_CONFIG` or `./cronpilot.json`. The history database defaults to `$CRONPILOT_DB` or `cronpilot-history.sqlite3` next to the config file.

### Webhook payload

```json
{
  "job": "nightly-backup",
  "exit_code": 1,
  "timed_out": false,
  "duration_ms": 4231,
  "started_at": 1797512000,
  "finished_at": 1797512004,
  "output": "…last 1000 characters of stdout + stderr…"
}
```

---

## 🐳 Docker

```bash
docker compose up -d --build
docker compose logs -f
```

`docker-compose.yml` mounts your local `cronpilot.json` read-only at `/etc/cronpilot/cronpilot.json` and keeps history in the `cronpilot-data` volume. Make sure any scripts a job runs exist inside the container (or mount them in) and that the `timeout` values fit your jobs.

### Run as a systemd service

```ini
# /etc/systemd/system/cronpilot.service
[Unit]
Description=CronPilot scheduler
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/CronPilot
Environment=CRONPILOT_CONFIG=/home/ubuntu/CronPilot/cronpilot.json
ExecStart=/usr/bin/python3 -m cronpilot daemon
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now cronpilot
sudo journalctl -u cronpilot -f
```

---

## 🧪 Tests

```bash
python -m unittest discover -s tests -v
```

The suite covers cron parsing and `next_run` (steps, ranges, names, DOM/DOW rule, `@every`, `@daily HH:MM`), invalid schedule rejection, the config round-trip (including duplicate and bad-job validation), and the runner (success, non-zero exit, timeout, history rows and webhook payloads). Runner tests need a POSIX shell and are skipped on Windows. No network is used — the notifier is injected as a callback.

---

## 🔐 Notes

- **This is not a hardened root scheduler.** Jobs run as the same user as the daemon, and the daemon does not isolate them. Run CronPilot as a dedicated user, not root, when you can.
- **Commands are powerful.** A string command runs through the shell (`/bin/sh -c`) — that is deliberate, so pipes and environment variables work. Only edit `cronpilot.json` if you trust whoever can write it.
- **Single daemon.** The daemon runs jobs one at a time, in order of due time. Do not start two daemons against the same config, or jobs will run twice.
- **History grows forever.** There is no pruning yet; keep an eye on `cronpilot-history.sqlite3` size, or delete rows yourself with SQLite.
- **Webhook output is limited** to the last 1000 characters, and webhook delivery failures are silently ignored so a bad URL never blocks a job.

---

## 🗺️ Roadmap

- [ ] `--prune-days N` to drop run history older than N days
- [ ] Optionally allow `X-Forwarded-For`/proxy support for the webhook call
- [ ] A `notify_on_success` flag per job for heartbeats
- [ ] Concurrency limit / per-job `working_dir`? (not yet — keep it simple)
- [ ] Optional Telegram Bot alert helper alongside the generic webhook

---

## 🤝 Contributing

1. Fork the repository and create a branch: `git checkout -b feat/my-feature`
2. Keep it stdlib-only; add tests for any schedule syntax change
3. Run `python -m unittest discover -s tests -v`
4. Open a Pull Request

---

## 📄 License

MIT — see [LICENSE](LICENSE).

<div align="center">

<a href="https://star-history.com/#sumaldevservices-alt/CronPilot&Date">
  <img src="https://api.star-history.com/svg?repos=sumaldevservices-alt/CronPilot&type=Date" alt="Star History Chart" width="600" />
</a>

<br/><br/>

<img src="https://capsule-render.vercel.app/api?type=waving&color=gradient&customColorList=6,13,19,24,28&height=110&section=footer&animation=fadeIn" width="100%" alt="Footer" />

<sub>one file, zero dependencies, your crontab without the crust ✦</sub>

</div>
