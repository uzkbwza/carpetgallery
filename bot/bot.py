#!/usr/bin/env python3
"""carpet gallery bsky bot.

picks a random room, captures a screenshot + 30s of footage from the game,
posts at the top of the hour: the footage, or just the screenshot when the room
is still and silent. replying "snapshot" to a footage post gets the screenshot back,
"snapshot clean" gets one without the gallery attendee.

  bot.py                 capture, wait for the hour, post
  bot.py --now           capture and post right away
  bot.py --dry-run       capture only, print the caption
  bot.py --coords X Y    use these coords instead of random ones
  bot.py --replies       answer "snapshot" / "snapshot clean" replies to the bot's posts
"""

import argparse
import fcntl
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME_DIR = Path(os.environ.get("CARPET_GAME_DIR", HERE / "game"))
GODOT = os.environ.get("CARPET_GODOT", str(HERE / "godot"))
RUNS_DIR = Path(os.environ.get("CARPET_RUNS_DIR", HERE / "runs"))
ENV_FILE = HERE / ".env"
# one-shot: a file holding "X Y" that the next scheduled post uses instead of random coords
NEXT_COORDS_FILE = HERE / "next_coords"
# snapshots for every post, kept so replies can be answered later
POSTS_DIR = HERE / "posts"
SESSION_FILE = HERE / "session.json"
HANDLED_FILE = HERE / "handled.json"
# every room posted so far, one "X Y" per line, so none repeats
POSTED_FILE = HERE / "posted_coords.txt"
# random coords: the typical size is 10 ** COORD_PEAK, and COORD_SPREAD sets how
# quickly bigger (and smaller) ones get rare. raise the spread for more far rooms
COORD_PEAK = 2.0
COORD_SPREAD = 0.35
MAX_REPLIES_PER_CHECK = 10

# room coords are Vector3i in the game, so 32 bit
COORD_MIN = -(2**31)
COORD_MAX = 2**31 - 1

FPS = 30
SCALE = 4
KEEP_RUNS = 5
CAPTURE_TIMEOUT = 900
VIDEO_SERVICE = "https://video.bsky.app"
# the first caption line links here: the web game, started in that room
ROOM_URL = "https://ivysly.com/games/carpet-gallery?room={x},{y}"


def log(*a):
    print(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def load_env():
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip("'\"")
    env.update({k: v for k, v in os.environ.items() if k.startswith("BSKY_")})
    return env


# ---------------------------------------------------------------- capture

def run(cmd, **kw):
    log("$", " ".join(str(c) for c in cmd))
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def capture(x, y, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    frames = out / "frames"
    frames.mkdir(exist_ok=True)

    cmd = [
        GODOT, "--path", GAME_DIR,
        "--write-movie", frames / "f.png", "--fixed-fps", FPS,
        "--", "--bot", x, y, out,
    ]
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24"] + cmd[:3] + ["--rendering-driver", "opengl3"] + cmd[3:]
    with open(out / "godot.log", "w") as lf:
        run(cmd, stdout=lf, stderr=subprocess.STDOUT, timeout=CAPTURE_TIMEOUT)

    meta = json.loads((out / "meta.json").read_text())

    # screenshots, upscaled with hard pixels
    for src, dst in (("room.png", "post.png"), ("room_clean.png", "clean.png")):
        scale = SCALE
        while True:
            run(["ffmpeg", "-v", "error", "-y", "-i", out / src,
                 "-vf", f"scale=iw*{scale}:ih*{scale}:flags=neighbor", out / dst])
            if (out / dst).stat().st_size < 950_000 or scale == 1:
                break
            scale -= 1

    start = meta["footage_start_frame"]
    secs = meta["footage_time"]

    # frames may be recorded at any integer multiple of the game size
    w, h = probe_size(frames / "f00000000.png")
    base_w, base_h = probe_size(out / "room.png")

    # no footage for rooms where nothing moves and nothing plays.
    # the player is boxed out, and the first few seconds are skipped (the room is still settling in)
    k = w / base_w
    bx, by = max(0, int((meta["player_x"] - 12) * k)), max(0, int((meta["player_y"] - 24) * k))
    r = subprocess.run(["ffmpeg", "-v", "error", "-framerate", str(FPS), "-start_number", str(start + 4 * FPS),
                        "-i", str(frames / "f%08d.png"), "-frames:v", str(int(secs * FPS) - 4 * FPS),
                        "-vf", f"drawbox=x={bx}:y={by}:w={int(24 * k)}:h={int(34 * k)}:color=black:t=fill",
                        "-f", "framemd5", "-"], check=True, capture_output=True, text=True)
    hashes = {line.split(",")[-1].strip() for line in r.stdout.splitlines() if line and not line.startswith("#")}
    meta["has_motion"] = len(hashes) > 1
    # footage only when something in the room animates (objects or people whose two
    # sprites differ) or there's music. has_motion (pixels changing) is just for the log
    meta["has_footage"] = meta["has_moving_objects"] or meta["has_music"]

    if meta["has_footage"]:
        vf = f"scale={base_w * SCALE}:{base_h * SCALE}:flags=neighbor" if (w, h) != (base_w * SCALE, base_h * SCALE) else "null"
        run(["ffmpeg", "-v", "error", "-y",
             "-framerate", FPS, "-start_number", start, "-i", frames / "f%08d.png",
             "-ss", f"{start / FPS:.4f}", "-i", frames / "f.wav",
             "-t", secs, "-vf", vf,
             "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-ac", "2",
             "-movflags", "+faststart", out / "footage.mp4"])
        meta["video_size"] = [base_w * SCALE, base_h * SCALE]
    shutil.rmtree(frames)

    meta["image_size"] = list(probe_size(out / "post.png"))
    return meta


def probe_size(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0", str(path)],
                       check=True, capture_output=True, text=True)
    w, h = r.stdout.strip().split(",")[:2]
    return int(w), int(h)


def caption(meta):
    icons = "".join(icon if meta[key] else "➖" for icon, key in (
        ("🔵", "has_objects"), ("🎵", "has_music"), ("💬", "has_dialogue"), ("🚪", "has_door")))
    lively = meta["num_people"] > 0 or meta["has_dialogue"]
    return "\n".join([
        f"[{meta['x']}, {meta['y']}]",
        icons,
        "energy: %0.1f" % (meta["amplitude"] ** 2 * 100),
        f"bodies: {meta['num_objects']}",
        f"company: {meta['num_people']}",
        "lively" if lively else "dormant",
        "portalic" if meta["has_door"] else "euclidean",
    ])


# ---------------------------------------------------------------- bsky

class ApiError(RuntimeError):
    def __init__(self, msg, status, body):
        super().__init__(msg)
        self.status = status
        self.body = body


def http(method, url, token=None, data=None, json_body=None, content_type=None, ok=(200,), timeout=120):
    headers = {"User-Agent": "carpet-gallery-bot"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if json_body is not None:
        data = json.dumps(json_body).encode()
        content_type = "application/json"
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, body = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read()
    try:
        parsed = json.loads(body) if body else {}
    except ValueError:
        parsed = {"raw": body[:500].decode("utf-8", "replace")}
    if status not in ok:
        raise ApiError(f"{method} {url.split('?')[0]} -> {status}: {parsed}", status, parsed)
    return parsed


class Bsky:
    """session is cached on disk and refreshed, so the bot rarely has to log in"""

    def __init__(self, env):
        self.handle = env["BSKY_HANDLE"]
        self.password = env["BSKY_APP_PASSWORD"]
        self.entry = env.get("BSKY_PDS", "https://bsky.social")
        self.s = None
        if SESSION_FILE.exists():
            try:
                s = json.loads(SESSION_FILE.read_text())
                if s.get("handle") == self.handle:
                    self.s = s
            except ValueError:
                pass
        if not self.s:
            self.login()

    did = property(lambda self: self.s["did"])
    pds = property(lambda self: self.s["pds"])

    def _save(self, r, pds=None):
        pds = pds or self.entry
        for svc in (r.get("didDoc") or {}).get("service", []):
            if svc.get("id", "").endswith("atproto_pds"):
                pds = svc["serviceEndpoint"].rstrip("/")
        self.s = {"handle": self.handle, "did": r["did"], "pds": pds,
                  "accessJwt": r["accessJwt"], "refreshJwt": r["refreshJwt"]}
        fd = os.open(SESSION_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.s, f)

    def login(self):
        self._save(http("POST", f"{self.entry}/xrpc/com.atproto.server.createSession",
                        json_body={"identifier": self.handle, "password": self.password}))

    def refresh(self):
        try:
            self._save(http("POST", f"{self.pds}/xrpc/com.atproto.server.refreshSession", self.s["refreshJwt"]), self.pds)
        except ApiError:
            self.login()

    def req(self, method, path, **kw):
        try:
            return http(method, self.pds + path, self.s["accessJwt"], **kw)
        except ApiError as e:
            if e.status != 401 and e.body.get("error") not in ("ExpiredToken", "InvalidToken", "AuthMissing"):
                raise
        self.refresh()
        return http(method, self.pds + path, self.s["accessJwt"], **kw)

    def upload_blob(self, data, mime):
        return self.req("POST", "/xrpc/com.atproto.repo.uploadBlob", data=data, content_type=mime, timeout=600)["blob"]

    def upload_video(self, path: Path):
        data = path.read_bytes()
        try:
            aud = "did:web:" + urllib.parse.urlparse(self.pds).hostname
            q = urllib.parse.urlencode({"aud": aud, "lxm": "com.atproto.repo.uploadBlob",
                                        "exp": int(time.time()) + 1800})
            svc_token = self.req("GET", f"/xrpc/com.atproto.server.getServiceAuth?{q}")["token"]
            q = urllib.parse.urlencode({"did": self.did, "name": f"{int(time.time())}.mp4"})
            r = http("POST", f"{VIDEO_SERVICE}/xrpc/app.bsky.video.uploadVideo?{q}", svc_token,
                     data=data, content_type="video/mp4", ok=(200, 409), timeout=600)
            job = r.get("jobStatus", r)
            deadline = time.time() + 600
            while not job.get("blob"):
                if job.get("state") == "JOB_STATE_FAILED":
                    raise RuntimeError(f"video job failed: {job}")
                if time.time() > deadline:
                    raise RuntimeError("video job timed out")
                time.sleep(3)
                q = urllib.parse.urlencode({"jobId": job["jobId"]})
                job = http("GET", f"{VIDEO_SERVICE}/xrpc/app.bsky.video.getJobStatus?{q}", svc_token)["jobStatus"]
            return job["blob"]
        except Exception as e:
            log("video service upload failed, uploading straight to the pds:", e)
            return self.upload_blob(data, "video/mp4")

    def post(self, text, embed=None, reply=None, facets=None):
        record = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "langs": ["en"],
        }
        if embed:
            record["embed"] = embed
        if facets:
            record["facets"] = facets
        if reply:
            record["reply"] = reply
        r = self.req("POST", "/xrpc/com.atproto.repo.createRecord",
                     json_body={"repo": self.did, "collection": "app.bsky.feed.post", "record": record})
        return {"uri": r["uri"], "cid": r["cid"]}

    def image_embed(self, path: Path, alt, size):
        return {
            "$type": "app.bsky.embed.images",
            "images": [{"alt": alt, "image": self.upload_blob(path.read_bytes(), "image/png"),
                        "aspectRatio": {"width": size[0], "height": size[1]}}],
        }


def alt_text(meta):
    return f"carpet at {meta['x']}, {meta['y']}"


def publish(out: Path, meta, text, env):
    bsky = Bsky(env)
    if meta["has_footage"]:
        vw, vh = meta["video_size"]
        embed = {
            "$type": "app.bsky.embed.video",
            "video": bsky.upload_video(out / "footage.mp4"),
            "alt": alt_text(meta),
            "aspectRatio": {"width": vw, "height": vh},
        }
    else:
        embed = bsky.image_embed(out / "post.png", alt_text(meta), meta["image_size"])
    first_line = text.split("\n")[0]
    link = [{
        "index": {"byteStart": 0, "byteEnd": len(first_line.encode())},
        "features": [{"$type": "app.bsky.richtext.facet#link", "uri": ROOM_URL.format(x=meta["x"], y=meta["y"])}],
    }]
    root = bsky.post(text, embed=embed, facets=link)
    log("posted", root["uri"])

    # keep the snapshots around for anyone who asks
    keep = POSTS_DIR / root["uri"].rsplit("/", 1)[1]
    keep.mkdir(parents=True, exist_ok=True)
    shutil.copy(out / "post.png", keep / "post.png")
    shutil.copy(out / "clean.png", keep / "clean.png")
    (keep / "meta.json").write_text(json.dumps({**meta, **root}))


def check_replies(env):
    """reply "snapshot" to a footage post for the screenshot, "snapshot clean" to any post for an empty one"""
    if not POSTS_DIR.is_dir():
        return
    bsky = Bsky(env)
    handled = json.loads(HANDLED_FILE.read_text()) if HANDLED_FILE.exists() else []
    mine = f"at://{bsky.did}/app.bsky.feed.post/"
    r = bsky.req("GET", "/xrpc/app.bsky.notification.listNotifications?reasons=reply&limit=50")
    answered = 0
    for n in reversed(r.get("notifications", [])):
        if n.get("reason") != "reply" or n["uri"] in handled:
            continue
        record = n.get("record") or {}
        ref = record.get("reply") or {}
        parent = (ref.get("parent") or {}).get("uri", "")
        cmd = " ".join(record.get("text", "").lower().split()).strip(" .!")
        keep = POSTS_DIR / parent.rsplit("/", 1)[-1]
        if not parent.startswith(mine) or cmd not in ("snapshot", "snapshot clean") or not (keep / "meta.json").exists():
            continue
        meta = json.loads((keep / "meta.json").read_text())
        if cmd == "snapshot clean" or meta["has_footage"]:
            image = keep / ("clean.png" if cmd == "snapshot clean" else "post.png")
            size = probe_size(image)
            reply = bsky.post("", embed=bsky.image_embed(image, alt_text(meta), size),
                              reply={"root": ref["root"], "parent": {"uri": n["uri"], "cid": n["cid"]}})
            log("answered", n["uri"], "with", reply["uri"])
            answered += 1
        handled.append(n["uri"])
        HANDLED_FILE.write_text(json.dumps(handled[-5000:]))
        if answered >= MAX_REPLIES_PER_CHECK:
            break


def random_coords():
    """one smooth curve over how many digits a coordinate has: it peaks around
    the hundreds and thins out gradually all the way to the 32 bit limit"""
    rng = random.SystemRandom()
    posted = set(POSTED_FILE.read_text().splitlines()) if POSTED_FILE.exists() else set()
    top = math.log10(COORD_MAX)

    def coord():
        while True:
            digits = COORD_PEAK + COORD_SPREAD * math.tan(math.pi * (rng.random() - 0.5))
            if 0 <= digits <= top:
                return rng.choice((-1, 1)) * min(int(10 ** digits) - 1, COORD_MAX)

    while True:
        x, y = coord(), coord()
        if f"{x} {y}" not in posted:
            return x, y


def wait_for_the_hour():
    now = time.time()
    remaining = 3600 - (now % 3600)
    # if capture overran into the hour, just post
    if remaining > 20 * 60:
        return
    log(f"waiting {remaining:.0f}s for the hour")
    time.sleep(remaining)


def prune_runs():
    runs = sorted(p for p in RUNS_DIR.iterdir() if p.is_dir())
    for old in runs[:-KEEP_RUNS]:
        shutil.rmtree(old, ignore_errors=True)


def take_lock(name):
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    lock = open(RUNS_DIR / name, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return None
    return lock


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--coords", nargs=2, type=int, metavar=("X", "Y"))
    ap.add_argument("--replies", action="store_true")
    args = ap.parse_args()

    env = load_env()
    have_creds = env.get("BSKY_HANDLE") and env.get("BSKY_APP_PASSWORD")

    if args.replies:
        lock = take_lock(".replies.lock")
        if lock and have_creds:
            check_replies(env)
        return 0

    lock = take_lock(".lock")
    if not lock:
        log("another run is still going, skipping")
        return 1
    if not args.dry_run and not have_creds:
        log(f"no bsky credentials in {ENV_FILE}, skipping")
        return 1

    queued = not args.coords and not args.now and not args.dry_run and NEXT_COORDS_FILE.exists()
    if args.coords:
        x, y = args.coords
    elif queued:
        x, y = (int(v) for v in NEXT_COORDS_FILE.read_text().split()[:2])
    else:
        x, y = random_coords()

    out = RUNS_DIR / datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    meta = capture(x, y, out)
    text = caption(meta)
    (out / "caption.txt").write_text(text)
    log("captured", out,
        "moving objects" if meta["has_moving_objects"] else "no moving objects",
        "pixels move" if meta["has_motion"] else "pixels still",
        "footage" if meta["has_footage"] else "no footage")
    print(text, flush=True)

    if not args.dry_run:
        if not args.now:
            wait_for_the_hour()
        publish(out, meta, text, env)
        with open(POSTED_FILE, "a") as f:
            f.write(f"{x} {y}\n")
        if queued:
            NEXT_COORDS_FILE.unlink()
    prune_runs()
    return 0


if __name__ == "__main__":
    sys.exit(main())
