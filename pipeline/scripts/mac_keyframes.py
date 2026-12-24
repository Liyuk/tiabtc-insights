#!/usr/bin/env python3
"""Resumable keyframe extractor for @tiabtc videos (runs on macOS).

Usage: python3 mac_keyframes.py frame_plan.json [--only ID,ID]
- frame_plan.json: {video_id: [sec, ...]}
- downloads video-only (<=1080p) with yt-dlp web_embedded client into ./kf_tmp/,
  extracts one JPEG per timestamp with ffmpeg, deletes the temp video it created,
  writes frames to ./keyframes/<video_id>/<sec>.jpg and a log ./keyframes_log.jsonl.
- resumable: a video whose planned frames all exist is skipped.
- never uses cookies.
"""
import json, os, sys, time, subprocess, random, shutil, glob

BASE = os.path.dirname(os.path.abspath(__file__))
YTDLP = "/opt/homebrew/bin/yt-dlp"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"
OUT = os.path.join(BASE, "keyframes")
TMP = os.path.join(BASE, "kf_tmp")
LOG = os.path.join(BASE, "keyframes_log.jsonl")

def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)

def main():
    plan = json.load(open(sys.argv[1]))
    only = None
    if "--only" in sys.argv:
        only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
    os.makedirs(OUT, exist_ok=True); os.makedirs(TMP, exist_ok=True)
    ids = [v for v in plan if (only is None or v in only)]
    for n, vid in enumerate(ids, 1):
        secs = sorted(set(int(s) for s in plan[vid]))
        vdir = os.path.join(OUT, vid); os.makedirs(vdir, exist_ok=True)
        missing = [s for s in secs if not (os.path.exists(os.path.join(vdir, f"{s}.jpg")) and os.path.getsize(os.path.join(vdir, f"{s}.jpg")) > 5000)]
        if not missing:
            log(f"[{n}/{len(ids)}] {vid} already done ({len(secs)} frames), skip"); continue
        t0 = time.time()
        rec = {"video_id": vid, "planned": len(secs)}
        # clean leftovers from a previous crashed run of THIS script only
        for f in glob.glob(os.path.join(TMP, f"kf_{vid}.*")):
            os.remove(f)
        cmd = [YTDLP, "--extractor-args", "youtube:player_client=web_embedded",
               "-f", "bv*[height<=1080]/b[height<=1080]", "--no-playlist",
               "--retries", "3", "--fragment-retries", "3",
               "-o", os.path.join(TMP, f"kf_{vid}.%(ext)s"),
               f"https://www.youtube.com/watch?v={vid}"]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        files = [f for f in glob.glob(os.path.join(TMP, f"kf_{vid}.*")) if not f.endswith(".part")]
        if p.returncode != 0 or not files:
            rec.update(status="download_failed", error=(p.stderr or p.stdout)[-800:])
            log(f"[{n}/{len(ids)}] {vid} DOWNLOAD FAILED: {rec['error'][-300:]}")
            open(LOG, "a").write(json.dumps(rec, ensure_ascii=False) + "\n")
            for f in glob.glob(os.path.join(TMP, f"kf_{vid}.*")): os.remove(f)
            time.sleep(20)
            continue
        vf = files[0]
        t1 = time.time()
        rec["video_bytes"] = os.path.getsize(vf)
        rec["download_sec"] = round(t1 - t0, 1)
        try:
            pr = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", vf], capture_output=True, text=True)
            info = json.loads(pr.stdout or "{}")
            st = (info.get("streams") or [{}])[0]
            rec["resolution"] = f"{st.get('width')}x{st.get('height')}"
            rec["format_id_note"] = os.path.splitext(vf)[1]
        except Exception as e:
            rec["resolution"] = None
        ok, fail = [], []
        for s in missing:
            dst = os.path.join(vdir, f"{s}.jpg")
            q = subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", str(s), "-i", vf, "-frames:v", "1", "-q:v", "2", dst], capture_output=True, text=True, timeout=120)
            if q.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) > 5000:
                ok.append(s)
            else:
                fail.append({"sec": s, "err": (q.stderr or "")[-200:]})
        os.remove(vf)  # only the temp video this script created
        frames = [f for f in glob.glob(os.path.join(vdir, "*.jpg"))]
        rec.update(status="ok" if not fail else "partial", extracted=len(ok), failed=fail,
                   frames_present=len(frames), frames_bytes=sum(os.path.getsize(f) for f in frames),
                   extract_sec=round(time.time() - t1, 1), total_sec=round(time.time() - t0, 1))
        open(LOG, "a").write(json.dumps(rec, ensure_ascii=False) + "\n")
        log(f"[{n}/{len(ids)}] {vid} {rec['status']} frames={len(frames)}/{len(secs)} res={rec.get('resolution')} video={rec['video_bytes']/1e6:.1f}MB dl={rec['download_sec']}s total={rec['total_sec']}s")
        time.sleep(random.uniform(2.0, 4.0))
    log("DONE")

if __name__ == "__main__":
    main()
