# Walkthrough

A tour of Real or AI, from a fresh clone to a verdict. The screenshots come from real checks of the three sample
clips with `gemini-3.5-flash`.

## 1. Set up and start

```bash
./scripts/setup.sh          # tools, packages, .env
# put your own key in .env:  GOOGLE_API_KEY=...
./scripts/get-samples.sh    # optional: three sample clips into data/samples/
uv run realorai serve       # then open http://127.0.0.1:8190
```

## 2. If the key is missing

Without a key, the pill at the top right says **AI not ready**, and a banner says what to set. The **Check the video**
button stays disabled. Add `GOOGLE_API_KEY` to `.env` and press **Check again** in the banner; no restart is needed.

![The page without a key: the AI not ready banner](walkthrough/09-not-ready.png)

## 3. The home page

With a key, the pill turns green and says **AI ready**. On the left you choose a video; on the right are your recent
checks with their verdicts. Click a recent check to open it.

![Home page: check a video, recent checks](walkthrough/01-home.png)

## 4. Choose a video

Drop a video on the box or press **Choose video**. Any of MP4, MOV, WebM, MKV, M4V or AVI works, from 1 second to
5 minutes and up to 300 MB. A preview lets you make sure it is the right file. Then press **Check the video**.

![A video chosen, with its preview](walkthrough/02-chosen.png)

## 5. Watch it being checked

The page opens the check and follows its stages:

1. Reading the video.
2. Preparing the smaller copy that Gemini watches.
3. Taking six still frames.
4. The four looks at the video, counted as they finish.
5. Scoring.

A 20-second clip takes about 20 seconds. You can leave the page: the check keeps running, and its result appears under
**Recent checks**.

![The stages of a running check](walkthrough/03-checking.png)

## 6. The verdict

The coloured box at the top gives the verdict, the reasons behind it and the score. The score is the average AI
likelihood over the four looks, on a scale from natural to AI-generated.

For the Veo 3 clip, all four looks said AI-generated, and all nine checks had two or more looks agreeing on signs of
AI. The result is **Likely AI-generated** at 76/100.

Below the box:

- **On the left:** the video, and the six still frames the AI studied. Click a frame to play from that moment.
- **On the right:** the nine checks.

![Verdict for the AI-generated clip](walkthrough/04-verdict-ai.png)

## 7. Follow the evidence

Each check shows how many looks saw signs of AI and how many found it natural. The time chips are the moments behind
the finding. Click one and the video jumps there and plays.

Open **What the looks saw** to read each look's own observation. Here, three video looks saw the fingers warp into the
stone at 0:13–0:16, and the still-frames look flagged frame 1.

![A check opened: each look's observation and time](walkthrough/05-evidence.png)

## 8. What each look said, and what the file says

**What each look said** lists each look's verdict, likelihood and two-sentence summary.

**What the file says** shows what was read from the file itself, without AI:

- Generator names in its metadata, or Content Credentials that declare AI. Either would decide the verdict at once.
- Context notes, which are never counted.

**Technical details** gives the model, the video's format, the frame rate the AI watched at, the tokens used, the time
taken and the prompt versions.

![Look summaries, the file's signals and technical details](walkthrough/06-looks-and-file.png)

## 9. A real person

The Navy training clip shows a real instructor. All four looks said real, every check looked natural, and the score was
22. The verdict is **No signs of AI found**.

The page adds a reminder: no signs of AI does not prove a video is real, because good generators leave few visible
traces.

![Verdict for the real clip](walkthrough/07-verdict-real.png)

## 10. A short Sora clip

This 10-second portrait clip was made with Sora. All four looks said AI-generated, at 76/100.

The looks pointed at a man sprouting drone rotors and flying off at 0:04–0:08, and noticed the Sora watermark.
**Eyes and blinking** stayed unclear because no look could see the eyes well enough. **Lighting and shadows** looked
natural.

![Verdict for the Sora clip](walkthrough/08-verdict-sora.png)

## 11. On a phone

The page works at phone width: the verdict first, then the video, the frames and the checks below each other.

![The result on a narrow screen](walkthrough/10-phone.png)

## 12. Check again, delete, or use the terminal

- **Check again** runs the same video through the pipeline again. The looks are separate opinions, so the scores can
  move a little; the AI clip scored 79, 76 and 76 in three runs.
- **Delete** asks you to press it a second time, then removes the check and all its files.
- The same check works in the terminal:

  ```bash
  uv run realorai check data/samples/sora-bodycam.mp4 --out report/
  ```

  It prints the stages, the verdict and the checks, and writes `report/result.json` and `report/report.md`.

How the verdict is worked out, step by step, is in the README:
[How the AI pipeline works](../README.md#how-the-ai-pipeline-works).
