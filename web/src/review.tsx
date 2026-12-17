import { useEffect, useRef, useState } from "react";
import {
  active,
  api,
  Call,
  clock,
  Config,
  criteria,
  Finding,
  labels,
  msg,
  Role,
  Turn,
} from "./data";

function Editor({
  turn,
  call,
  refresh,
}: {
  turn: Turn;
  call: Call;
  refresh: () => void;
}) {
  const [role, setRole] = useState<Role>(turn.role),
    [split, setSplit] = useState(false),
    [second, setSecond] = useState<Role>("customer"),
    [time, setTime] = useState((turn.start + turn.end) / 2),
    [words, setWords] = useState(1),
    [error, setError] = useState("");
  const roles = ["rep", "customer", "unknown"].map((r) => (
    <option key={r}>{r}</option>
  ));
  return (
    <details>
      <summary>Edit speaker or split turn</summary>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api("calls/" + call.id + "/turns/" + turn.id, {
              revision: call.revision,
              role,
              second_role: second,
              ...(split ? { split_time: time, first_words: words } : {}),
            });
            refresh();
          } catch (x) {
            setError(msg(x));
          }
        }}
      >
        <label>
          Speaker
          <select
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            {roles}
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={split}
            onChange={(e) => setSplit(e.target.checked)}
          />{" "}
          Split into two turns
        </label>
        {split && (
          <>
            <label>
              Split at recording second
              <input
                type="number"
                step=".01"
                value={time}
                onChange={(e) => setTime(+e.target.value)}
              />
            </label>
            <label>
              End first turn after word
              <select value={words} onChange={(e) => setWords(+e.target.value)}>
                {turn.text
                  .split(/\s+/)
                  .slice(0, -1)
                  .map((s, i) => (
                    <option key={i} value={i + 1}>
                      {i + 1}. {s}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Second speaker
              <select
                value={second}
                onChange={(e) => setSecond(e.target.value as Role)}
              >
                {roles}
              </select>
            </label>
          </>
        )}
        <button>Save correction</button>
        {error && <p role="alert">{error}</p>}
      </form>
    </details>
  );
}

export function Review({ id, cfg }: { id: string; cfg: Config }) {
  const [call, setCall] = useState<Call | null>(null),
    [error, setError] = useState(""),
    [selected, setSelected] = useState(""),
    [now, setNow] = useState(0),
    [playing, setPlaying] = useState(false),
    [speed, setSpeed] = useState(1),
    [rev, setRev] = useState(0);
  const audio = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    let ok = true;
    let timer: ReturnType<typeof setTimeout>;
    const read = async () => {
      try {
        const c = await api<Call>("calls/" + id);
        if (ok) {
          setCall(c);
          setError("");
          if (active(c.status)) timer = setTimeout(read, 1500);
        }
      } catch (x) {
        if (ok) setError(msg(x));
      }
    };
    read();
    return () => {
      ok = false;
      clearTimeout(timer);
    };
  }, [id, rev]);
  if (!call) return <p role="status">{error || "Opening call…"}</p>;
  const c = call;
  function seek(t: Turn) {
    const a = audio.current;
    if (!a) return;
    a.currentTime = t.start;
    setNow(t.start);
    setSelected(t.id);
    document
      .getElementById("turn-" + t.id)
      ?.scrollIntoView({ block: "nearest" });
    a.play().catch(() => setError("Press play to hear this moment."));
  }
  function cite(f: Finding) {
    const t = c.turns.find((t) => t.id === f.evidence.turn);
    return (
      t &&
      c.status !== "Archived" && (
        <button
          className="cite"
          title={f.evidence.quote}
          aria-label={
            "Hear evidence at " + clock(t.start) + ": " + f.evidence.quote
          }
          onClick={() => seek(t)}
        >
          ↗ {clock(t.start)}
        </button>
      )
    );
  }
  const lane = (role: Role) => (
    <div className={"lane " + role} aria-hidden="true">
      {c.turns
        .filter((t) => t.role === role)
        .map((t) => (
          <i
            key={t.id}
            style={{
              left: (100 * t.start) / c.duration + "%",
              width: (100 * (t.end - t.start)) / c.duration + "%",
            }}
          />
        ))}
    </div>
  );
  return (
    <>
      <div className="eyebrow">
        <span className="dot" /> Call review{" "}
        {c.demo && <span className="sample">Demo recording</span>}
      </div>
      <h1>{c.title}</h1>
      <p className="sub">
        {c.owner} <b>·</b> {clock(c.duration)} recording{" "}
        {c.created && " · " + c.created.slice(0, 10)}
      </p>
      {c.status !== "Archived" && (
        <section className="deck" aria-label="Recording player">
          <div className="transport">
            <button
              className="play"
              aria-label={playing ? "Pause" : "Play"}
              onClick={() => {
                const a = audio.current;
                if (a) {
                  if (playing) a.pause();
                  else a.play().catch(() => setError("Audio unavailable."));
                }
              }}
            >
              {playing ? "Ⅱ" : "▶"}
            </button>
            <strong>Call recording</strong>
            <span className="timer">
              {clock(now)} / {clock(c.duration)}
            </span>
            <select
              aria-label="Playback speed"
              value={speed}
              onChange={(e) => {
                setSpeed(+e.target.value);
                if (audio.current) audio.current.playbackRate = +e.target.value;
              }}
            >
              {[0.75, 1, 1.25, 1.5, 2].map((v) => (
                <option value={v} key={v}>
                  {v}×
                </option>
              ))}
            </select>
          </div>
          <audio
            ref={audio}
            preload="metadata"
            src={"/api/calls/" + id + "/audio"}
            onTimeUpdate={(e) => setNow(e.currentTarget.currentTime)}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onError={() => setError("Recording playback is unavailable.")}
          />
          <div className="track">
            <div className="lanes">
              {lane("rep")}
              {lane("customer")}
              {c.turns.some((t) => t.role === "unknown") && lane("unknown")}
            </div>
            <i
              className="needle"
              style={{ left: (now / c.duration) * 100 + "%" }}
            />
            <input
              aria-label="Seek recording"
              type="range"
              min="0"
              max={c.duration}
              step=".1"
              value={now}
              onChange={(e) => {
                if (audio.current) audio.current.currentTime = +e.target.value;
                setNow(+e.target.value);
              }}
            />
          </div>
          <div className="legend">
            <span>━ Rep</span>
            <span>┄ Customer</span>
            {c.turns.some((t) => t.role === "unknown") && (
              <span>Unassigned</span>
            )}
          </div>
        </section>
      )}
      {error && <p role="alert">{error}</p>}
      {(c.error || active(c.status)) && (
        <div className="notice" role="status">
          {c.error || c.status + "…"}{" "}
          {c.error && (
            <button
              onClick={async () => {
                try {
                  await api("calls/" + id + "/retry", {});
                  setRev(rev + 1);
                } catch (x) {
                  setError(msg(x));
                }
              }}
            >
              Retry
            </button>
          )}
        </div>
      )}
      <button
        className="mobile-notes"
        onClick={() => document.getElementById("coaching-notes")?.focus()}
      >
        Jump to coaching notes ↓
      </button>
      <div className="spread">
        <article>
          <h2>Call brief</h2>
          <dl className="brief">
            {(["goal", "objection", "decision", "next_step"] as const).map(
              (k) => (
                <div key={k}>
                  <dt>{labels[k]}</dt>
                  <dd>
                    {c.report?.[k] ? (
                      <>
                        {c.report[k].text} {cite(c.report[k])}
                      </>
                    ) : c.status === "Archived" ? (
                      "Original summary has no turn citations"
                    ) : c.report ? (
                      k === "next_step" ? (
                        "No next step agreed"
                      ) : (
                        "Insufficient evidence"
                      )
                    ) : (
                      "Awaiting analysis"
                    )}
                  </dd>
                </div>
              ),
            )}
          </dl>
          <h2>
            Transcript <small>{c.turns.length} turns</small>
          </h2>
          {!c.turns.length && <p>Transcribed speech will appear here.</p>}
          {c.turns.map((t) => (
            <div
              id={"turn-" + t.id}
              key={t.id}
              className={"turn " + (selected === t.id ? "selected" : "")}
            >
              <button
                disabled={c.status === "Archived"}
                className="timestamp"
                onClick={() => seek(t)}
              >
                {clock(t.start)}
              </button>
              <div>
                <strong>
                  {t.role === "rep"
                    ? c.owner
                    : t.role === "customer"
                      ? "Customer"
                      : "Unassigned speaker"}
                </strong>
                <p>{t.text}</p>
                {!c.demo && c.status !== "Archived" && !active(c.status) && (
                  <Editor turn={t} call={c} refresh={() => setRev(rev + 1)} />
                )}
              </div>
            </div>
          ))}
        </article>
        <aside>
          <h2 id="coaching-notes" tabIndex={-1}>
            Coach’s notes
          </h2>
          {c.report?.coaching.length ? (
            c.report.coaching.map((f, i) => (
              <div className="note" key={i}>
                <blockquote>“{f.evidence.quote}”</blockquote>
                <p>{f.text}</p>
                {cite(f)}
              </div>
            ))
          ) : (
            <p>
              {c.turns.some((t) => t.role === "unknown")
                ? "Assign speakers in the transcript to unlock coaching."
                : "No validated coaching observations yet."}
            </p>
          )}
          <h2>
            Scorecard{" "}
            <small>{c.score === null ? "Partial" : c.score + " / 100"}</small>
          </h2>
          {criteria.map((k) => (
            <details className="rating" key={k}>
              <summary>
                {labels[k]} <strong>{c.report?.[k]?.points ?? "—"} / 4</strong>
              </summary>
              <p>{cfg.rubric[k]}</p>
              {c.report?.[k] ? (
                <p>
                  {c.report[k].text} {cite(c.report[k])}
                </p>
              ) : (
                <p>Insufficient evidence</p>
              )}
            </details>
          ))}
          <details>
            <summary>Scoring guide</summary>
            <p>{cfg.scale} An overall score requires all four ratings.</p>
          </details>
          <h2>Conversation balance</h2>
          {c.metrics ? (
            <>
              <div className="balance">
                <i style={{ width: c.metrics.rep_pct + "%" }} />
              </div>
              <p>
                Rep {c.metrics.rep_pct}% ({clock(c.metrics.rep)}) · Customer{" "}
                {Math.round((100 - c.metrics.rep_pct) * 10) / 10}% (
                {clock(c.metrics.customer)})
              </p>
              <p>
                Customer wording <strong>{c.metrics.sentiment}</strong>
              </p>
              <small>
                English text sentiment, averaged across customer turns. Silence
                is excluded from speaking time.
              </small>
            </>
          ) : (
            <p>Awaiting speaker review.</p>
          )}
        </aside>
      </div>
    </>
  );
}
