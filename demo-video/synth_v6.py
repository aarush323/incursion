import json, subprocess, wave
from pathlib import Path
import soundfile as sf
from kokoro_onnx import Kokoro

SR = 48000
VOICE = "am_michael"
SPEED = 1.10
OUT = Path("vo_v6")
OUT.mkdir(exist_ok=True)

# (id, group, spoken_text, srt_text, pause_after)
CLIPS = [
    ("h1", "hook", "This is Fieldmark.", "This is Fieldmark.", 0.0),

    # Smooth opening dilemma
    ("d1", "dilemma", "Three finalists. All three solved the online assessment and match your job description.", "Three finalists. All three solved the OA and match your JD.", 0.45),
    ("d2", "dilemma", "You have one interview slot left. Who gets the call?", "You have one interview slot left. Who gets the call?", 0.50),

    # Rewind -> Explain Fieldmark + Tech Stack + Connectors FIRST!
    ("r1", "rewind", "Before you guess, let's rewind.", "Before you guess, let's rewind.", 0.35),
    ("p1", "home", "Fieldmark is a proof-of-work hiring engine that verifies real engineering skill behind every résumé.", "Fieldmark is a proof-of-work hiring engine that verifies real engineering skill behind every résumé.", 0.42),
    ("p2", "tech", "It combines agentic code inspection, cross-platform OSINT, and our Jev decision model — connecting with GitHub, Code Forces, Hugging Face, and coding sessions.", "It combines agentic code inspection, cross-platform OSINT, and our Jev decision model — connecting with GitHub, Codeforces, Hugging Face, and coding sessions.", 0.45),
    ("p3", "sources", "And candidates stay in control. They choose exactly which accounts Fieldmark can inspect.", "And candidates stay in control. They choose exactly which accounts Fieldmark can inspect.", 0.42),

    # Smooth transition into the 3 finalists
    ("p4", "histories", "Now let's run those three identical finalists through Fieldmark.", "Now let's run those three identical finalists through Fieldmark.", 0.45),

    # Uncovering with exact visual spotlights
    ("a1", "candA", "Look at Candidate A. A test breaks, they track down the bug, edit the code, and rerun it.", "Look at Candidate A. A test breaks, they track down the bug, edit the code, and rerun it.", 0.25),
    ("a2", "candA", "It passes. Real debugging.", "It passes. Real debugging.", 0.45),

    ("b1", "candB", "Candidate B logged fourteen passes — but look right here: they claimed ten minutes of work when actual activity lasted six.", "Candidate B logged 14 passes — but look right here: they claimed 10 minutes of work when actual activity lasted 6.", 0.38),
    ("b2", "review", "Could there be an honest reason? Maybe. So Fieldmark never auto-rejects. It routes the case to a human reviewer.", "Could there be an honest reason? Maybe. So Fieldmark never auto-rejects — it routes the case to a human reviewer.", 0.45),

    ("c1", "candC_intro", "Candidate C looks like they shipped three separate pull requests. Look closer.", "Candidate C looks like they shipped three separate pull requests. Look closer.", 0.34),
    ("c2", "candC_flag", "It's the exact same commit pushed three times, one minute apart. Flagged.", "It's the exact same commit pushed three times, one minute apart. Flagged.", 0.45),

    ("s1", "summary3", "Identical on paper. One clear hire, one for human review, and one red flag.", "Identical on paper. One clear hire, one for human review, and one red flag.", 0.58),

    # Deep dive: GitHub OSINT + Codeforces + Unified Report + Jev
    ("g1", "gh_grid", "And it goes beyond take-homes. On GitHub, a thousand green squares looks impressive — but what actually changed?", "And it goes beyond take-homes. On GitHub, a thousand green squares looks impressive — but what actually changed?", 0.34),
    ("g2", "gh_osint", "Our agent spots untouched forks, tiny commit bursts, and self-merged pull requests.", "Our agent spots untouched forks, tiny commit bursts, and self-merged pull requests.", 0.36),
    ("cf1", "cf_graph", "On Code Forces, it tracks how ratings move across contests.", "On Codeforces, it tracks how ratings move across contests.", 0.32),
    ("cf2", "cf_jump", "A sudden jump isn't proof of cheating. It's a smart question for the interview.", "A sudden jump isn't proof of cheating. It's a smart question for the interview.", 0.48),

    ("j1", "report", "All your connected sources combine into one clear evidence report.", "All your connected sources combine into one clear evidence report.", 0.35),
    ("j2", "jev", "Paste your job description, and our Jev model maps verified work directly to the skills you need.", "Paste your job description, and our Jev model maps verified work directly to the skills you need.", 0.35),
    ("j3", "rolemap", "Every point traces back to real code. Fixed rules, zero black box.", "Every point traces back to real code. Fixed rules, zero black box.", 0.50),

    # Signed card + Hindi + Tamper test + Blind hiring
    ("t1", "card_lang", "Every candidate gets a signed proof card, in English or Hindi.", "Every candidate gets a signed proof card, in English or Hindi.", 0.32),
    ("t2", "card_sig", "Your browser verifies it in a second: who issued it, and that nothing changed.", "Your browser verifies it in a second: who issued it, and that nothing changed.", 0.34),
    ("t3", "tamper", "Change one byte.", "Change one byte.", 0.55),
    ("t4", "rejected", "Rejected.", "Rejected.", 0.68),
    ("t5", "proves", "The signature proves integrity. The linked evidence proves the work.", "The signature proves integrity. The linked evidence proves the work.", 0.48),

    ("v1", "search", "Search by skill, not pedigree. Name and college stay hidden.", "Search by skill, not pedigree. Name and college stay hidden.", 0.34),
    ("v2", "summit", "Candidates unlock identity only for the team they choose. Summit sees it. Nobody else.", "Candidates unlock identity only for the team they choose. Summit sees it. Nobody else.", 0.34),
    ("v3", "revoke", "And they revoke access in one click.", "And they revoke access in one click.", 0.85),

    # Smooth closing payoff
    ("e1", "end_pick", "So, who gets the interview?", "So, who gets the interview?", 0.45),
    ("e2", "end_pick", "Candidate A. I want to hear how they fixed that bug.", "Candidate A. I want to hear how they fixed that bug.", 0.52),
    ("e3", "end_priv", "And I still don't know where they went to college.", "And I still don't know where they went to college.", 0.58),
    ("e4", "end_brand", "Fieldmark. Let the work go first.", "Fieldmark. Let the work go first.", 0.0),
]

kokoro = Kokoro(".kokoro_models/kokoro-v1.0.onnx", ".kokoro_models/voices-v1.0.bin")

af = (
    "highpass=f=70,"
    "equalizer=f=2800:t=q:w=1.2:g=1.2,"
    "silenceremove=start_periods=1:start_threshold=-46dB:start_silence=0.020,"
    "areverse,silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.035,areverse"
)

meta = []
for cid, grp, spoken, srt_txt, pause in CLIPS:
    raw = OUT / f"{cid}_raw.wav"
    wav = OUT / f"{cid}.wav"
    samples, sr = kokoro.create(spoken, voice=VOICE, speed=SPEED, lang="en-us")
    sf.write(str(raw), samples, sr)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-threads", "2", "-i", str(raw), "-af", af, "-ar", str(SR), "-ac", "2", str(wav)],
        check=True,
    )
    with wave.open(str(wav)) as r:
        dur = r.getnframes() / r.getframerate()
    meta.append({"id": cid, "group": grp, "text": srt_txt, "dur": round(dur, 4), "pause": pause})
    print(f"{cid:4s} {grp:12s} {dur:5.2f}s (+{pause:.2f}s) | {srt_txt}", flush=True)

Path("vo_v6/meta.json").write_text(json.dumps(meta, indent=2))
total_post = sum(m["dur"] + m["pause"] for m in meta if m["group"] != "hook")
print(f"\nTotal post-hook speech+pauses: {total_post:.2f}s")
