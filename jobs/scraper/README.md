# scraper

A daily data sync, run as a package by its workflow. It only inserts and updates
rows; it never deletes anything.

## Running

From the repo root, with `jobs` on the Python path, which is what the workflow does:

```sh
export PYTHONPATH=jobs
python -m scraper
python -m pytest tests/   # the tests (they set their own path)
```

Every setting comes from the environment. A missing optional setting skips its feature; nothing crashes.
`SCRAPER_DRY_RUN=1` rehearses a run and prints each write instead of sending it.

## What a run may write

| Row | What a run does to it |
| --- | --- |
| Not seen before | Inserts it |
| Scraped, seen again | Refreshes what the source itself states. A field that was worked out (category, pay, dates and the like) is filled only while it is empty |
| Progressed by hand | Stamps it as seen and nothing else |
| Verified (`verified_at` set) | Stamps it as seen and archives it once it has closed. Nothing else |
| Added outside the scraper (a source named in `OUTSIDE_SOURCES`, `agent:...` or `import:...`) | Never relabels it and never archives it for going unseen. It is archived once its deadline has passed |

The same role found under a second link is kept as one row: the more direct link stays and the other
listing is stored against it with `duplicate_of`. A source gets one second listing per row. The row
that is shown takes the dates its second listing states. A listing whose own address only changed
shape (a page link that gained a fragment, an Adzuna link with new tracking parameters) moves the stored
row to the new address instead.

## Archiving

| Sweep | Rows it hides |
| --- | --- |
| Unseen for 14 days | Scraped rows the scraper found that are not verified |
| Deadline passed | Every scraped row |
| Advert found closed (`advert_open` false) | Scraped rows the scraper found |

A row hidden for going unseen comes back when a source lists it again. A row hidden by hand, a verified
row and a row past its deadline stay hidden. Once a row has closed, the same title under a new link is
stored as a new advert.

The rules live in [`db.py`](db.py) and each has a test in [`tests`](../../tests).

## Sources that are pages, not feeds

Two sources read public pages that need no login and whose robots files allow it, with a pause between
requests: [`sources/step.py`](sources/step.py) (placements at small and medium UK firms, two pages a run)
and [`sources/ukesf.py`](sources/ukesf.py) (the UKESF scholarship placements, one page per employer,
read on Mondays and Thursdays and stored only while an employer is taking applications). Both are capped
in [`config.py`](config.py) and pass the stricter new-source check.

## Adding an employer

Each hiring system has a list in [`data/companies.py`](data/companies.py). Check a slug with one read of
the public endpoint its source uses and add it only when the answer is that employer's own board. An
unknown slug does not always fail: some systems answer with an empty list or a demo board.
