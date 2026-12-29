# Fieldmark Launch Film — Production Pipeline & Handoff

Lightweight source code, voice-driven composition scripts, subtitles, and editorial handoff notes for the Fieldmark demo film (**v6**, `2:53.30`).

Large binary assets (`Fieldmark.mp4`, raw `.wav` takes, browser screenshot dumps, music/SFX stems, and local TTS model weights) are intentionally kept out of Git so the repository stays lean.

## Final Master Specs (v6)

- **Format:** `1920×1080`, `30 fps`, H.264 (`bt709`), `+faststart`
- **Length:** `2:53.30` (`5199` frames)
- **Audio:** `48 kHz` stereo AAC (`224 kb/s`), mastered with `loudnorm` to **`-15.0 LUFS`**, **`-1.8 dBTP`**, `2.4 LU` LRA
- **Narration:** Local **Kokoro-82M v1.0** (`kokoro-onnx`, voice `am_michael`, `1.10×` speed) — no cloud TTS rate limits or voice-cloning dependencies
- **Subtitles:** [`Fieldmark.srt`](Fieldmark.srt) (34 cues, also muxed into the master as an optional `eng` `mov_text` track)

## Files in This Folder

| File | Purpose |
| --- | --- |
| [`synth_v6.py`](synth_v6.py) | Synthesizes all 34 narration clips locally with Kokoro-82M, trims dead silence, applies gentle high-pass + presence EQ, and outputs exact per-clip durations (`vo_v6/meta.json`). |
| [`build_v6.py`](build_v6.py) | Voice-driven timeline compiler. Computes frame-snapped scene boundaries from `vo_v6/meta.json`, generates the HyperFrames/GSAP HTML composition (`film/index.html`) with spotlight overlays and connector logos, mixes narration + ducked score + synced SFX into `mix.wav`, writes [`Fieldmark.srt`](Fieldmark.srt), and outputs sequential render spans (`vo_v6/spans.json`). |
| [`style.css`](style.css) | Visual theme (deep navy `#0f1f2e`, ocean `#124d70`, clay `#ac4027`, warm paper `#faf8f2`, typography, browser window framing, cards). |
| [`gpu.py`](gpu.py) / [`render_v6.py`](render_v6.py) | Playwright CDP frame capture piped directly into `h264_nvenc` with still-frame reuse and CPU/GPU thermal + free-memory guards. |
| [`Fieldmark.srt`](Fieldmark.srt) | Final phrase-timed English subtitle script (34 cues). |

## Narrative & Editorial Thought Process (v1 → v6)

1. **Cut the benchmark & internal jargon:** Removed the held-out 30-profile benchmark segment (visuals, narration, captions, and SFX) and replaced `"synthetic"` editorial labels with plain `"Demo"` / `"Separate example"` framing while keeping authentic UI captures untouched.
2. **Real-world HR opening instead of dev jargon:** Replaced `"Three. Fourteen. Three. test passes"` with an immediately relatable hiring dilemma: **“All three solved the OA · All three match the JD — Who gets the interview?”** over three identical `✓ Requirements met` cards, with a calm lead-in after the 7.03 s `viral-hook-launch` pinned-logo opener.
3. **Explain Fieldmark *before* the uncovering:** Moved the product overview and frontier architecture slide (**“Verify the craft. Not the claim.”** — Autonomous Agents, Cross-Platform Forensics, Jev Reasoning Engine) right after *“Before you guess, let’s rewind.”* so viewers understand what Fieldmark does and what platforms it connects with before seeing individual candidates.
4. **Honest connector showcase:** Displayed active demo connectors (**GitHub, Codeforces, Hugging Face, Work Sessions** — 100% candidate-consented) separately from the planned connector ecosystem (**GitLab, Kaggle, PyPI, LeetCode, AtCoder**) from `docs/01-source-research.md` and `docs/research-platforms.md`.
5. **Visual spotlights on real UI captures:** Added a dimmed-backdrop `focus(x, y, w, h, at, label)` highlight box across every dense product screen so the viewer’s eye locks straight onto the exact proof card, integrity check, rubric weight, or disclosure panel the narrator is describing.
6. **Intuitive uncovering & pull-request framing:** Rewrote Candidate C from vague `"3 tasks"` to **`Three pull requests?` / `Same commit pushed 3×, 1 min apart`** (matching the real UI record), explained Candidate A’s bug fix and Candidate B’s `10 min claimed vs 6 min actual` human-review escalation in plain language, and closed on **`Identical on paper. One clear hire, one for human review, and one red flag.`** before transitioning smoothly to GitHub OSINT, Codeforces rating trajectory, Jev role matching, bilingual English/Hindi signed proof cards, 1-byte tamper rejection, blind skill search, Summit-only identity reveal, 1-click revoke, and the closing payoff.
7. **Voice-driven timing:** Switching to local Kokoro-82M let `build_v6.py` derive every cut, scroll, pointer click, spotlight, music duck, and silence drop directly from measured speech durations — removing dead-air gaps and keeping audio/video aligned to the frame.

## Sanitized Product Verification Notes (Outside the Film)

- End-to-end validation was run in Chromium against isolated PostgreSQL using competition-mode demo inputs.
- Verified flows: candidate source consent, role rubric & Jev weighting, English/Hindi public verification card, local browser signature check, one-byte tamper rejection, blind skill search, recipient-specific identity disclosure (Summit Systems vs denied Orbit Works), access revocation, and human review routing (`34` focused tests passing).
- Automated browser signature verification measured `1.03 s` to signer limits and visible fields; this is an automated browser check, not a first-time human reviewer timing study.
- Active demo connectors and planned ecosystem connectors are reported separately; no unverified live connector support is claimed.

## Handoff & Reproduction Guide

To edit copy, timing, or visuals in a local working folder (e.g. `~/Videos/Fieldmark` containing `film/hook.mp4`, `film/shots/`, `music.wav`, `sfx/`, and `.kokoro_models/`):

1. **Edit narration / copy:** Update `CLIPS` in [`synth_v6.py`](synth_v6.py) and/or scene definitions in [`build_v6.py`](build_v6.py).
2. **Synthesize & compile timeline + audio:**
   ```bash
   OMP_NUM_THREADS=4 .kokoro_venv/bin/python synth_v6.py
   .kokoro_venv/bin/python build_v6.py
   ffmpeg -y -i mix.wav -af 'loudnorm=I=-15:TP=-1.8:LRA=8:print_format=summary' \
     -ar 48000 -c:a aac -b:a 224k soundtrack.m4a
   ```
3. **Preview spotlight coordinates before full render:** Seek `window.__timelines.main.seek(t, false)` in Playwright at key timestamps from `vo_v6/timeline.json` and visually inspect the frames.
4. **Render sequentially (one worker only — never run parallel Chromium/NVENC renders on a laptop):**
   Wrap each span from `vo_v6/spans.json` in a systemd user scope (e.g. `CPUQuota=350%`, `MemoryHigh=3200M`, `MemoryMax=4600M`, `nice -n 10 ionice -c 3`) calling `render_v6.py <a> <z>`. `gpu.py` enforces CPU `<= 81°C`, GPU `<= 79°C`, and `MemAvailable >= 3 GB` guards automatically.
5. **Assemble & verify:**
   Assert exact `nb_frames` per segment via `ffprobe`, concatenate `final_v6/*.mp4` with `-c:v copy`, mux `soundtrack.m4a` and `Fieldmark.srt` (`-c:s mov_text -disposition:s:0 0 -movflags +faststart`), and inspect a contact sheet + transition frames before delivery.
