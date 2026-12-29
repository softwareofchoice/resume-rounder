# resume-rounder

A Python REST API that tailors a resume to one job by leaving out weak bullet points. It has no pages: its UI is
`/jobs/{id}/resume` in [job-tracker](https://github.com/softwareofchoice/job-tracker), which also sends it the posting. Jobs
come from [job-listing-app](https://github.com/softwareofchoice/job-listing-app).

`README.md` covers setup, the API and checks. It is the place for user-facing instructions.

## How it works

`app/tailor.py` runs the steps in the background and stores results as JSON files in `data`:

1. `resume.py` reads the file, and adds links hidden behind words.
2. `outline.py` has the LLM sort the text into sections. The result is stored for each version of the resume.
3. `assess.py` has the LLM score each bullet point, using `guidelines.md`.
4. `render.py` writes PDF and Word. Keep the two looking the same.

## Decisions to keep

- The LLM never writes resume text. `outline.py` checks that every line is in the original word for word.
- The user decides: the LLM's removals are suggestions that job-tracker shows with reasons.
- One page, whatever the experience: `render.py` tries `LEVELS` from roomy to tight, then `tailor.py` cuts the lowest
  scores. The Word file cannot be measured, so it uses the layout chosen for the PDF, with exact line heights.
- The resume and LLM settings come from job-listing-app's `config.yaml`, mounted read-only. Settings
  this app does not know are ignored.
- Results are found by the posting's address, because job-listing-app's ids start again when its database is emptied.
- No database, so that the hosted ones can sleep.
- There is no login: ports are only published on `127.0.0.1`, and `app/api.py` refuses requests that a browser sends
  from another website, because each one costs money.
- When the API changes, update `src/lib/rounder.ts` and `src/lib/server/rounder.ts` in job-tracker too.

Not yet confirmed by the developer sessions: a run with a real model. The wiki could not be opened from there, so
`guidelines.md` and the layout follow summaries of it.

## Conventions

- Python 3.12 or newer, 100 columns, few comments, plain words in messages to the user.
- Before committing: `ruff check .`, `ruff format --check .` and `pytest`.
- Do not open pull requests unless asked.
