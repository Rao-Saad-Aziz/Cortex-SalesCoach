import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, clock, Config, criteria, go, labels, msg, Row } from "./data";
import { Review } from "./review";
import "./style.css";

function Login({
  done,
  manager = false,
  initialCreate = false,
}: {
  done: () => void;
  manager?: boolean;
  initialCreate?: boolean;
}) {
  const [create, setCreate] = useState(initialCreate);
  const [busy, setBusy] = useState(false);
  const title = create ? "Create rep account" : "Sign in";
  const [error, setError] = useState("");
  return (
    <section className="narrow">
      <div className="eyebrow">Workspace access</div>
      <h1>{title}</h1>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          const name = String(data.get("name")).trim();
          const password = String(data.get("password"));
          if (!name) return setError("Enter a username.");
          if (create && password !== data.get("confirm"))
            return setError("Passwords do not match.");
          setError("");
          setBusy(true);
          try {
            await api(create ? "register" : "login", { name, password });
            done();
          } catch (x) {
            setError(msg(x));
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Username
          <input name="name" required autoComplete="username" />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            required
            minLength={create ? 10 : undefined}
            maxLength={512}
            autoComplete={create ? "new-password" : "current-password"}
          />
        </label>
        {create && (
          <>
            <small>Use at least 10 characters for the rep password.</small>
            <label>
              Confirm password
              <input
                name="confirm"
                type="password"
                required
                autoComplete="new-password"
              />
            </label>
          </>
        )}
        <button disabled={busy} className="primary">
          {busy ? "Please wait…" : title}
        </button>
        {error && <p role="alert">{error}</p>}
      </form>
      {manager ? (
        <p>
          <a href="#team">Back to team review</a>
        </p>
      ) : (
        <>
          <p>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setError("");
                setCreate(!create);
              }}
            >
              {create ? "Back to sign in" : "Create rep account"}
            </button>
          </p>
          <a href="#call/demo">Explore the sample call ↗</a>
        </>
      )}
    </section>
  );
}

function Upload({ cfg }: { cfg: Config }) {
  const [file, setFile] = useState<File | null>(null),
    [url, setUrl] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!file) {
      setUrl("");
      return;
    }
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  function choose(f?: File) {
    if (!f) return;
    if (f.size > cfg.max_mb * 1e6) {
      setError("File exceeds the upload limit.");
      return;
    }
    setError("");
    setFile(f);
  }
  return (
    <section className="narrow">
      <div className="eyebrow">Call library</div>
      <h1>Upload a call</h1>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (!file) {
            setError("Choose a recording.");
            return;
          }
          const d = new FormData(e.currentTarget);
          d.set("recording", file);
          setBusy(true);
          try {
            const v = await api<{ id: string }>("calls", d);
            go("call/" + v.id);
          } catch (x) {
            setError(msg(x));
            setBusy(false);
          }
        }}
      >
        <div
          className="drop"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            choose(e.dataTransfer.files[0]);
          }}
        >
          <label>
            {file ? file.name : "Drop a recording or choose a file"}
            <input
              type="file"
              accept=".wav,.mp3,.flac,.ogg,.m4a,.mp4,.webm,.aac"
              onChange={(e) => choose(e.target.files?.[0])}
            />
          </label>
          <small>
            WAV, MP3, FLAC, OGG, M4A, MP4, WebM or AAC · {cfg.max_mb} MB ·{" "}
            {cfg.max_minutes} minutes
          </small>
        </div>
        {url && <audio src={url} controls />}
        <label>
          Call title
          <input
            name="title"
            required
            maxLength={160}
            placeholder="Northline purchasing pilot"
          />
        </label>
        <label>
          Sales rep
          <select name="rep" required>
            {cfg.reps.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </label>
        <label>
          Speaker layout
          <select name="mapping">
            <option value="mixed">
              Mixed or mono · identify speakers after transcription
            </option>
            <option value="left">Separate channels · rep on left</option>
            <option value="right">Separate channels · rep on right</option>
          </select>
        </label>
        <p>
          {" "}{cfg.hosted ? "Groq Whisper receives the audio for transcription." : "Whisper transcribes locally."} The transcript is sent to {cfg.provider}{" "}
          for coaching.
        </p>
        <button className="primary" disabled={busy || !cfg.reps.length}>
          {busy ? "Uploading…" : "Upload and transcribe"}
        </button>
        {!cfg.reps.length && <a href="#new-rep">Create rep account</a>}
        {error && <p role="alert">{error}</p>}
      </form>
    </section>
  );
}
function Library({
  rep,
  start,
  end,
  real,
}: {
  rep: string;
  start: string;
  end: string;
  real: boolean;
}) {
  const [rows, setRows] = useState<Row[]>([]),
    [query, setQuery] = useState(""),
    [status, setStatus] = useState(""),
    [error, setError] = useState(""),
    [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let ok = true;
    const read = () =>
      api<Row[]>("calls")
        .then((r) => {
          if (ok) {
            setRows(r);
            setLoaded(true);
            setError("");
          }
        })
        .catch((x) => {
          if (ok) setError(msg(x));
        });
    read();
    const t = setInterval(read, 4000);
    return () => {
      ok = false;
      clearInterval(t);
    };
  }, []);
  const visible = rows.filter(
    (r) =>
      (!real || !r.demo) &&
      (!rep || rep === r.owner) &&
      (!start || (r.created || "").slice(0, 10) >= start) &&
      (!end || (r.created || "").slice(0, 10) <= end) &&
      (!status || r.status === status) &&
      (r.title + " " + r.owner).toLowerCase().includes(query.toLowerCase()),
  );
  return (
    <>
      <div className="eyebrow">Recordings</div>
      <div className="heading">
        <h1>{rep ? rep + "’s calls" : "Call library"}</h1>
        <a className="primary" href="#upload">
          Upload call
        </a>
      </div>
      {rep && <a href="#library">Clear team filters</a>}
      <div className="filters">
        <label>
          Search calls
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Call title or rep"
          />
        </label>
        <label>
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {Array.from(new Set(rows.map((r) => r.status))).map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      {!loaded && !error && <p>Loading calls…</p>}
      {visible.length ? (
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                {["Call", "Rep", "Date", "Duration", "Status", "Score"].map(
                  (t) => (
                    <th key={t}>{t}</th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.id}>
                  <td>
                    <a href={"#call/" + r.id}>{r.title}</a>
                    {r.demo && <small>Demo recording</small>}
                  </td>
                  <td>{r.owner}</td>
                  <td>{r.created?.slice(0, 10) || "Sample"}</td>
                  <td>{clock(r.duration)}</td>
                  <td>{r.status}</td>
                  <td>{r.score ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        loaded && <p>No calls match these filters.</p>
      )}
    </>
  );
}
type TeamRow = {
  rep: string;
  calls: number;
  eligible: number;
  score: number | null;
  rubric: Record<string, number | null>;
};
function Team() {
  const [rows, setRows] = useState<TeamRow[]>([]),
    [start, setStart] = useState(""),
    [end, setEnd] = useState(""),
    [sort, setSort] = useState("rep"),
    [asc, setAsc] = useState(true),
    [error, setError] = useState("");
  useEffect(() => {
    let ok = true;
    api<TeamRow[]>("team?" + new URLSearchParams({ start, end }))
      .then((r) => {
        if (ok) {
          setRows(r);
          setError("");
        }
      })
      .catch((x) => {
        if (ok) setError(msg(x));
      });
    return () => {
      ok = false;
    };
  }, [start, end]);
  const value = (r: TeamRow, k: string) =>
    k === "rep"
      ? r.rep
      : k === "calls"
        ? r.calls
        : k === "eligible"
          ? r.eligible
          : k === "score"
            ? r.score
            : r.rubric[k];
  const sorted = [...rows].sort((a, b) => {
    let x = value(a, sort),
      y = value(b, sort);
    if (x == null) return y == null ? 0 : 1;
    if (y == null) return -1;
    return (
      (typeof x === "string" ? x.localeCompare(String(y)) : x - Number(y)) *
      (asc ? 1 : -1)
    );
  });
  return (
    <>
      <div className="eyebrow">Manager workspace</div>
      <div className="heading">
        <h1>Team review</h1>
        <a className="primary" href="#new-rep">
          Create rep account
        </a>
      </div>
      <div className="filters">
        <label>
          From
          <input
            type="date"
            value={start}
            max={end || undefined}
            onChange={(e) => setStart(e.target.value)}
          />
        </label>
        <label>
          Through
          <input
            type="date"
            min={start || undefined}
            value={end}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
      </div>
      <p>
        Average scores use fully scored calls. Individual criteria use available
        ratings. Demo calls are excluded.
      </p>
      {error && <p role="alert">{error}</p>}
      <div className="tablewrap">
        <table>
          <thead>
            <tr>
              {["rep", "calls", "eligible", "score", ...criteria].map((k) => (
                <th key={k}>
                  <button
                    onClick={() => {
                      setAsc(k === sort ? !asc : true);
                      setSort(k);
                    }}
                  >
                    {labels[k] || k} {k === sort ? (asc ? "↑" : "↓") : ""}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.rep}>
                <td>
                  <a
                    href={
                      "#library?" +
                      new URLSearchParams({ rep: r.rep, start, end, real: "1" })
                    }
                  >
                    {r.rep}
                  </a>
                </td>
                {["calls", "eligible", "score", ...criteria].map((k) => (
                  <td key={k}>{value(r, k) ?? "—"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!rows.length && <p>No reps in this team yet.</p>}
    </>
  );
}
function App() {
  const [route, setRoute] = useState(location.hash.slice(1) || "call/demo"),
    [cfg, setCfg] = useState<Config | null>(null),
    [error, setError] = useState(""),
    [version, setVersion] = useState(0);
  useEffect(() => {
    const change = () => {
      setRoute(location.hash.slice(1) || "call/demo");
      window.scrollTo(0, 0);
    };
    addEventListener("hashchange", change);
    return () => removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    api<Config>("config")
      .then(setCfg)
      .catch((x) => setError(msg(x)));
  }, [version]);
  const [path, search] = route.split("?"),
    q = new URLSearchParams(search);
  return (
    <>
      <header>
        <a className="brand" href="/home" aria-label="Cortex SalesCoach home and guide">
          <span className="mark" aria-hidden="true">
            ≋
          </span>{" "}
          Cortex <strong>SalesCoach</strong>
        </a>
        <nav aria-label="Main navigation">
          <a
            aria-current={path === "library" ? "page" : undefined}
            href="#library"
          >
            Call library
          </a>
          {cfg?.user?.role === "manager" && <a href="#team">Team review</a>}
        </nav>
        <div className="account">
          {cfg?.user ? (
            <button
              onClick={async () => {
                try {
                  await api("logout", {});
                  setCfg(null);
                  setVersion(version + 1);
                  go("call/demo");
                } catch (x) {
                  setError(msg(x));
                }
              }}
            >
              {cfg.user.name} · Sign out
            </button>
          ) : (
            <a href="#login">Sign in ↗</a>
          )}
        </div>
      </header>
      <main>
        {error && <p role="alert">{error}</p>}
        {cfg ? (
          path === "library" ? (
            <Library
              rep={q.get("rep") || ""}
              start={q.get("start") || ""}
              end={q.get("end") || ""}
              real={q.has("real")}
            />
          ) : path.startsWith("call/") ? (
            <Review key={path} id={path.slice(5)} cfg={cfg} />
          ) : path === "upload" && cfg.user ? (
            <Upload cfg={cfg} />
          ) : path === "new-rep" && cfg.user?.role === "manager" ? (
            <Login
              key="new-rep"
              manager
              initialCreate
              done={() => {
                setVersion(version + 1);
                go("team");
              }}
            />
          ) : path === "team" && cfg.user?.role === "manager" ? (
            <Team />
          ) : (
            <Login
              done={() => {
                setVersion(version + 1);
                go(path === "upload" ? "upload" : "library");
              }}
            />
          )
        ) : (
          <p>Opening studio…</p>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
