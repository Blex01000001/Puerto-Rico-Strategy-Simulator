"""Runs one ML UI job in its own process (started by jobs.start; not meant to be run by hand).

    python3 ml/job_runner.py <job directory>

Job kinds:
  train_lgbm / train_mlp  train a model (train_lgbm.train / train_mlp.train); cancel = end the process
  dump                    Runner --dump-positions (training data); a finished dump is then compressed to .bin.gz (positions.compress)
  compress                compress finished raw dumps to .bin.gz (positions.compress): the raw file is removed after a verified copy exists
  match                   Runner match; the result is recorded in the model's .meta.json (modelmeta.add_match)
Runner jobs use the published Runner (publish/runner, or PR_RUNNER_DIR) and publish it first when the C# sources are
newer. Cancelling a Runner job sends it Ctrl+C (SIGINT; on Windows the process is ended), so a dump keeps the games
already done and a match writes a partial result.
"""
import glob
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import jobs  # noqa: E402
import positions  # noqa: E402

PROGRESS = re.compile(r"(\d+)/(\d+) games")


class Job:
    def __init__(self, job_dir):
        self.dir = job_dir
        self.path = os.path.join(job_dir, "job.json")
        with open(self.path, encoding="utf-8") as f:
            self.data = json.load(f)
        self.lock = threading.Lock()
        self.events = open(os.path.join(job_dir, "events.jsonl"), "a", encoding="utf-8")
        self.child = None          # Runner process, if any
        self.cancelling = False

    def update(self, **fields):
        with self.lock:
            self.data.update(fields)
            self.data["heartbeatEpoch"] = time.time()
            jobs._write_json(self.path, self.data)

    def event(self, ev):
        with self.lock:
            self.events.write(json.dumps({**ev, "t": round(time.time(), 2)}) + "\n")
            self.events.flush()

    def cancel_requested(self):
        return os.path.exists(os.path.join(self.dir, "cancel"))


class Cancelled(Exception):
    pass


def heartbeat(job, stop):
    """Keeps the heartbeat fresh and reacts to the cancel flag (same on Windows and Linux)."""
    while not stop.wait(jobs.HEARTBEAT_SECONDS):
        if job.cancel_requested() and not job.cancelling:
            job.cancelling = True
            print("cancel requested by the user", flush=True)
            if job.child is None:
                job.update(status="cancelled", finished=jobs.now())
                next_in_queue()
                os._exit(130)  # training: stop wherever it is; models are only written at the end
            stop_child(job.child)
        try:
            job.update()
        except OSError as e:
            # never let the heartbeat thread die: the job would show as interrupted while it keeps running
            print(f"heartbeat not written ({type(e).__name__}: {e}); retrying", flush=True)


def stop_child(proc):
    """Ctrl+C for the Runner so it writes what it has; ends it if it does not stop in time."""
    try:
        if os.name == "nt":
            proc.terminate()  # no shared console to deliver Ctrl+C to: partial output is lost on Windows
        else:
            proc.send_signal(signal.SIGINT)
    except OSError:
        return

    def kill_later():
        try:
            proc.wait(timeout=120)
        except subprocess.TimeoutExpired:
            proc.kill()
    threading.Thread(target=kill_later, daemon=True).start()


# ---------------------------------------------------------------- Runner

def runner_dir():
    return os.environ.get("PR_RUNNER_DIR") or os.path.join(jobs.ROOT, "publish", "runner")


def sources_newer_than(path):
    """True when a C# source of Engine/Runner (or the build settings) changed after `path` was written."""
    if not os.path.exists(path):
        return True
    built = os.path.getmtime(path)
    patterns = ["Engine/**/*.cs", "Engine/*.csproj", "Runner/**/*.cs", "Runner/*.csproj", "Directory.Build.props"]
    for pattern in patterns:
        for f in glob.glob(os.path.join(jobs.ROOT, pattern), recursive=True):
            if f"{os.sep}obj{os.sep}" in f or f"{os.sep}bin{os.sep}" in f:
                continue
            if os.path.getmtime(f) > built:
                return True
    return False


def ensure_runner(job):
    """Path of the published Runner.dll, publishing it first when it is missing or older than the sources."""
    out = runner_dir()
    dll = os.path.join(out, "Runner.dll")
    if sources_newer_than(dll):
        print(f"publishing Runner to {jobs.relpath(out)} (missing or older than the C# sources)...", flush=True)
        job.event({"stage": "publish"})
        cmd = ["dotnet", "publish", os.path.join(jobs.ROOT, "Runner"), "-c", "Release", "-o", out, "--nologo", "-v", "q"]
        try:
            r = subprocess.run(cmd, cwd=jobs.ROOT, capture_output=True, text=True)
        except FileNotFoundError:
            raise RuntimeError("找不到 dotnet 指令：產生資料與對戰需要 .NET 8 SDK") from None
        print(r.stdout[-3000:], r.stderr[-3000:], flush=True)
        if r.returncode != 0:
            raise RuntimeError(f"dotnet publish failed (exit {r.returncode})")
    return dll


def decode(raw):
    """Runner output is UTF-8 (it switches when redirected); an older published Runner may still use the console
    code page, so fall back to the locale encoding instead of producing garbage."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        import locale
        return raw.decode(locale.getpreferredencoding(False) or "utf-8", errors="replace")


def run_runner(job, args):
    """Runs the Runner, turning its 'n/total games' progress into events. Returns (exit code, output lines)."""
    dll = ensure_runner(job)
    cmd = ["dotnet", dll] + args
    print("> " + " ".join(cmd), flush=True)
    kwargs = {"cwd": jobs.ROOT, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    job.child = subprocess.Popen(cmd, **kwargs)
    lines, buf, last = [], b"", (None, 0.0)
    while True:
        chunk = job.child.stdout.read1(4096) if hasattr(job.child.stdout, "read1") else job.child.stdout.read(4096)
        if not chunk:
            break
        buf += chunk
        parts = re.split(rb"[\r\n]", buf)
        buf = parts.pop()
        for raw in parts:
            line = decode(raw).strip()
            if not line:
                continue
            m = PROGRESS.search(line)
            if m:
                done, total = int(m.group(1)), int(m.group(2))
                if done != last[0] and (time.time() - last[1] > 1 or done == total):
                    job.event({"stage": "games", "done": done, "total": total})
                    last = (done, time.time())
                continue  # progress lines go to events, not to the log
            print(line, flush=True)
            lines.append(line)
    if buf.strip():
        lines.append(decode(buf).strip())
        print(lines[-1], flush=True)
    code = job.child.wait()
    return code, lines


def run_dump(job, spec):
    args = ["--config", spec["config"], "--dump-positions", spec["out"], "--dump-rate", str(spec["rate"])]
    if spec.get("featureVersion"):  # without it the Runner uses the newest feature set
        args += ["--feature-version", str(spec["featureVersion"])]
    for key in ("games", "seed", "threads"):
        if spec.get(key) is not None:
            args += [f"--{key}", str(spec[key])]
    code, lines = run_runner(job, args)
    summary = next((l for l in reversed(lines) if " rows " in l), "")
    if job.cancelling and code != 0:  # Ctrl+C (130) on Linux, ended by terminate() (exit 1) on Windows: either way the user cancelled it
        raise Cancelled({"output": spec["out"], "summary": summary or "cancelled"})
    if code not in (0, 130) or (code == 130 and not job.cancelling):
        raise RuntimeError(f"Runner exit {code}")
    m = re.search(r"(\d+) games, (\d+) positions, (\d+) rows", summary)
    result = {"output": spec["out"], "summary": summary}
    if m:
        result.update(games=int(m.group(1)), positions=int(m.group(2)), rows=int(m.group(3)))
    if code == 130:
        raise Cancelled(result)
    if not os.environ.get("PR_NO_AUTO_COMPRESS"):
        try:   # a finished dump is stored compressed (about 4% of its size); a failure only keeps the raw file
            raw, packed = compress_one(job, spec["out"], 0, 1)
            result.update(rawBytes=raw, compressedBytes=packed)
        except Exception as e:  # noqa: BLE001 - the dump itself is fine
            print(f"could not compress the dump ({type(e).__name__}: {e}); the raw .bin is kept", flush=True)
    return result


def compress_one(job, rel_path, index, total):
    """Compresses one dump (path relative to the project root, or absolute), reporting progress as events. Returns (raw, compressed) bytes."""
    path = rel_path if os.path.isabs(rel_path) else os.path.join(jobs.ROOT, rel_path)
    last = [0.0]

    def progress(fraction):
        if time.time() - last[0] > 1 or fraction >= 1:
            job.event({"stage": "compress", "file": os.path.basename(path), "done": index, "total": total, "fraction": round((index + fraction) / total, 4)})
            last[0] = time.time()
    progress(0)
    return positions.compress(path, progress=progress)


def run_compress(job, spec):
    paths = list(spec["paths"])
    raw_total = packed_total = 0
    done = []
    for i, p in enumerate(paths):
        raw, packed = compress_one(job, p, i, len(paths))
        raw_total += raw
        packed_total += packed
        done.append(p)
        print(f"{p}: {raw / 1e6:,.0f} MB -> {packed / 1e6:,.1f} MB", flush=True)
    return {"paths": done, "rawBytes": raw_total, "compressedBytes": packed_total}


def run_match(job, spec):
    import modelmeta
    args = ["--config", spec["config"], "--out", spec["out"]]
    if spec.get("threads") is not None:
        args += ["--threads", str(spec["threads"])]
    code, lines = run_runner(job, args)
    if job.cancelling and code != 0:
        raise Cancelled({"output": spec["out"], "summary": "partial result (not recorded in the model)"})
    if code != 0:
        raise RuntimeError(f"Runner exit {code}")
    entry = modelmeta.add_match(spec["model"], spec["out"])
    print(f"recorded in {spec['model']}.meta.json: win share {entry['winShare']:.1%} ± {entry['winShareCi95']:.1%}", flush=True)
    return {"output": spec["out"], "match": entry, "summary": "\n".join(l for l in lines if "win share" in l)}


def run(job):
    spec = job.data["spec"]
    kind = job.data["kind"]
    if kind in ("train_lgbm", "train_mlp"):
        trainer = __import__("train_lgbm" if kind == "train_lgbm" else "train_mlp")
        meta = trainer.train(spec["data"], spec["out"], progress=job.event, log=lambda m: print(m, flush=True), **spec.get("options", {}))
        return {"model": spec["out"], "validation": meta["validation"]}
    if kind == "dump":
        return run_dump(job, spec)
    if kind == "match":
        return run_match(job, spec)
    if kind == "compress":
        return run_compress(job, spec)
    raise ValueError(f"unknown job kind {kind!r}")


def next_in_queue():
    """Hands over to the next waiting job (the queue continues whatever happened to this one)."""
    try:
        started = jobs.start_next()
        if started:
            print(f"next job in the queue started: {started}", flush=True)
    except Exception as e:  # noqa: BLE001 - never let the hand-over hide this job's own result
        print(f"could not start the next job in the queue: {e}", flush=True)


def utf8_output():
    """stdout/stderr go to the job's log file: always UTF-8, never fail on a character (Windows defaults to the locale
    code page, e.g. cp950, which cannot encode everything the Runner prints)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main():
    utf8_output()
    job = Job(sys.argv[1])
    stop = threading.Event()
    job.update(status="running", started=jobs.now(), startedEpoch=time.time(), pid=os.getpid())
    threading.Thread(target=heartbeat, args=(job, stop), daemon=True).start()
    try:
        result = run(job)
        stop.set()
        job.event({"stage": "done"})
        job.update(status="done", finished=jobs.now(), result=result)
        next_in_queue()
    except Cancelled as c:
        stop.set()
        job.update(status="cancelled", finished=jobs.now(), result=c.args[0])
        next_in_queue()
        sys.exit(130)
    except Exception as e:  # noqa: BLE001 - every failure must end up in job.json for the UI
        stop.set()
        traceback.print_exc()
        sys.stdout.flush()
        job.update(status="failed", finished=jobs.now(), error=f"{type(e).__name__}: {e}")
        next_in_queue()
        sys.exit(1)


if __name__ == "__main__":
    main()
