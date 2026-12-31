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
