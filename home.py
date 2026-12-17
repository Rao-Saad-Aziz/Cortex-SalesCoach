"""Editable home / guide page.

Everything a visitor sees is in PAGE and CONTENT below. Edit the text, save,
and restart the API (the page is rendered from this file on each request).
The React studio stays at "/" — this page is served at "/home".
"""

HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
@font-face { font-family: Studio; src: url("/fonts/studio.ttf"); }
@font-face { font-family: Editorial; src: url("/fonts/editorial.ttf"); }
:root { --teal: #125b54; --line: #d5d6ca; --ink: #252b29; --paper: #f8f6f0; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink);
       font-family: Studio, system-ui, sans-serif; line-height: 1.55; }
a { color: var(--teal); text-underline-offset: 4px; }
.wrap { max-width: 940px; margin: 0 auto; padding: 0 24px 90px; }
header { display: flex; align-items: center; justify-content: space-between;
         gap: 24px; min-height: 74px; border-bottom: 1px solid var(--line);
         margin-bottom: 46px; }
.brand { font-size: 21px; text-decoration: none; letter-spacing: -0.02em; }
.brand strong { font-weight: 600; }
.mark { font-size: 26px; vertical-align: -2px; margin-right: 6px; }
nav { display: flex; gap: 24px; align-items: center; flex-wrap: wrap; }
h1, h2, h3, blockquote { font-family: Editorial, Georgia, serif; font-weight: 400; }
h1 { font-size: clamp(40px, 6vw, 72px); line-height: 1.06;
     letter-spacing: -0.045em; margin: 12px 0 14px; }
h2 { font-size: 32px; margin: 46px 0 12px; }
h3 { font-size: 21px; margin: 24px 0 6px; }
.eyebrow { font-size: 12px; letter-spacing: 0.16em; text-transform: uppercase;
           color: #605e4e; }
.lead { font-size: 19px; max-width: 660px; color: #3b4641; }
.actions { display: flex; gap: 12px; flex-wrap: wrap; margin: 28px 0 8px; }
.primary { background: var(--teal); color: #fff; padding: 11px 18px;
           border-radius: 4px; text-decoration: none; display: inline-block; }
.primary:hover { background: #214d40; color: #fff; }
.card { border: 1px solid var(--line); border-radius: 6px; padding: 20px 22px;
        background: #fffefa; margin: 12px 0; }
.steps { counter-reset: step; list-style: none; padding: 0; }
.steps li { position: relative; padding: 14px 0 14px 52px;
            border-bottom: 1px solid var(--line); }
.steps li::before { counter-increment: step; content: counter(step);
    position: absolute; left: 0; top: 14px; width: 30px; height: 30px;
    border: 1px solid var(--teal); border-radius: 50%; color: var(--teal);
    display: grid; place-items: center; font-size: 14px; }
table { width: 100%; border-collapse: collapse; margin-top: 14px; }
th, td { text-align: left; padding: 11px 8px; border-bottom: 1px solid var(--line); }
th { font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: #605e4e; }
.note { background: #eef0e5; border-left: 3px solid #759981;
        padding: 14px 18px; margin: 16px 0; }
small { color: #526058; }
footer { border-top: 1px solid var(--line); margin-top: 60px; padding-top: 18px;
         font-size: 13px; color: #526058; }
@media (max-width: 720px) { header { flex-direction: column; align-items: flex-start; } }
</style>
</head>
<body>
<div class="wrap">
<header>
  <a class="brand" href="/home"><span class="mark" aria-hidden="true">≋</span>
    Cortex <strong>SalesCoach</strong></a>
  <nav>
    <a href="/">Open studio</a>
    <a href="/#call/demo">Sample call</a>
    <a href="/#library">Call library</a>
  </nav>
</header>
__CONTENT__
<footer>Cortex SalesCoach · Audio-first sales review workspace.
  Edit this page in <code>home.py</code> and restart the API.</footer>
</div>
</body>
</html>
"""

TITLE = "Cortex SalesCoach — How it works"

CONTENT = """
<div class="eyebrow">Welcome</div>
<h1>Every coaching note,<br>next to the moment it came from.</h1>
<p class="lead">Cortex SalesCoach is an audio-first workspace for reviewing sales calls.
Open a finding in the scorecard and the recording jumps to the exact line that supports it —
so a manager can listen and judge the interpretation, not just read a summary.</p>
<div class="actions">
  <a class="primary" href="/">Open the studio →</a>
  <a class="primary" href="/#call/demo" style="background:transparent;color:var(--teal);border:1px solid var(--teal)">Explore the sample call</a>
</div>

<h2>What the software does</h2>
<div class="card">
  <h3>Transcribes and aligns</h3>
  <p>Uploaded calls are decoded to 16 kHz audio, transcribed with timestamped turns,
  and mapped to speaker roles. Mixed mono/stereo recordings and separate-channel
  stereo recordings are both supported.</p>
  <h3>Reviews with evidence</h3>
  <p>A language model produces a summary, identified objections, a four-part scorecard,
  coaching notes and next steps. Every statement must quote a literal line from a stored
  turn — the app validates citations before accepting a report.</p>
  <h3>Measures the conversation</h3>
  <p>Speaking time is shown as a ratio of rep to customer talk time, and customer wording
  is scored for sentiment. Both wait until speaker roles are known.</p>
  <h3>Supports team review</h3>
  <p>Managers can filter calls by date, sort by score or criterion, and drill into each
  rep's recordings. Sample data is excluded from team averages.</p>
</div>

<h2>How to use it</h2>
<ol class="steps">
  <li><strong>Sign in or create an account.</strong> The built-in manager is
      <code>admin</code> / <code>admin123</code> on a fresh install — set
      <code>ADMIN_PASSWORD</code> in <code>.env</code> before first launch on a shared
      installation. Choose <em>Create rep account</em> to join the team as a rep.</li>
  <li><strong>Start with the sample call.</strong> The Northline purchasing pilot is
      read-only and ships with the project. Click any timestamp or citation to seek the
      recording, change playback speed, and read the reviewed scorecard.</li>
  <li><strong>Upload a real call.</strong> In <em>Call library → Upload call</em>, add a
      title, choose a rep, and pick the speaker layout: <em>mixed</em> for ordinary mono
      or mixed stereo, <em>left</em>/<em>right</em> only when each channel holds one
      speaker. Defaults: 60 MB and 30 minutes.</li>
  <li><strong>Wait for processing.</strong> The job moves from Queued to Transcribing to
      Reviewing. You can close the tab and come back — the Call library shows the current
      status. A failed review keeps the transcript and offers Retry.</li>
  <li><strong>Correct the transcript if needed.</strong> Use <em>Edit speaker</em> or
      <em>Split turn</em> to label roles. Each edit invalidates the old review and queues a
      replacement automatically.</li>
  <li><strong>Read the review.</strong> Each criterion is rated 0–4 with a quoted citation.
      Click a citation to select the turn and start playback from that moment. The overall
      score appears only when all four criteria have valid ratings.</li>
  <li><strong>Review the team.</strong> Managers can open <em>Team review</em>, set a date
      range, sort by any heading, and select a rep to inspect the underlying calls.</li>
</ol>

<h2>How scoring works</h2>
<table>
  <thead><tr><th>Criterion</th><th>Weight</th><th>What it measures</th></tr></thead>
  <tbody>
    <tr><td>Opening</td><td>15%</td><td>Shared purpose and an invitation to the customer's agenda</td></tr>
    <tr><td>Discovery</td><td>35%</td><td>Exploration of goals, impact and constraints</td></tr>
    <tr><td>Objections</td><td>25%</td><td>How a stated concern was acknowledged and handled</td></tr>
    <tr><td>Next steps</td><td>25%</td><td>Agreement on action, owner and timing</td></tr>
  </tbody>
</table>
<p><small>0 = clear missed opportunity · 1 = attempted · 2 = partly effective ·
3 = effective · 4 = specific and confirmed. Null means there was not enough evidence
to rate the criterion.</small></p>

<div class="note"><strong>Before you upload real customer calls:</strong> transcription
requires PyTorch, the Whisper large-v3-turbo checkpoint (about 1.6 GB) and FFmpeg;
the review step requires a Groq or OpenRouter API key in <code>.env</code>. The interface
and review prompts are intended for English calls. Keep the database and audio directory
private and back them up together.</div>
"""


def render() -> str:
    """Return the guide page HTML. Edit CONTENT (or HTML) above to change it."""
    return HTML.replace("__TITLE__", TITLE).replace("__CONTENT__", CONTENT)
