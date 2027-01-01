# nuudel-poll-auto-create

Creates a date poll on [Nuudel](https://nuudel.digitalcourage.de) with every Saturday and Sunday of a month.

## Usage

You need [uv](https://docs.astral.sh/uv/), which installs the dependencies on first run.

Do a dry run first. It goes through Nuudel's form up to the review page, but creates nothing:

```bash
uv run src/main.py --mail you@example.org --name "Your name" --title "My poll"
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
| `--link-file` | For automation: prints neither link and hides error details; writes only the public link to this file (empty if not found) | off (links are printed) |

## Monthly poll on Kubernetes

The CronJob in [`k8s/cronjob.yaml`](k8s/cronjob.yaml) runs on the 1st of every month at 08:00 UTC. It runs [`monthly_poll.py`](src/monthly_poll.py), which creates the poll for two months ahead (Europe/Berlin), titled for example "DSA MBO 2027 März", and posts the public link to Discord, notifying `@everyone`. The author name "Alex" and the title format are set in that script.

There is no image to build: [`src/kustomization.yaml`](src/kustomization.yaml) puts the scripts into a ConfigMap, which is mounted into the stock uv image. Each run downloads `requests` from PyPI.

### Setup

Argo CD deploys the `k8s/` directory. Its `Application` and the [Sealed Secrets](https://github.com/bitnami-labs/sealed-secrets) controller are managed in [k8s-config](https://github.com/EcoFreshKase/k8s-config). You need `kubeseal` on your machine and access to the cluster. Fill in the secrets before adding the `Application`.

1. Encrypt each value. Run the command, paste the value, press Enter and then Ctrl+D:

   ```bash
   kubeseal --raw --namespace nuudel-poll --name nuudel-poll --from-file=/dev/stdin
   ```

2. Replace the placeholders in [`k8s/sealed-secret.yaml`](k8s/sealed-secret.yaml) with the output. The encrypted values are safe to commit. They only work in this cluster, and only with this name and namespace.

   | Key | Value |
   |---|---|
   | `NUUDEL_MAIL` | Author's email address; Nuudel sends it the poll links and vote notices |
   | `DISCORD_WEBHOOK_URL` | Webhook URL, from the Discord channel's **Edit Channel → Integrations → Webhooks** |

3. Commit and push. With auto-sync on, Argo CD also deploys every later change on `main`, including changes to the scripts.

### Manual dry run

```bash
kubectl -n nuudel-poll create job dry-run --from=cronjob/monthly-poll --dry-run=client -o yaml | kubectl set env --local -f - CREATE=false MONTH=2027-03 -o yaml | kubectl create -f -
```

```bash
kubectl -n nuudel-poll logs -f job/dry-run
```

This goes through Nuudel's form up to the review page, which sends the email address to Nuudel, but creates no poll and posts nothing. `MONTH` is optional. Delete the job before the next dry run: `kubectl -n nuudel-poll delete job dry-run`.

Without `CREATE=false`, a job made from the CronJob **really creates the poll** and posts it.

### If a run fails

- Kubernetes does not retry a failed run, because a retry could create a duplicate poll. **Before starting a new one by hand, check your email for a message from Nuudel.**
- If only the Discord post failed, the poll already exists. Share the public link from Nuudel's email by hand.
- If the public link was not found, the Discord message says so, and the link is in Nuudel's email.
- If the server was off at the scheduled time, the run starts when it is back, up to 24 hours late.

The logs contain no poll links, email address or webhook URL. The private admin link is only in Nuudel's email.

## Tests

The tests are offline. They use a fake Nuudel server and a mocked Discord:

```bash
uv run --no-project --with requests python -m unittest discover tests
```
