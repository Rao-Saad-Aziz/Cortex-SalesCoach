"""Generate our original fictional call using the local CMU Flite SLT/RMS voices."""

import array
import json
import subprocess
import tempfile
import wave
from pathlib import Path
from analysis_engine import validate

assets = Path(__file__).parent / "assets"
lines = [
    (
        "rep",
        "Thanks for making time, Eli. What would make this conversation useful for you?",
    ),
    ("customer", "I want our buyers to spend less time chasing invoice approvals."),
    ("rep", "Where does the process slow down today?"),
    (
        "customer",
        "Around forty invoices get stuck every month. My worry is how much work a new system adds.",
    ),
    ("rep", "Could we start with one approval workflow and measure the time it saves?"),
    (
        "customer",
        "Yes. One workflow is manageable. Let's test it with the purchasing team.",
    ),
    ("rep", "I'll send the pilot outline by Friday. Can you confirm the team lead?"),
    ("customer", "Yes, I'll bring our purchasing lead to the pilot."),
]
turns = []
audio = array.array("h")
rate = 16000
for i, (role, text) in enumerate(lines):
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "speech.txt"
        p.write_text(text)
        voice = "slt" if role == "rep" else "rms"
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"flite=textfile={p}:voice={voice}",
                "-ar",
                str(rate),
                "-f",
                "s16le",
                "-",
            ]
        )
    samples = array.array("h")
    samples.frombytes(data)
    start = len(audio) / 2 / rate
    for s in samples:
        audio.extend((s, 0) if role == "rep" else (0, s))
    turns.append(
        dict(
            id=f"t{i + 1}", role=role, text=text, start=start, end=len(audio) / 2 / rate
        )
    )
    audio.extend([0] * int(rate * 0.45) * 2)
with wave.open(str(assets / "demo.wav"), "wb") as f:
    f.setparams((2, 2, rate, 0, "NONE", ""))
    f.writeframes(audio.tobytes())


def finding(i, text, quote, points=None):
    out = dict(text=text, evidence=dict(turn=f"t{i}", quote=quote))
    if points is not None:
        out["points"] = points
    return out


report = {
    "goal": finding(
        2,
        "Reduce time spent chasing invoice approvals.",
        "less time chasing invoice approvals",
    ),
    "objection": finding(
        4, "A rollout could add more work.", "how much work a new system adds"
    ),
    "decision": finding(
        6, "Pilot one purchasing workflow.", "Let's test it with the purchasing team."
    ),
    "next_step": finding(
        7,
        "Mara will send a pilot outline by Friday.",
        "I'll send the pilot outline by Friday.",
    ),
    "opening": finding(
        1,
        "Invited the buyer to set the agenda.",
        "What would make this conversation useful for you?",
        4,
    ),
    "discovery": finding(
        3,
        "Located the bottleneck. Its cost remains open.",
        "Where does the process slow down today?",
        3,
    ),
    "objections": finding(
        5,
        "Proposed a smaller trial in response to rollout concerns.",
        "start with one approval workflow",
        3,
    ),
    "next_steps": finding(
        7,
        "Named an owner, deliverable, and deadline.",
        "I'll send the pilot outline by Friday.",
        4,
    ),
    "coaching": [
        finding(
            4,
            "Quantify the delay. Ask how many hours the team spends on those forty invoices.",
            "Around forty invoices get stuck every month.",
        ),
        finding(
            5,
            "Agree on a success threshold. Ask how much time the pilot needs to save to justify a rollout.",
            "measure the time it saves?",
        ),
    ],
}
(assets / "demo.json").write_text(
    json.dumps(
        dict(
            id="demo",
            owner="Mara Ellis",
            title="Northline purchasing pilot",
            demo=True,
            created=None,
            status="Ready",
            revision=0,
            duration=len(audio) / 2 / rate,
            turns=turns,
            report=validate(json.dumps(report), turns),
            error=None,
        ),
        indent=2,
    )
)
