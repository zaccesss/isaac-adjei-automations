# Jobs

The larger jobs, each a Python package in a folder of its own. A job that fits in one file is a script in
[`scripts`](../scripts/README.md) instead.

| Job | What it does | Started by |
| --- | --- | --- |
| [`scraper`](scraper/README.md) | A daily data sync | [`job-scraper.yml`](../.github/workflows/job-scraper.yml), by dispatch only |

## How a job here runs

This folder goes on the Python path and a job runs by its module name. From the repo root:

```bash
export PYTHONPATH=jobs
python -m scraper
```

The workflow sets `PYTHONPATH` the same way. The scripts that import a job and the tests add this folder to the
path themselves. Each job's own README lists its modes and the environment it needs.

## Tests

The tests live in [`tests`](../tests) at the repo root and run on every push and pull request:

```bash
pip install -r scripts/requirements-dev.txt
python -m pytest tests/
```

They touch no network and no database. Every write goes to a stand-in client that records the statement,
so a test can assert exactly which rows a code path would have changed.
