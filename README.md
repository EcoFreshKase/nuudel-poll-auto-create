# nuudel-poll-auto-create

Creates a date poll on [Nuudel](https://nuudel.digitalcourage.de) with every Saturday and Sunday of a month.

## Usage

You need [uv](https://docs.astral.sh/uv/), which installs the dependencies on first run.

Do a dry run first. It goes through Nuudel's form up to the review page, but creates nothing:

```bash
uv run main.py --mail you@example.org --name "Your name" --title "My poll"
```

Add `--create` to create the poll. The script then prints the private admin link and, if it finds it, the public link.

## Arguments

| Argument | Value | Default |
|---|---|---|
| `--mail` | Author's email address; Nuudel sends the poll links and vote notices to it | required |
| `--name` | Author name | required |
| `--title` | Poll title | required |
| `--month` | Month to offer, as `YYYY-MM` | two months after the current month |
| `--create` | No value; creates the poll | off (dry run) |
| `--base` | URL of the Nuudel site, without a slash at the end | `https://nuudel.digitalcourage.de` |
| `--link-file` | For automation with public logs: prints neither link and hides error details; writes only the public link to this file (empty if not found) | off (links are printed) |

## Monthly GitHub Actions workflow

[`monthly-poll.yml`](.github/workflows/monthly-poll.yml) runs on the 1st of every month at 08:17 UTC. It creates the poll for two months ahead (Europe/Berlin), titled for example "DSA MBO 2027 März", and posts the public link to Discord, notifying `@everyone`. The author name "Alex" and the title format are set in the workflow and in [`monthly_poll.py`](.github/scripts/monthly_poll.py).

### Setup

Add two repository secrets under **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Value |
|---|---|
| `NUUDEL_MAIL` | Author's email address; Nuudel sends it the poll links and vote notices |
| `DISCORD_WEBHOOK_URL` | Webhook URL, from the Discord channel's **Edit Channel → Integrations → Webhooks**. Not needed for a dry run |

The workflow must be on the default branch to run on schedule or to be started by hand.

### Manual dry run

Go to **Actions → Monthly poll → Run workflow** and leave the "create" box unticked. Or use the GitHub CLI:

```bash
gh workflow run monthly-poll.yml -f month=2027-03
```

This goes through Nuudel's form up to the review page, which sends the email address to Nuudel, but creates no poll and posts nothing. `month` is optional. Ticking "create" (`-f create=true`) really creates the poll and posts it.

### If a run fails

- **Never re-run a failed job that was creating a poll.** Re-runs refuse to create polls, but a new run with "create" would make a duplicate. First check your email for a message from Nuudel.
- If only the Discord post failed, the poll already exists. Share the public link from Nuudel's email by hand.
- If the public link was not found, the Discord message says so, and the link is in Nuudel's email.

The logs contain no poll links, email address or webhook URL. The private admin link is only in Nuudel's email.

### Scheduled runs can stop

In public repositories, GitHub disables scheduled workflows after 60 days without repository activity. Turn the workflow back on under **Actions → Monthly poll → Enable workflow**, or run:

```bash
gh workflow enable monthly-poll.yml
```

## Tests

The tests are offline. They use a fake Nuudel server and a mocked Discord:

```bash
uv run --no-project --with requests python -m unittest discover tests
```
