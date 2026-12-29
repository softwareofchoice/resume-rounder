# resume-rounder

Tailors your resume to one job. It compares the resume with the posting, and an LLM picks the weak bullet points to leave
out for each organization. You review every choice, then get a clean PDF or Word file.

This is a REST API with no pages of its own. You use it through **Find jobs** in
[job-tracker](https://github.com/softwareofchoice/job-tracker), for jobs found by
[job-listing-app](https://github.com/softwareofchoice/job-listing-app).

1. **Sort:** the LLM sorts the text of your resume into sections, organizations and bullet points. This happens once for
   each version of your resume.
2. **Compare:** the LLM scores every bullet point against the posting and the guidelines below, and says which ones to
   remove and why. At least two stay for each entry.
3. **Write:** the rest goes into a new file, with the most useful points of each entry first.

**It never rewrites anything.** The app checks that every line is in your resume word for word, and refuses the result
otherwise. It also lists words of your resume that did not make it into the new file.

## Set up

1. Set up [job-listing-app](https://github.com/softwareofchoice/job-listing-app) first, in a folder next to this one. Both
   apps use its `config/config.yaml`: the same `resume` and `llm` settings.

2. Copy the settings, then set `ANTHROPIC_API_KEY` in `.env`. With a local model, no key is needed.

   ```bash
   cp .env.example .env
   ```

3. Start the API:

   ```bash
   docker compose up --build -d
   ```

4. In job-tracker, open a job under **Find jobs** and choose **Tailor my resume**.

The apps can start in any order. Each one after the first prints a warning that the `job-apps` network was not created
for it, which is expected.

> The API has no login, so Docker Compose only publishes it on `localhost`.

With `provider: anthropic`, your resume and the posting are sent to Anthropic. Each job is one request, and each new version
of your resume one or two more. With `provider: ollama`, nothing leaves your computer, but small models may fail to copy
your resume exactly. The model needs `context_tokens` of 16384 or more for most resumes.

## Guidelines

The baseline is the [r/EngineeringResumes wiki](https://www.reddit.com/r/EngineeringResumes/wiki/index/).

- `app/guidelines.md` holds the rules for bullet points, and is sent to the LLM. Edit it to change what counts as weak,
  then run `docker compose up --build -d`.
- `app/render.py` holds the layout: one column, black text, no graphics, no period after bullet points.
- The result aims for one page. The app uses the largest text, margins and spacing that fit, down to the smallest the
  guidelines allow (10.5 points and 0.4 inches). It avoids leaving a few words alone on the last line of a bullet
  point. If that is not enough, it also leaves out the bullet points with the
  lowest scores, and says so in the reason. job-tracker warns if it is still longer.

The original layout of your resume is not kept.

## API

The full reference is at <http://localhost:8001/docs> while the app is running.

| Request | Result |
| --- | --- |
| `GET /api/status` | The resume and model in use, or what is wrong with the config |
| `POST /api/resumes` | Starts tailoring to a job with `title`, `company`, `url` and `description`. Returns 409 if it is running |
| `GET /api/resumes?url=` | The progress, and every bullet point with its score, reason and whether it is removed |
| `PATCH /api/resumes/{id}` | Sets the bullet points to leave out, with `{"removed": [2, 5]}` |
| `GET /api/resumes/{id}/pdf` or `/docx` | The tailored resume |

Requests that a browser sends from another website are refused.

Results are files in the `data` volume. `docker compose down -v` deletes them. Resumes attached to an application in
job-tracker are stored there.

## Run without Docker

Requires Python 3.12 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
export CONFIG_PATH=../job-listing-app/config/config.yaml
uvicorn app.api:app --reload --port 8001
```

## Checks

```bash
ruff check . && ruff format --check .
pytest
```
