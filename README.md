# Real or AI

Upload a video of a person and find out whether that person is likely to be **AI-generated**. Gemini watches the
whole video with its sound three times and studies six still frames up close. Code then combines what those four looks
found with what the file itself says, and gives one verdict:

- **AI-generated: the file says so**
- **Likely AI-generated**
- **Unsure: check it yourself**
- **No signs of AI found**
- **No person found**

Every finding points to the moment in the video that shows it. Click the time and the video plays from there.

It runs on your own computer with your own Gemini API key. There is no login and no database: checks are folders on
disk.

![A checked video: verdict, score, the video with its still frames, and the checks](docs/walkthrough/04-verdict-ai.png)

A step-by-step tour with screenshots is in [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md).

## What it can and cannot tell you

- **It is a guide, not proof.** It catches the visible and audible traces that today's generators often leave:
  morphing faces, wrong hands, synthetic voices, impossible physics, watermarks. A carefully made or heavily compressed
  fake may leave none of them.
- **"No signs of AI found" never means "real".** The service never says a video is real. It says nothing suspicious
  was found.
- **The model sees the content as well as the artefacts.** On the samples it noticed a Sora watermark and Bible
  figures filming selfies. That helps with obvious fakes, but a plausible scene without such clues is much harder.
- **Results vary a little between runs.** The same clip scored 79, 76 and 76 in three runs. The verdict stayed the
  same. See [Why two checks of the same video can differ](#why-two-checks-of-the-same-video-can-differ).
- **It has been tried on a handful of clips, not benchmarked.** There is no accuracy figure. Use it as a second opinion
  and check the moments it points to.

## Set up

You need:

- [uv](https://docs.astral.sh/uv/). Install it with `curl -LsSf https://astral.sh/uv/install.sh | sh` or `brew install uv`.
  uv installs Python 3.12 for you if you do not have it.
- [ffmpeg](https://ffmpeg.org/), which includes `ffprobe`. Install it with `brew install ffmpeg` (macOS) or
  `sudo apt install ffmpeg` (Ubuntu).
- A Gemini API key (next section).

```bash
git clone https://github.com/daarisameen/real-or-ai-video-dectector.git real-or-ai-video
cd real-or-ai-video
./scripts/setup.sh        # checks the tools, installs the packages, creates .env from .env.example
```

`setup.sh` runs `uv sync --python 3.12` and copies `.env.example` to `.env` if there is no `.env` yet.

### Add your own Gemini API key

Every user needs their own key. The repo does not include one.

1. Open [Google AI Studio → API keys](https://aistudio.google.com/apikey) and sign in with a Google account.
2. Click **Create API key** and copy it.
3. Open `.env` in the repo folder and paste the key after `GOOGLE_API_KEY=`:

   ```bash
   GOOGLE_API_KEY=your-key-here
   ```

4. Save the file. You do not need to restart anything: the service reads `.env` again when it changes. The pill at the
   top right of the page turns green and says **AI ready**.

Keep the key private:

- `.env` is listed in `.gitignore`, so git does not commit it. Never put the key in `.env.example` or in code.
- If a key is ever shared by mistake, delete it in AI Studio and create a new one.

To use a key for one run without saving it, set it in the environment instead. The environment wins over `.env`:

```bash
GOOGLE_API_KEY=your-key-here uv run realorai serve
```

Each check makes 4 Gemini calls. Google's free tier has rate limits; if checks fail with a rate-limit error, wait a
minute or use a key with billing enabled.

## Run

```bash
uv run realorai serve
```

Open <http://127.0.0.1:8190>, drop a video on the page and press **Check the video**. A 20-second clip takes about
20 seconds.

The service listens on 127.0.0.1 only. It has no login, so do not expose it to a network. To change the port, add
`--port 8200`. For development, `--reload` restarts it when the code changes.

### Try it with the samples

```bash
./scripts/get-samples.sh
```

This downloads three public-domain videos from Wikimedia Commons and cuts short clips into `data/samples/`:

| Clip | What it is | Verdict in our runs |
|---|---|---|
| `ai-generated.mp4` | 20 s of AI-made "selfie vlogs" of Bible figures (Google Veo 3, with voices) | Likely AI-generated, 76–79 |
| `real-person.mp4` | 20 s of a U.S. Navy training film: a real instructor, filmed on a camera | No signs of AI found, 22 |
| `sora-bodycam.mp4` | 10 s of a Sora-made fake police body-camera clip, portrait | Likely AI-generated, 76 |

Sources and licences are in [samples/README.md](samples/README.md).

### Command line

Check a video in the terminal, without the web page:

```bash
uv run realorai check data/samples/sora-bodycam.mp4
uv run realorai check my-video.mp4 --out report/   # also writes report/result.json and report/report.md
uv run realorai check my-video.mp4 --json          # prints the whole check as JSON
```

It prints each stage, then the verdict and every check:

```text
Verdict: Likely AI-generated  (AI likelihood 76/100)
  - 4 of 4 looks said AI-generated, 0 said real, 0 could not tell.
  - The average AI likelihood across the looks was 76 out of 100.
  - Looks agreed on signs of AI in 7 checks: Face stays the same, Mouth and lip sync, ...

 ! Face stays the same      Signs of AI    3 signs / 0 natural of 3 looks 0:04-0:05, 0:04-0:06
 ? Eyes and blinking        Unclear        0 signs / 0 natural of 4 looks
 ✓ Lighting and shadows     Looks natural  1 signs / 3 natural of 4 looks 0:00-0:02, 0:00-0:03
```

A check made in the terminal is saved like any other. While `serve` runs, it also appears in the web page.

### HTTP API

The web page uses this API, and you can call it yourself. Interactive docs are at <http://127.0.0.1:8190/docs>.

| Method and path | What it does |
|---|---|
| `GET /health` | Whether a video can be checked, and what to set if not |
| `POST /api/checks` | Upload a video (form field `video`). Returns `202` and the check; the check runs in the background |
| `GET /api/checks` | All checks, newest first, with their verdicts |
| `GET /api/checks/{id}` | One check: its status and stage, and its `result` once completed |
| `POST /api/checks/{id}/retry` | Check the same video again |
| `DELETE /api/checks/{id}` | Delete the check and its files |
| `GET /media/{id}` | The video (supports range requests, so it can be scrubbed) |
| `GET /media/{id}/still/{n}` | Still frame `n` (1–6) that the model looked at |

```bash
id=$(curl -s -F video=@data/samples/real-person.mp4 http://127.0.0.1:8190/api/checks | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
curl -s http://127.0.0.1:8190/api/checks/$id | python3 -m json.tool   # repeat until "status" is "completed"
```

A check's `status` moves from `queued` to `processing` to one of:

- `completed`: there is a verdict.
- `quality_failed`: the video cannot be checked, for example because it is too short or too small. `result.problems`
  says why.
- `failed`: `errorCode` is one of:
  - `model_unavailable`: no key, a refused key, an outage or a rate limit.
  - `model_failed`: the model's answers were unusable.
  - `media_failed`: ffmpeg could not convert the video.
  - `interrupted`: the service stopped during the check.
  - `internal`: anything else.

## How the AI pipeline works

The model **describes**, and code **decides**:

- Gemini is asked what it sees and hears, check by check, with times. It answers in a fixed JSON shape.
- Fixed rules in [`fusion.py`](src/realorai/fusion.py) turn those answers into the verdict. The same answers therefore
  always give the same verdict, and every verdict can be traced back to the answers behind it.

```mermaid
flowchart TD
    A[Upload] --> B[Read the video<br/>ffprobe facts]
    B --> C[What the file says<br/>generator names in metadata,<br/>Content Credentials C2PA]
    B --> D{Quality gate<br/>1 s to 5 min, at least 240 px}
    D -- fails --> Q[Recording not usable]
    D -- passes --> E[Copy the AI watches<br/>H.264/AAC MP4, max 960 px and 18 MB,<br/>no metadata]
    D -- passes --> F[6 still frames<br/>up to 1280 px]
    E --> G1[Video look 1]
    E --> G2[Video look 2]
    E --> G3[Video look 3]
    F --> H[Still-frames look]
    G1 & G2 & G3 & H --> I[Scoring rules in code]
    C --> I
    I --> J[Verdict, score, reasons,<br/>9 checks with times]
```

### The stages of one check

The page shows these stages as they happen. Only one check runs at a time, and others wait in the queue.

| # | Stage | What happens | Where |
|---|---|---|---|
| 1 | Waiting for a free worker | Waits until no other check is running | [`pipeline.py`](src/realorai/pipeline.py) |
| 2 | Reading the video | `ffprobe` reads the length, size, frame rate, codecs and metadata tags. The file's own signals are read (below). The quality gate checks for 1 s to 5 min and at least 240 px on the short side | [`media.py`](src/realorai/media.py), [`signals.py`](src/realorai/signals.py) |
| 3 | Preparing the copy the AI watches | ffmpeg makes an H.264/AAC MP4, at most 960 px wide, with a bitrate chosen so the file stays under 18 MB. That is small enough to send in a single request. Mono 64 kbps sound is kept; metadata tags are left out | `media.make_proxy` |
| 4 | Taking still frames | 6 JPEGs from the original at up to 1280 px, spread evenly between 5% and 95% of the video. The ends are skipped to avoid fades and title cards | `media.extract_still` |
| 5 | Looking at the video | 4 Gemini calls run at the same time: 3 looks at the whole video with sound, and 1 look at the 6 still frames | [`model.py`](src/realorai/model.py), [`prompts.py`](src/realorai/prompts.py) |
| 6 | Scoring | Rules in code combine the looks and the file's signals into the verdict | [`fusion.py`](src/realorai/fusion.py) |

### What the file says (read in code, no AI)

[`signals.py`](src/realorai/signals.py) reads two things before any model call:

- **Generator names in the metadata.** Some tools write their name into the file: Sora, Veo, Runway, Pika, Kling, Luma
  Dream Machine, Hailuo/MiniMax, Synthesia, HeyGen, D-ID, Stable Video Diffusion and others. The service looks for
  these names as whole words in the container and stream tags.
- **Content Credentials (C2PA).** The service looks for a C2PA manifest in the first and last 4 MB of the file. It also
  checks whether the manifest names the IPTC digital source type `trainedAlgorithmicMedia` or
  `compositeWithTrainedAlgorithmicMedia`, which is how Content Credentials declare that a model made the media. The
  manifest's signature is not verified.

If either is found, the verdict is **AI-generated: the file says so**, whatever the looks say.

Neither being found proves nothing: re-encoding, uploads and screen recordings strip these marks. None of the samples
carried any. A few facts are also shown as context but never counted, such as "no sound track" or "a short clip".

### The nine checks

Each look rates each check as `signs_of_ai` (a specific artefact was seen or heard), `looks_natural` (checked and
fine) or `cannot_tell` (not shown clearly enough). It also gives a start and end time and a one- or two-sentence
observation.

| Check | What the model looks for | Looked at in |
|---|---|---|
| Face stays the same | No morphing, melting, warping or edge flicker, especially when the head turns or something passes in front | video |
| Eyes and blinking | Natural blink rate, eyes moving together, matching catchlights, round pupils of equal size | video, stills |
| Mouth and lip sync | Lips in time with the words; teeth and tongue solid, the right number and shape | video, stills |
| Skin and hair | Pores and natural unevenness, not waxy or airbrushed; separate hair strands and clean edges | video, stills |
| Hands and body | Five fingers of the right shape; hands, jewellery and clothing keep their shape; plausible proportions | video, stills |
| Motion and physics | Weight and momentum; no gliding feet, objects passing through each other, or things appearing or changing | video |
| Background and objects | A stable background; objects keep their shape and count; text and logos are real words | video, stills |
| Lighting and shadows | Light on the person matches the scene; shadows and reflections are consistent | video, stills |
| Voice and sound | Natural breathing and pauses, room sound that fits; not robotic, metallic or unnaturally clean | video |

The system prompt tells the model to report only what it can see or hear, with the time it happens. It also says that
low quality, compression, motion blur, beauty filters and ordinary editing are common in real videos and are **not**
signs of AI by themselves.

### The four looks

| Look | Sees | How |
|---|---|---|
| Video looks 1–3 | The whole copy, with its sound | The video is sent inline with `fps` set to 5 frames a second, at most 300 frames in all, and never under 0.5 fps. A 20 s clip is watched at 5 fps and a 5-minute one at 1 fps. Temperature is 0.6, and each look uses a different seed (1, 2, 3), so the three looks are separate opinions rather than one opinion repeated |
| Still-frames look | The 6 still frames at up to 1280 px, each labelled with its frame number and time | Temperature is 0.2 and the seed is 101. It catches fine detail (skin, hands, eyes, text) that the downscaled video copy loses. It answers with a frame number, which code turns back into a time |

Every look also answers:

- whether a person is present, with a few words on who;
- its overall verdict: `ai_generated`, `real` or `cannot_tell`;
- an AI likelihood from 0 to 100;
- a two-sentence summary.

Each answer is constrained by a JSON schema (`response_schema`, with Pydantic models in `model.py`), so it always
parses. Code then cleans it up:

- unknown or repeated checks are dropped;
- times are kept inside the video;
- a `cannot_tell` rating loses its times;
- the still-frames look cannot rate video-only checks such as sound.

### How the verdict is decided

First, each check is combined across the looks that cover it (4 looks for most checks, 3 for video-only ones):

- **Signs of AI** when at least 2 looks found signs and more looks found signs than found it natural.
- **Looks natural** when at least 2 looks found it natural and more found it natural than found signs.
- **Unclear** otherwise. A check is also marked as disagreeing when some looks found signs and others found it natural.

The times of the agreeing looks become the evidence chips next to the check.

Then the verdict is the first of these rules that applies. "Score" is the average AI likelihood over the looks that
answered.

| # | Rule | Verdict |
|---|---|---|
| 1 | The file declares itself AI-made (metadata or Content Credentials) | **AI-generated: the file says so** |
| 2 | Most of the video looks saw no person | **No person found** |
| 3 | More than half the looks said `ai_generated` and the score is at least 60 | **Likely AI-generated** |
| 4 | At least 2 checks are **Signs of AI** and the score is at least 50 | **Likely AI-generated** |
| 5 | More than half the looks said `real`, the score is at most 40, and no check is **Signs of AI** | **No signs of AI found** |
| 6 | Anything else | **Unsure: check it yourself** |

The reasons shown under the verdict come from the same numbers, for example "4 of 4 looks said AI-generated…" and
"Looks agreed on signs of AI in 6 checks: …".

### Real numbers from the samples

These runs used `gemini-3.5-flash` with the default settings, on 24 December 2026:

| | `ai-generated.mp4` | `real-person.mp4` | `sora-bodycam.mp4` |
|---|---|---|---|
| Clip | 20 s, 1920×1080, sound | 20 s, 1920×1080, sound | 9.8 s, 480×874, sound |
| Verdict | Likely AI-generated (3 of 3 runs) | No signs of AI found | Likely AI-generated (2 of 2 runs) |
| Score | 79, 76, 76 | 22 | 76, 76 |
| Looks saying AI / real | 4 / 0 | 0 / 4 | 4 / 0 |
| Checks with agreed signs of AI | 9 of 9 | 0 of 9 | 7, then 6 of 9 |
| Gemini calls | 4 | 4 | 4 |
| Input / output tokens | 30,821 / about 2,500–2,800 | 30,821 / 2,829 | 19,835 / 2,168 |
| Time per call | 9–16 s, side by side | 9–15 s | 8–15 s |
| Total time | about 18 s | about 18 s, after 17 s in the queue | about 16 s |

What the looks pointed at:

- **AI clip:** hands warping into a stone at 0:13–0:16, teeth merging, waxy skin, and the background morphing between
  scenes.
- **Sora clip:** a man sprouting drone rotors and flying off at 0:04–0:08, and the visible Sora watermark.
- **Real clip:** every check looked natural, including lip sync, the hands handling the needle, and room sound.

### Why two checks of the same video can differ

- The video looks run at temperature 0.6 on purpose, so that they are separate opinions. That means a second check
  can give slightly different likelihoods and times: the AI clip scored 79, then 76.
- A check that only one look flagged can cross the "two looks agree" line in one run and not the next. The Sora clip
  had **Skin and hair** at 2 looks in one run and 1 in the other. That is why it showed 7 agreed checks, then 6.
- The verdict is steadier than the details because it needs a majority of looks. Borderline videos can still move
  between **Unsure** and a firm verdict. Every result records the model, the prompt versions (`video-look/v1`,
  `stills-look/v1`) and the pipeline version, so runs can be compared.

### What goes to Google, and when calls fail

- **Sent to the Gemini API, per check:**
  - the downscaled copy of the video, at most 960 px and 18 MB, with mono sound and no metadata tags;
  - the 6 still frames;
  - the prompts.

  The file name is not sent. The original and every result stay in `data/` on your computer. Google's
  [Gemini API terms](https://ai.google.dev/gemini-api/terms) apply to what is sent.
- **Retries:** each call is tried up to 3 times, waiting 2 s and then 4 s, on rate limits, timeouts and server errors.
  Each call has a 180 s limit (`REALORAI_TIMEOUT_S`).
- **Partial failure:** if some looks fail, the verdict uses the others and the result carries a warning. If every
  look fails, the check fails with `model_unavailable` (key, quota or outage) or `model_failed`. Press **Check again**
  once it is fixed.
- **Interrupted:** if the service stops during a check, that check is marked failed on the next start, and you can
  check it again.

## Configure

Settings come from the environment first, then from `.env`.

| Setting | Default | What it does |
|---|---|---|
| `GOOGLE_API_KEY` | (none) | Your Gemini API key. Required |
| `REALORAI_MODEL` | `gemini-3.5-flash` | The Gemini model used for every look |
| `REALORAI_VIDEO_LOOKS` | `3` | How many separate looks at the whole video (1–5). Fewer is cheaper but less steady |
| `REALORAI_DATA_DIR` | `data` | Where checks are kept. A relative path is relative to the repo |
| `REALORAI_TIMEOUT_S` | `180` | Time limit for one model call, in seconds |

## Project layout

```text
src/realorai/
  app.py        HTTP service: API, video and still-frame files, the web page
  cli.py        `realorai serve` and `realorai check`
  pipeline.py   one check, stage by stage, from the upload to result.json
  media.py      ffprobe, the copy the AI watches, still frames
  signals.py    what the file says: generator names in metadata, Content Credentials
  prompts.py    the nine checks and the prompts (versioned)
  model.py      Gemini calls, answer schemas, retries, cleaning the answers
  fusion.py     scoring rules: from the looks to the verdict
  store.py      checks as folders on disk
  settings.py   settings from the environment and .env
  web/          the page: index.html, style.css, app.js (no build step)
scripts/        setup.sh, get-samples.sh
samples/        where the sample videos come from
tests/          pytest: fusion rules, signals, answer cleaning, media, the API end to end
docs/           WALKTHROUGH.md and its screenshots
data/           checks/<id>/ (check.json, original, proxy.mp4, frames/, result.json) and samples/; not in git
```

## Tests

```bash
uv run pytest          # 38 tests, about 3 s; uses a fake model, so no key or network is needed
uv run ruff check .    # lint
uv run ruff format .   # format
```

The tests make small videos with ffmpeg's test source and cover:

- every scoring rule;
- metadata and C2PA scanning;
- answer cleaning;
- the video copy (including that its metadata is left out) and still frames;
- the whole API, from upload through retry to delete, with a model that is faked.

## Good to know

- **Best input:** 5 seconds to 2 minutes, with the person's face visible and the original file rather than a screen
  recording. Longer videos are watched at fewer frames a second, which can hide brief artefacts.
- **Videos without sound** are fine. **Voice and sound** is then rated "can't tell", and lip sync is judged by sight.
- **Faces that are only partly AI**, such as a face swap or AI lip sync on real footage, are covered by the face, mouth
  and skin checks. They are harder to catch than fully generated video.
- **Deleting a check** removes its folder: the original, the copy, the frames and the result.
- **"AI not ready"** in the corner: the banner says what to fix, usually `GOOGLE_API_KEY` missing from `.env`.
- **Checks failing with a rate limit:** the free tier allows only a few requests a minute, and each check makes 4. Wait
  and press **Check again**, or set `REALORAI_VIDEO_LOOKS=1`.
