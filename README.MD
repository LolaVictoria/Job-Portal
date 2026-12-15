# Personal Job Alerts

A personal job discovery and email notification system.

## Goals
- Find early-career software engineering and technical writing roles.
- Find graduate, junior, associate, and coordinator project management roles.
- Search international and remote opportunities.
- Avoid duplicate alerts.
- Use permitted APIs, feeds, and job-board access methods.

## Local dashboard API foundation

The first API layer is read-only and exposes jobs already collected by the
six-hour scheduler. It does not yet run live provider searches.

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
- Interactive API docs: http://127.0.0.1:8000/docs

Set `DATABASE_URL` in your local `.env` before starting the API.
