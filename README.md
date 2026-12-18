# Cortex SalesCoach

An audio-first sales review workspace. Open a coaching note to hear its supporting line in the recording. The included Northline purchasing pilot is a fictional call voiced with two local CMU Flite voices. Its audio, transcript, fonts, and reviewed scorecard ship in the project. Demo playback makes no external requests.

## Run locally

Install Python 3.11 or 3.12, Node 22+, and FFmpeg with ffprobe on PATH. The ZIP includes the production frontend. Node is needed when rebuilding the interface. Run commands in the extracted project directory.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open http://127.0.0.1:8000. On Windows use `.venv\Scripts\Activate.ps1` and `Copy-Item .env.example .env`. For a source checkout without compiled assets, run `npm ci` and `npm run build` in `web/` first. After setup, `python run.py` starts both services. The public sample is read-only.

Click the **Cortex SalesCoach** wordmark in the header to open the home page at http://127.0.0.1:8000/home. It explains what the software does and walks through signing in, using the sample call, uploading, correcting speakers, reading the scorecard, and team review. All of its text and styling live in `home.py`; edit that file and restart the API to change the page. 

## Accounts

On first startup the app creates a manager with username `admin` and local password `admin123`. For an internet-facing installation set a unique `ADMIN_PASSWORD` in the environment before the first launch. Existing accounts retain their credentials on upgrade.

Choose **Sign in → Create rep account** to register and enter the library. Choose a password with at least ten characters. New reps join the built-in manager’s team. Managers can use **Team review → Create rep account** to add reps to their own team while staying signed in. Website registration always creates a rep.

## Enable real transcription

Install the appropriate PyTorch wheel for your machine, then install the transcription dependencies. Example for a Linux CPU machine:

```sh
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-asr.txt
```

On macOS use the normal PyPI torch wheel. On a CUDA host choose the CUDA wheel matching the installed driver. The worker selects CUDA FP16 when available and CPU FP32 otherwise. It loads the exact Hugging Face Transformers checkpoint `openai/whisper-large-v3-turbo` on first use. The weights download is roughly 1.6 GB. Budget several GB for the environment and cache and allow several GB of RAM for inference. CPU processing time depends on the recording and host. Mount a persistent Hugging Face cache by setting `HF_HOME`. Once the complete checkpoint is cached, Hugging Face supports `HF_HUB_OFFLINE=1`. FFmpeg decodes audio to private 16 kHz PCM WAV for stable seeking. The worker uses overlapping 30-second windows. The UI and sentiment analysis are intended for English calls.

## Configure review

Edit the server's `.env`. Set `LLM_PROVIDER=groq`, `GROQ_API_KEY`, and `GROQ_MODEL`, or set `LLM_PROVIDER=openrouter`, `OPENROUTER_API_KEY`, and `OPENROUTER_MODEL`. For Groq choose an accessible chat model supporting JSON object output from the console. For OpenRouter choose a currently listed free model with JSON output support, using its full model ID including the `:free` suffix where applicable. Verify the price and quota in your provider account. Model IDs are intentionally explicit. The app calls only the chosen endpoint and model. Restart the API and worker after environment changes. A quota or validation failure retains the transcript, metrics, and retry action.

Provider catalogs: https://console.groq.com/docs/models and https://openrouter.ai/models

## Review a recording

1. In Call library choose Upload call. Add a title, a rep, and the speaker layout. Use separate-channel mode only when the recording has one speaker per channel. Use mixed mode for ordinary mono or mixed stereo. The default limits are 60 MB and 30 minutes.
2. After decoding and validating the upload, the server queues a job and returns a call ID. The worker transcribes and saves timestamped turns, then requests a review. Refresh or close the tab and return to the call later.
3. For mixed audio, use Edit speaker or split turn. To split a turn, choose the time in recording seconds and the final word belonging to the first speaker. Each edit invalidates the old review and schedules a replacement. After a failed review you can still edit turns. The job lock prevents an inference result from overwriting a concurrent user edit.
4. The lane diagram shows transcript timing. Use the seek slider, playback-speed control, timestamp buttons, or citation buttons. The original recording time is preserved. Reviewing a citation selects the turn and starts playback.
5. In Team review, select dates and a sortable heading, then select a rep to see the underlying calls. All sample data is excluded. Incoming recordings with incomplete scorecards count toward total calls, not the overall average.

## Scoring and evidence

Opening measures shared purpose (15%). Discovery measures exploration of goals and impact (35%). Objections measures how a stated concern was handled (25%). Next steps measures agreement on an action, owner, and timing (25%). Each criterion scores from 0 to 4. Zero requires a clear missed opportunity. One indicates an attempt, two partial effectiveness, three effective behavior, and four specific, confirmed behavior. Unobserved or inapplicable criteria receive null. The overall score is the sum of weight × points / 4 and appears only with four valid ratings.

Each summary statement, observation, and scored behavior needs a literal quote tied to a stored turn ID. The backend checks the schema and quote membership and retries malformed output once. A valid citation verifies the quoted words. A manager can listen and assess the interpretation.

Speaking time merges overlapping intervals for each speaker. Cross-speaker overlap credits both speakers. The ratio divides rep speaking time by the sum of both speakers' credited seconds. Silence outside transcript segments is excluded. Whisper timestamps are estimates and can include pauses inside a segment. VADER estimates positive, neutral, or negative wording from the mean compound score of labeled customer turns. Role-dependent results stay unavailable until all turns are labeled.

## Operations

- `DATABASE_URL` defaults to `sqlite:///data/salescoach.db` for local development. Set it to a Supabase `postgresql://...` connection string for production. `AUDIO_BACKEND` is `local` (files under `AUDIO_STORAGE_DIR`, default `data/audio`) or `supabase` (private bucket `SUPABASE_BUCKET`, default `salescoach-audio`). Media is served through authorized range requests locally and short-lived signed URLs on Supabase. Basic account passwords use salted scrypt. Server-signed session cookies expire after eight hours.
- Migrations run at startup against either backend; `store.py` holds the schema and creates it idempotently. The jobs table is persistent. A local worker holds an OS file lock and requeues interrupted jobs after restart. On serverless, `POST /api/jobs/run` processes up to `JOBS_PER_RUN` queued jobs; claim uses `FOR UPDATE SKIP LOCKED` on PostgreSQL so concurrent invocations are safe. A retry uses existing saved turns.
- The previous starter's SQLite database is left intact. Migrate individual reps using `python import_legacy.py /path/to/starter.sqlite3 "Old rep name" mara`. This explicitly assigns ownership and imports original turn IDs as stable references, scores, and tips. Repeated imports preserve existing rows. The starter did not store audio or cited summaries. Archived rows display their transcript and scored evidence. Keep the original database for the original free-text summary.
- Deploy on a VM or persistent container host with FFmpeg for local audio and a supervised `worker.py`, or deploy serverless to Vercel with Supabase. For Vercel: create a Supabase project, run the schema in `store.py` once (startup migration does this automatically), create a **private** Storage bucket named `salescoach-audio`, then set `DATABASE_URL`, `AUDIO_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SESSION_SECRET`, `COOKIE_SECURE=true`, `CRON_SECRET` and the provider keys as Vercel environment variables. `vercel.json` builds the frontend and schedules `/api/jobs/run` every minute; protect that endpoint with `CRON_SECRET`. Transcription still requires FFmpeg and a model cache on the processing host — a Vercel function has limited time and ephemeral disk, so for real calls keep `worker.py` on a small persistent machine connected to the same Supabase database and bucket, with `AUDIO_BACKEND=supabase`. The local default session secret is generated once and stored in the DB. Choose recording retention and access rules appropriate for the team before collecting customer calls.
- Environment options and defaults are in `.env.example`. Assets are bundled locally. The fonts are DM Sans and Instrument Serif, distributed under the accompanying OFL files. The sample script and performance are synthetic. To regenerate, use `python make_demo.py` with an FFmpeg build containing the Flite filter and SLT/RMS voices.

## Verification and source layout

Run `python -m pip install pytest numpy` and `python -m pytest -q` at the project root. Run `npm ci && npm run build` in `web/` for strict TypeScript and a production bundle. Provider tests use mock responses. Test your actual account by uploading the included stereo `assets/demo.wav` with the rep on the left.

| File | Responsibility |
| --- | --- |
| app.py, store.py | Session and team permissions, call routes, SQLite/PostgreSQL abstraction |
| audio.py | Local or Supabase Storage backend for decoded call recordings |
| home.py | Editable home/guide page served at `/home` from the header wordmark |
| worker.py, media.py | Job queue (local lock or `FOR UPDATE SKIP LOCKED`), FFmpeg, channel mapping, Hugging Face transcription |
| api/index.py, vercel.json | Vercel serverless entrypoint, build and cron configuration |
| analysis_engine.py | Provider adapters, evidence validation, score and speaking-time calculations |
| web/src | React views, audio controls, transcript editing, typography and layout |
| assets, tests | Audible sample and automated regression checks |

