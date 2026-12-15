# Personal Job Alerts

A personal job discovery and email notification system.

## Goals
- Find early-career software engineering and technical writing roles.
- Find graduate, junior, associate, and coordinator project management roles.
- Search international and remote opportunities.
- Avoid duplicate alerts.
- Use permitted APIs, feeds, and job-board access methods.

## Local dashboard API foundation

The API exposes jobs already collected by the six-hour scheduler and supports
manual searches across enabled Workday, Greenhouse, and Lever boards configured
in `data/companies.csv`. Manual search results are returned to the caller and
are not inserted into the scheduler jobs table.

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Start the API from the project root:

```bash
uvicorn src.api.main:app --reload
```

Then open:

- API health: http://127.0.0.1:8000/api/health
- Saved scheduler jobs: http://127.0.0.1:8000/api/jobs
- Manual search: `POST http://127.0.0.1:8000/api/search`
- Interactive API docs: http://127.0.0.1:8000/docs

Set `DATABASE_URL` in your local `.env` before starting the API.

### Manual search request example

```json
{
  "query": "backend engineer",
  "locations": ["Canada", "United Kingdom", "Remote"],
  "sources": ["workday", "greenhouse", "lever"],
  "limit": 100
}
```

The endpoint searches enabled company boards listed in `data/companies.csv`.
Workday uses its native `searchText` parameter. Greenhouse and Lever board
results are fetched and filtered locally. A manual search does not save results,
trigger email notifications, or call recruiter/contact enrichment APIs.
