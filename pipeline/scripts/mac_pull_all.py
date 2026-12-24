#!/usr/bin/env python3
"""Resumable pull of @tiabtc metadata + subtitles on macOS (stdlib + yt-dlp).

Usage: python3 mac_pull_all.py [--limit N]
Reads  ~/tiabtc_pull/todo_videos.json
Writes ~/tiabtc_pull/data/<video_id>/<video_id>_meta.json + subtitle files + <video_id>.done
       ~/tiabtc_pull/failed.jsonl, ~/tiabtc_pull/pull.log
       ~/tiabtc_pull/tiabtc_2y_raw.tar.gz
"""
import json, os, sys, time, random, shutil, subprocess, tarfile, glob, datetime

BASE = os.path.expanduser("~/tiabtc_pull")
DATA = os.path.join(BASE, "data")
TODO = os.path.join(BASE, "todo_videos.json")
FAILED = os.path.join(BASE, "failed.jsonl")
LOG = os.path.join(BASE, "pull.log")
ARCHIVE = os.path.join(BASE, "tiabtc_2y_raw.tar.gz")
SUB_LANGS = "zh-Hant,zh-Hans,zh-TW,zh-HK,zh,en"
# default clients hit YouTube's "Sign in to confirm you're not a bot" on this network;
# web_embedded still returns metadata + subtitles (but no second-precision timestamp).
PLAYER_CLIENT = os.environ.get("YT_PLAYER_CLIENT", "web_embedded")
CHANNEL_ID = "UCy2h-yNK9OF1kXDtT3AlF3Q"
RSS = {}
META_KEYS = ["id", "title", "timestamp", "release_timestamp", "upload_date", "release_date",
             "duration", "view_count", "live_status", "was_live", "availability", "language",
             "channel", "channel_id", "webpage_url", "epoch"]

os.makedirs(DATA, exist_ok=True)


def log(msg):
    line = "[%s] %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def find_ytdlp():
    cands = [shutil.which("yt-dlp")] + [os.path.expanduser(p) for p in
             ("/opt/homebrew/bin/yt-dlp", "/usr/local/bin/yt-dlp", "~/.local/bin/yt-dlp")]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return [c]
    log("yt-dlp not found, trying to install...")
    installers = []
    if shutil.which("brew") or os.path.exists("/opt/homebrew/bin/brew"):
        brew = shutil.which("brew") or "/opt/homebrew/bin/brew"
        installers.append([brew, "install", "yt-dlp"])
    installers.append([sys.executable, "-m", "pip", "install", "--user", "-U", "yt-dlp"])
    if shutil.which("uv"):
        installers.append(["uv", "tool", "install", "yt-dlp"])
    for cmd in installers:
        try:
            log("running: " + " ".join(cmd))
            subprocess.run(cmd, timeout=600)
        except Exception as e:
            log("install failed: %r" % e)
        for c in cands[1:] + [shutil.which("yt-dlp")]:
            if c and os.path.isfile(c) and os.access(c, os.X_OK):
                return [c]
        try:
            subprocess.run([sys.executable, "-m", "yt_dlp", "--version"], check=True,
                           capture_output=True, timeout=60)
            return [sys.executable, "-m", "yt_dlp"]
        except Exception:
            pass
    return None


def is_blocked(err):
    e = err.lower()
    return ("sign in to confirm" in e or "not a bot" in e or "429" in e or
            "too many requests" in e or "http error 5" in e or "timed out" in e or
            "connection" in e or "temporary failure" in e)


def subs_of(vdir, vid):
    return [p for p in glob.glob(os.path.join(vdir, vid + "*"))
            if p.endswith((".json3", ".vtt", ".srv3", ".ttml", ".srt"))]


def pull_one(yt, vid):
    vdir = os.path.join(DATA, vid)
    os.makedirs(vdir, exist_ok=True)
    info_path = os.path.join(vdir, vid + ".info.json")
    # clean stale partials
    for p in subs_of(vdir, vid) + glob.glob(os.path.join(vdir, "*.part")):
        os.remove(p)
    cmd = yt + ["--skip-download", "--write-subs", "--write-auto-subs",
                "--sub-langs", SUB_LANGS, "--sub-format", "json3/vtt/best",
                "--write-info-json", "--no-playlist", "--no-progress", "--no-warnings",
                "--socket-timeout", "30", "--retries", "3",
                "--extractor-args", "youtube:player_client=" + PLAYER_CLIENT,
                "-o", os.path.join(vdir, "%(id)s.%(ext)s"),
                "https://www.youtube.com/watch?v=" + vid]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    err = (p.stderr or "") + (p.stdout or "")
    if not os.path.exists(info_path):
        return False, "no info json (rc=%s): %s" % (p.returncode, err.strip()[-600:]), err
    with open(info_path, encoding="utf-8") as f:
        info = json.load(f)
    meta = {k: info.get(k) for k in META_KEYS}
    meta["manual_subtitle_langs"] = sorted((info.get("subtitles") or {}).keys())
    ac = info.get("automatic_captions") or {}
    meta["auto_caption_langs"] = sorted(k for k in ac.keys() if k.split("-")[0] in ("zh", "en"))
    meta["auto_caption_langs_count"] = len(ac)
    subs = subs_of(vdir, vid)
    meta["downloaded_subtitles"] = sorted(os.path.basename(s) for s in subs)
    meta["yt_dlp_warnings"] = err.strip()[-600:] if p.returncode != 0 or "ERROR" in err else None
    meta["player_client"] = PLAYER_CLIENT
    ts = meta.get("timestamp") or meta.get("release_timestamp")
    if ts:
        meta["published_precision"] = "second"
        meta["published_source"] = "yt-dlp timestamp"
    elif vid in RSS:
        meta["published_precision"] = "second"
        meta["published_source"] = "channel RSS <published>"
        meta["rss_published"] = RSS[vid]
    else:
        meta["published_precision"] = "day" if meta.get("upload_date") else None
        meta["published_source"] = "yt-dlp upload_date (day only; %s client omits timestamp)" % PLAYER_CLIENT
    meta["fetched_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(os.path.join(vdir, vid + "_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.remove(info_path)
    # subtitle download errors (e.g. 429 on timedtext) -> treat as transient failure if no subs at all
    if not subs and (meta["manual_subtitle_langs"] or meta["auto_caption_langs"]):
        sub_err = [l for l in err.splitlines() if "subtitle" in l.lower() or "429" in l]
        if sub_err:
            return False, "subs expected but none downloaded: " + " | ".join(sub_err)[-600:], err
    with open(os.path.join(vdir, vid + ".done"), "w") as f:
        f.write(datetime.datetime.now(datetime.timezone.utc).isoformat())
    return True, "subs=%d ts=%s" % (len(subs), meta.get("timestamp") or meta.get("release_timestamp")), err


def fetch_rss():
    """Channel RSS (latest ~15 uploads) carries second-precision <published>."""
    import urllib.request, xml.etree.ElementTree as ET
    url = "https://www.youtube.com/feeds/videos.xml?channel_id=" + CHANNEL_ID
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        xml = urllib.request.urlopen(req, timeout=30).read()
        open(os.path.join(BASE, "channel_rss.xml"), "wb").write(xml)
        ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
        out = {}
        for e in ET.fromstring(xml).findall("a:entry", ns):
            out[e.find("yt:videoId", ns).text] = e.find("a:published", ns).text
        json.dump(out, open(os.path.join(BASE, "rss_published.json"), "w"), indent=1)
        log("RSS: %d entries with exact published time" % len(out))
        return out
    except Exception as e:
        log("RSS fetch failed: %r" % e)
        return {}


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    yt = find_ytdlp()
    if not yt:
        log("FATAL: yt-dlp unavailable and could not be installed")
        sys.exit(2)
    global RSS
    RSS = fetch_rss()
    ver = subprocess.run(yt + ["--version"], capture_output=True, text=True).stdout.strip()
    log("yt-dlp: %s (%s)" % (" ".join(yt), ver))
    with open(TODO, encoding="utf-8") as f:
        todo = json.load(f)
    if limit:
        todo = todo[:limit]
    total = len(todo)
    ok = fail = skip = 0
    t0 = time.time()
    consec_block = 0
    for i, item in enumerate(todo, 1):
        vid = item["video_id"]
        vdir = os.path.join(DATA, vid)
        if os.path.exists(os.path.join(vdir, vid + ".done")):
            skip += 1
            ok += 1
        else:
            success = False
            last_err = ""
            for attempt, backoff in enumerate([0, 15, 30, 60]):
                if backoff:
                    log("  retry %s in %ss (attempt %d): %s" % (vid, backoff, attempt + 1, last_err[-200:]))
                    time.sleep(backoff)
                try:
                    success, msg, raw = pull_one(yt, vid)
                except Exception as e:
                    success, msg, raw = False, "exception: %r" % e, repr(e)
                last_err = msg
                if success:
                    break
                if not is_blocked(raw + msg):
                    break  # permanent error (private/removed/etc.)
            if success:
                ok += 1
                consec_block = 0
                log("  [%d/%d] %s ok %s" % (i, total, vid, msg))
            else:
                fail += 1
                with open(FAILED, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"video_id": vid, "title": item.get("title"), "error": last_err,
                                        "at": datetime.datetime.now(datetime.timezone.utc).isoformat()},
                                       ensure_ascii=False) + "\n")
                log("  [%d/%d] %s FAIL %s" % (i, total, vid, last_err[-300:]))
                if is_blocked(last_err):
                    consec_block += 1
                    if consec_block >= 5:
                        log("5 consecutive blocked/rate-limited failures -> stopping early (rerun later to resume)")
                        break
                    time.sleep(60)
                else:
                    consec_block = 0
            time.sleep(random.uniform(1.2, 2.0))
        if i % 10 == 0 or i == total:
            log("[%d/%d] ok=%d fail=%d skip=%d elapsed=%ds" % (i, total, ok, fail, skip, time.time() - t0))
    with tarfile.open(ARCHIVE, "w:gz") as tar:
        tar.add(DATA, arcname="data")
        if os.path.exists(FAILED):
            tar.add(FAILED, arcname="failed.jsonl")
        for extra in ("rss_published.json", "channel_rss.xml"):
            if os.path.exists(os.path.join(BASE, extra)):
                tar.add(os.path.join(BASE, extra), arcname=extra)
        tar.add(LOG, arcname="pull.log")
    log("DONE ok=%d fail=%d skip=%d elapsed=%ds archive=%s (%.1f MB)" %
        (ok, fail, skip, time.time() - t0, ARCHIVE, os.path.getsize(ARCHIVE) / 1e6))


if __name__ == "__main__":
    main()
