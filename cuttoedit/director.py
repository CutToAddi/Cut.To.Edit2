"""Local composition projects and review tools for the MCP client."""

import copy
import json
import subprocess
import threading
import time
import uuid
from pathlib import Path

import cv2
import numpy as np

from cuttoedit import env, planstore
from cuttoedit import learned_style as ls
from cuttoedit.engine import composition as v


def resolve(server, name):
    p = server._resolve_file(
        name, server.VIDEO_EXT | server.IMAGE_EXT, "local reference"
    ).resolve()
    if p.suffix.lower() not in server.VIDEO_EXT | server.IMAGE_EXT or not p.is_file():
        raise ValueError("Select a local image or video")
    return p


def layout(server, reference_path, layout_reference=None, roles=None, duration=None, moving_panels=False):
    p = resolve(server, reference_path)
    video = p if p.suffix.lower() in server.VIDEO_EXT else None
    image = (
        resolve(server, layout_reference)
        if layout_reference
        else (None if video else p)
    )
    info = v.read_reference(image, video, v.detector(), roles, duration, moving_panels)
    return info, video, image


def identity(paths):
    return [[p.stat().st_size, p.stat().st_mtime_ns] for p in paths]


def paths_for(server, meta):
    paths = [server._guard(Path(name)) for name in meta["clips"]]
    if (
        meta.get("reference_identity")
        and identity([server._guard(Path(meta["reference"]))])
        != meta["reference_identity"]
    ):
        raise ValueError("Reference changed. Rebuild the composition.")
    if identity(paths) != meta["identity"]:
        raise ValueError("Source clips changed. Reanalyze the footage.")
    return paths


def sheet(server, frames, cols=4, width=192):
    frames = list(frames)
    if not frames:
        raise ValueError("No frames to show")
    tiles = []
    for frame, label in frames:
        height = round(width * 16 / 9)
        tile = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
        tile = cv2.copyMakeBorder(tile, 26, 0, 0, 0, cv2.BORDER_CONSTANT)
        cv2.putText(
            tile,
            label,
            (5, 18),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.43,
            (235, 235, 235),
            1,
            cv2.LINE_AA,
        )
        tiles.append(tile)
    cols = min(cols, len(tiles))
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    image = np.vstack(
        [np.hstack(tiles[i : i + cols]) for i in range(0, len(tiles), cols)]
    )
    return server.Image(
        data=cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes(),
        format="jpeg",
    )


def index(server, clips):
    if not clips or any(not c.strip() for c in clips):
        raise ValueError("Supply video files in order")
    paths = [resolve(server, c) for c in clips]
    if any(p.suffix.lower() not in server.VIDEO_EXT for p in paths):
        raise ValueError("Please supply video footage")
    model = v.detector()
    scans = [v.scan(p, model) for p in paths]
    pid = uuid.uuid4().hex[:8]
    d = env.PROJECTS / pid
    d.mkdir(parents=True)
    meta = dict(
        composition=True,
        clips=list(map(str, paths)),
        identity=identity(paths),
        source=str(paths[0]),
        duration=max(s["duration"] for s in scans),
    )
    (d / "meta.json").write_text(json.dumps(meta))
    (d / "footage.json").write_text(json.dumps(scans))
    (d / "words.json").write_text("[]")
    return pid, d, meta, scans


def project(server, pid):
    d, m = server._project(pid)
    if not m.get("composition"):
        raise ValueError("Choose an analyze_footage or multi-clip auto_edit project")
    return d, m, paths_for(server, m), ls.read(d / "footage.json")


def contact(server, paths, scans, page=0):
    if page < 0 or page * 6 >= len(scans):
        raise ValueError("Invalid footage page")
    frames = []
    for i in range(page * 6, min(len(scans), page * 6 + 6)):
        cap = cv2.VideoCapture(str(paths[i]))
        try:
            rows = scans[i]["frames"]
            for j in np.linspace(0, len(rows) - 1, 5, dtype=int):
                cap.set(1, rows[j]["i"])
                ok, im = cap.read()
                if ok:
                    frames.append((im, f"Clip {i}  {rows[j]['t']:.1f}s"))
        finally:
            cap.release()
    return sheet(server, frames, 5, 147)


def inspect(server, clips):
    pid, d, meta, scans = index(server, clips)
    summary = [
        dict(
            index=i,
            name=s["name"],
            duration=s["duration"],
            samples=len(s["frames"]),
            face_samples=sum(bool(r["face"]) for r in s["frames"]),
        )
        for i, s in enumerate(scans)
    ]
    return [
        json.dumps(
            dict(
                project_id=pid,
                clips=summary,
                next="Inspect the contact sheet for clothing, gestures, expression and relevance. Use select_best_shots with any preferred moments.",
            )
        ),
        contact(server, paths_for(server, meta), scans),
    ]


def set_pick(p, option, scans, widen=1):
    if p.get("pick") != option:
        p.pop("anchor", None)
        p.pop("anchor_track", None)
    p["pick"] = option
    p["keys"] = v.track(scans[option["clip"]], p, option, widen)
    p["widen"] = widen


def preference_path():
    return env.HOME / "composition_preferences.json"


def feedback(server, pid, rating, note):
    d, _, _, scans = project(server, pid)
    plan = planstore.load(d)
    if not plan or not 1 <= rating <= 10:
        raise ValueError("Choose a reviewed composition and rate it 1 to 10")
    path = preference_path()
    prefs = ls.read(path) if path.exists() else {}
    for p in plan["panels"]:
        m = p["pick"]
        key = p["role"]
        rows = prefs.setdefault(key, [])
        rows.append([m["movement"], m["sharpness"], rating])
        prefs[key] = rows[-100:]
    path.write_text(json.dumps(prefs))
    with (d / "feedback.jsonl").open("a") as f:
        f.write(
            json.dumps(dict(version=planstore.version(d), rating=rating, note=note))
            + "\n"
        )
    return json.dumps(
        dict(
            status="saved",
            scope="Local movement and sharpness preference by role for future compositions",
        )
    )


def choose(info, scans, choices):
    panels = copy.deepcopy(info["panels"])
    prefs = ls.read(preference_path()) if preference_path().exists() else {}
    picks, sets = v.rank(scans, panels, info["duration"], preferences=prefs)
    for p, m in zip(panels, picks):
        set_pick(p, m, scans)
    for c in choices or []:
        k, i = c["panel"], c["clip"]
        if not 0 <= k < len(panels) or not 0 <= i < len(scans):
            raise ValueError("Invalid panel or clip index")
        s = scans[i]
        best = next((o for o in sets[k] if o["clip"] == i), None)
        if "start" in c and "end" in c:
            if not 0 <= c["start"] < c["end"] <= s["duration"]:
                raise ValueError("Choose a time range within the clip")
            rows = [r for r in s["frames"] if c["start"] <= r["t"] < c["end"]]
            if len(rows) < 2:
                raise ValueError("Choose a longer moment")
            group = dict(s, frames=rows, duration=c["end"] - c["start"])
            opts = v.candidates(group, panels[k], group["duration"])
            if not opts:
                raise ValueError("Selected moment does not cover the required subject")
            best = dict(opts[0], clip=i)
        if not best:
            raise ValueError("No suitable moment for this role")
        panels[k]["locked"] = True
        set_pick(panels[k], best, scans)
    return dict(
        panels=panels, duration=info["duration"], layout_source=info["layout_source"]
    ), sets


def indices(total, panels):
    samples = set(np.linspace(0, total - 1, min(31, total), dtype=int).tolist())
    samples.update(min(total - 1, round(p["start"] * total) + 4) for p in panels)
    for p in panels:
        for k in p.get("rect_track", []):
            n = int(np.ceil(k["t"] * total))
            samples.update(i for i in (n-1,n,n+1) if 0 <= i < total)
    return sorted(samples)


def verify(paths, plan, model):
    total = round(plan["duration"] * 30)
    ps = plan["panels"]
    times = indices(total, ps)
    return v.audit(model, ps, total, zip(times, v.compose(paths, ps, total, times)))


def correction(paths, scans, plan, sets=None, replace=True):
    model = v.detector()
    result = verify(paths, plan, model)
    log = []
    total = round(plan["duration"] * 30)
    for panel, r in zip(plan["panels"], result["panels"]):
        if not r["failed"] or r["manual"]:
            continue
        options = [(panel["pick"], 1.2)]
        if replace and not panel.get("locked") and "rect_track" not in panel:
            if sets is None:
                _, sets = v.rank(scans, plan["panels"], plan["duration"])
            pool = sets[panel["index"]]
            for m in sorted(pool, key=lambda a: -a["utility"]):
                if any(
                    q is not panel
                    and q["pick"]["clip"] == m["clip"]
                    and min(q["pick"]["last"], m["last"])
                    >= max(q["pick"]["first"], m["first"])
                    for q in plan["panels"]
                ):
                    continue
                if m != panel["pick"]:
                    options.append((m, 1.08))
                if len(options) >= 4:
                    break
        best = r["failed"]
        for opt, widen in options:
            trial = copy.deepcopy(panel)
            set_pick(trial, opt, scans, widen)
            times = indices(total, plan["panels"])
            trial_panels = [trial]
            target = 0
            if "rect_track" in trial:
                target = trial["index"]
                trial_panels = list(plan["panels"])
                trial_panels[target] = trial
            test = v.audit(
                model,
                trial_panels,
                total,
                zip(times, v.compose(paths, trial_panels, total, times)),
            )["panels"][target]
            if test["failed"] < best:
                log.append(
                    dict(
                        panel=r["index"],
                        old_failures=best,
                        new_failures=test["failed"],
                        clip=opt["clip"],
                    )
                )
                panel.update(trial)
                best = test["failed"]
                if not best:
                    break
    return (verify(paths, plan, model) if log else result), log


def summary(plan, scans, report):
    shots = []
    for p in plan["panels"]:
        m = p["pick"]
        fps = scans[m["clip"]]["fps"]
        shots.append(
            dict(
                panel=p["index"],
                role=p["role"],
                clip=m["clip"],
                start=round(m["first"] / fps, 2),
                end=round(m["last"] / fps, 2),
                fit=m["match"],
            )
        )
    report["shots"] = shots
    repeated = []
    for i, p in enumerate(plan["panels"]):
        a = p["pick"]
        for j, q in enumerate(plan["panels"][:i]):
            b = q["pick"]
            if a["clip"] == b["clip"] and min(a["last"], b["last"]) >= max(
                a["first"], b["first"]
            ):
                repeated.append([j, i])
                report["panels"][i]["status"] = "review"
                report["status"] = "review"
    report["overlapping_shots"] = repeated
    report["reference_similarity"] = dict(
        appearance=round(
            100 * np.mean([p["pick"]["appearance"] for p in plan["panels"]])
        ),
        scope="Sampled regional colours. Shot meaning needs visual review.",
    )
    report["visual_quality"] = dict(
        framing=report["framing"],
        moment_fit=round(100 * np.mean([min(1, s["fit"]) for s in shots])),
        manual_review=[r["index"] for r in report["panels"] if r["status"] == "review"],
    )
    errors = [
        p["geometry_error_pct"]
        for p in report["panels"]
        if p["geometry_error_pct"] is not None
    ]
    report["reference_similarity"]["mean_face_position_size_error_pct"] = (
        round(float(np.mean(errors)), 1) if errors else None
    )
    # Do not convert selection heuristics into an overall approval score.
    weights = dict(
        framing=25,
        selection=20,
        composition=15,
        similarity=10,
        timing=10,
        motion=8,
        typography=7,
        colour=5,
    )
    evidence = dict(
        framing=report["framing"],
        selection=report["visual_quality"]["moment_fit"],
        composition=round(100 - float(np.mean(errors)), 1) if errors else None,
        similarity=None,
        timing=None,
        motion=None,
        typography=None,
        colour=report["reference_similarity"]["appearance"],
    )
    report["scorecard"] = dict(
        weights=weights,
        estimates=evidence,
        overall=None,
        estimated_weight=sum(weights[k] for k, v in evidence.items() if v is not None),
        scope="Selection estimates rank candidates. Composition measures face geometry. Missing dimensions remain unscored.",
    )
    report["coverage_scope"] = (
        "Sampled active panel frames. Detail and product identity, expression and gesture need visual approval."
    )
    return report


def samples(plan):
    return sorted(
        set(
            [0.10, 0.28, 0.5, 0.72, 0.91]
            + [k["t"] for k in plan["panels"][0].get("rect_track", []) if k["settled"] or k["cut"]][:12]
            + [min(0.99, p["start"] + 0.05) for p in plan["panels"]]
        )
    )


def preview(server, d, meta, plan, times=None):
    paths = paths_for(server, meta)
    total = round(plan["duration"] * 30)
    times = times or [t * plan["duration"] for t in samples(plan)]
    ids = [min(total - 1, max(0, round(t * 30))) for t in times]
    return sheet(
        server,
        (
            (im, f"#{k + 1}  {n / 30:.2f}s")
            for k, (n, im) in enumerate(
                zip(ids, v.compose(paths, plan["panels"], total, ids))
            )
        ),
        3,
        255,
    )


def checked_plan(d, meta, scans):
    plan = planstore.load(d)
    if (
        not plan
        or set(plan) != {"panels", "duration", "layout_source"}
        or plan["duration"] != meta["duration"]
    ):
        raise ValueError(
            "Use select_best_shots or the composition tools for this project"
        )
    v.panel_motion.validate(plan["panels"])
    for i, p in enumerate(plan["panels"]):
        x, y, w, h = p["rect"]
        if not (
            p["index"] == i
            and 0 <= x < x + w <= 1080
            and 0 <= y < y + h <= 1920
            and 0 <= p["start"] < 1
            and p["role"] in v.ROLES
        ):
            raise ValueError("Invalid panel placement")
        if not 0 <= p["pick"]["clip"] < len(scans):
            raise ValueError("Unknown clip")
    return plan


def review(server, pid, report=None, changes=None):
    from cuttoedit import auto_edit as ae

    d, meta, paths, scans = project(server, pid)
    state = ae.load(d)
    if server.JOBS.get(state.get("job_id"), {}).get("stage") not in (
        None,
        "done",
        "failed",
    ):
        raise ValueError("Wait for the current export")
    version = planstore.version(d)
    plan = checked_plan(d, meta, scans)
    quality = summary(plan, scans, report or verify(paths, plan, v.detector()))
    board = preview(server, d, meta, plan)
    if planstore.version(d) != version:
        raise ValueError("Composition changed. Review again.")
    state.update(
        status="awaiting_approval",
        storyboard_id=uuid.uuid4().hex[:16],
        plan_version=version,
        fingerprint=ae.fingerprint(server, d),
        quality=quality,
        corrections=changes or [],
    )
    ae.save(d, state)
    output = {k: z for k, z in state.items() if k not in ("fingerprint", "job_id")}
    output["next"] = (
        "Inspect panel roles, expressions and details. For weak shots use replace_weak_shots or auto_reframe, preview and commit improvements, recheck, then show the revised storyboard and unresolved warnings. Wait for explicit approval before approve_and_export."
    )
    return [json.dumps(output), board]


def start(
    server,
    pid,
    reference_path,
    layout_reference=None,
    roles=None,
    choices=None,
    music="none",
    duration=None,
    measured=None,
    moving_panels=False,
):
    from cuttoedit import auto_edit as ae

    d, meta, paths, scans = project(server, pid)
    info, video, image = measured or layout(
        server, reference_path, layout_reference, roles, duration, moving_panels
    )
    if music not in ("none", "auto", "reference") or (
        music == "reference" and not video
    ):
        raise ValueError(
            "Use auto, none, or reference with a local video you have permission to use"
        )
    plan, sets = choose(info, scans, choices)
    report, changes = correction(paths, scans, plan, sets)
    meta.update(
        reference_identity=identity([video]) if video else None,
        duration=info["duration"],
        reference=str(video) if video else None,
        layout=str(image) if image else None,
    )
    (d / "meta.json").write_text(json.dumps(meta))
    ae.save(d, dict(project_id=pid, composition=True, music=music, status="preparing"))
    server._plan_arg(d, plan, "Automatic composition")
    return review(server, pid, report, changes)


def run(
    server, clips, reference_path, layout_reference, roles, music, duration, choices, measured=None
):
    pid, _, _, _ = index(server, clips)
    try:
        return start(
            server,
            pid,
            reference_path,
            layout_reference,
            roles,
            choices,
            music,
            duration,
            measured,
        )
    except Exception as e:
        raise ValueError(f"Footage index {pid} retained. {e}") from e


def modify(server, pid, expected, commit, action, panel=None, widen=1, anchor=None):
    d, meta, paths, scans = project(server, pid)
    ver = planstore.version(d)
    if commit and ver != expected:
        raise ValueError("Supply the current expected_version")
    plan = checked_plan(d, meta, scans)
    if action == "reframe":
        if not 0 <= panel < len(plan["panels"]) or not 0.65 <= widen <= 1.8:
            raise ValueError("Check panel index and zoom range")
        p = plan["panels"][panel]
        if anchor is not None:
            if (
                len(anchor) != 4
                or not all(0 <= x <= 1 for x in anchor)
                or not anchor[0] < anchor[2]
                or not anchor[1] < anchor[3]
            ):
                raise ValueError("Use a normalized [left,top,right,bottom] box")
            from cuttoedit.animation_match import track_region

            pick = p["pick"]
            clip = pick["clip"]
            fps = scans[clip]["fps"]
            keys = track_region(
                paths[clip], pick["first"] / fps, pick["last"] / fps, anchor
            )
            if not keys:
                raise ValueError(
                    "Tracking uncertain. Select a textured object or a shorter shot."
                )
            p["anchor_track"] = keys
            l, t, r, b = anchor
            p["anchor"] = [(l + r) / 2, (t + b) / 2, r - l, b - t]
        set_pick(p, p["pick"], scans, widen)
        result, changes = (
            verify(paths, plan, v.detector()),
            [dict(panel=panel, widen=widen)],
        )
    elif action == "replace" and panel is not None:
        if not 0 <= panel < len(plan["panels"]):
            raise ValueError("Check panel index")
        p = plan["panels"][panel]
        old = p["pick"]["clip"]
        _, sets = v.rank(
            scans, plan["panels"], plan["duration"], excluded={(panel, old)}
        )
        others = [q["pick"] for q in plan["panels"] if q is not p]
        available = [
            o
            for o in sets[panel]
            if not any(
                q["clip"] == o["clip"]
                and min(q["last"], o["last"]) >= max(q["first"], o["first"])
                for q in others
            )
        ]
        if not available:
            raise ValueError("No distinct replacement available. Supply more footage.")
        m = max(available, key=lambda o: o["utility"])
        set_pick(p, m, scans)
        result, changes = (
            verify(paths, plan, v.detector()),
            [dict(panel=panel, previous=old, clip=m["clip"])],
        )
    else:
        result, changes = correction(paths, scans, plan)
    if commit:
        if ver != planstore.version(d):
            raise ValueError("Project changed")
        server._plan_arg(d, plan, "Composition " + action)
        return review(server, pid, result, changes)
    return [
        json.dumps(
            dict(plan_version=ver, trial=summary(plan, scans, result), changes=changes)
        ),
        preview(server, d, meta, plan),
    ]


def encode(server, d, meta, plan, music, dest, job):
    paths = paths_for(server, meta)
    total = round(plan["duration"] * 30)
    cmd = [
        env.ffmpeg(),
        "-v",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        "1080x1920",
        "-r",
        "30",
        "-i",
        "-",
    ]
    if music == "auto":
        source = d / "composition_music.json"
        source.write_text("{}")
        server._run("music", source, plan["duration"], d / "composition.wav")
        cmd += ["-i", str(d / "composition.wav")]
    if music == "reference":
        cmd += ["-i", str(server._guard(Path(meta["reference"])))]
    cmd += ["-map", "0:v"]
    if music != "none":
        cmd += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
    cmd += [
        "-t",
        str(plan["duration"]),
        "-c:v",
        "libx264",
        "-crf",
        "17",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-vf",
        "scale=out_color_matrix=bt709",
        "-colorspace",
        "bt709",
        "-movflags",
        "+faststart",
        str(dest),
    ]
    job["stage"] = "rendering composition"
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as enc:
        for i, frame in enumerate(
            v.compose(paths, plan["panels"], total, range(total))
        ):
            enc.stdin.write(frame.tobytes())
            job["progress"] = f"{i + 1}/{total}"
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError(
                "Video encoding failed. Check audio choice and destination."
            )
    job["stage"] = "checking encoded panels"
    job["quality"] = summary(plan, ls.read(d / "footage.json"), check_file(dest, plan))
    job.update(stage="done", output=str(dest), duration=plan["duration"])


def check_file(path, plan):
    cap = cv2.VideoCapture(str(path))
    try:
        total = round(plan["duration"] * 30)
        if int(cap.get(7)) != total:
            raise ValueError("Unexpected output frame count")

        extra = set()
        if any("rect_track" in p for p in plan["panels"]):
            extra.update(indices(total, plan["panels"]))

        def stream():
            for i in range(total):
                ok, im = cap.read()
                if not ok:
                    raise ValueError(f"Missing output frame {i}")
                if i % 3 == 0 or i == total - 1 or i in extra:
                    yield i, im

        return v.audit(v.detector(), plan["panels"], total, stream())
    finally:
        cap.release()


def queue(server, d, meta, plan, music, destination):
    jid = uuid.uuid4().hex[:8]
    job = server.JOBS[jid] = dict(stage="queued", started=time.time())

    def work():
        try:
            encode(server, d, meta, plan, music, destination, job)
        except Exception as exc:
            server.diagnostics.note("render: " + str(job.get("stage")), exc)
            job.update(stage="failed", error=str(exc))

    threading.Thread(target=work, daemon=True).start()
    return json.dumps(
        dict(
            job_id=jid, next="Poll render_status and disclose any final panel warnings."
        )
    )


def register(server):
    from cuttoedit import auto_edit as ae

    tool = server.mcp.tool

    def task(fn, *args):
        return server._bounded(
            "analyzing composition", ae.serialized, fn, server, *args
        )

    @tool()
    def analyze_footage(clips: list[str]):
        """Index local footage, sharpness, motion, face landmarks and colours. Inspect the contact sheet before making semantic choices."""
        return task(inspect, clips)

    @tool()
    def find_best_moments(
        project_id: str, role: str = "portrait", seconds: float = 3, page: int = 0
    ):
        """Rank moments for a role. Compare the images for action and expression. Each page covers six clips."""
        _, _, paths, scans = project(server, project_id)
        if role not in v.ROLES or seconds <= 0:
            raise ValueError("Choose a supported role and positive duration")
        p = dict(role=role, rect=[0, 0, 1080, 1920])
        results = []
        for i in range(page * 6, min(len(scans), page * 6 + 6)):
            s = scans[i]
            results.append(
                dict(
                    clip=i,
                    candidates=[
                        dict(m, start=m["first"] / s["fps"], end=m["last"] / s["fps"])
                        for m in v.candidates(s, p, seconds)[:4]
                    ],
                )
            )
        return [json.dumps(results), contact(server, paths, scans, page)]

    @tool()
    def detect_subjects(project_id: str, clip: int, seconds: float):
        """Inspect a frame with primary face position, size, yaw and eye line. Use the image to identify products or poses."""
        _, _, paths, scans = project(server, project_id)
        if not 0 <= clip < len(scans) or not 0 <= seconds < scans[clip]["duration"]:
            raise ValueError("Choose an indexed clip and time")
        row = min(scans[clip]["frames"], key=lambda r: abs(r["t"] - seconds))
        cap = cv2.VideoCapture(str(paths[clip]))
        try:
            cap.set(1, row["i"])
            ok, im = cap.read()
            if not ok:
                raise ValueError("Cannot decode frame")
            return [
                json.dumps(row),
                server.Image(data=cv2.imencode(".jpg", im)[1].tobytes(), format="jpeg"),
            ]
        finally:
            cap.release()

    @tool()
    def track_subject(
        project_id: str,
        clip: int,
        start: float,
        end: float,
        box: list[float] | None = None,
    ):
        """Return face tracks or optical flow on a normalized object box. Face values are cx, cy, width, height, yaw, eye y, confidence."""
        _, _, paths, scans = project(server, project_id)
        if (
            not 0 <= clip < len(paths)
            or not 0 <= start < end <= scans[clip]["duration"]
        ):
            raise ValueError("Choose an indexed clip and interval")
        if box:
            from cuttoedit.animation_match import track_region

            keys = track_region(paths[clip], start, end, box)
            return json.dumps(dict(status="tracked" if keys else "review", keys=keys))
        return json.dumps(
            [
                [r["t"], r["face"]]
                for r in scans[clip]["frames"]
                if start <= r["t"] < end
            ]
        )

    @tool()
    def analyze_composition(reference_path: str, layout_reference: str | None = None, moving_panels: bool = False):
        """Measure panel rectangles and entrance timing from video or a still layout. Use a black background with visible gutters."""
        return server._bounded(
            "reading panels",
            lambda: json.dumps(layout(server, reference_path, layout_reference, moving_panels=moving_panels)[0]),
        )

    @tool()
    def identify_panel_roles(reference_path: str):
        """Suggest roles in reading order from face scale and pose. Confirm details, products and action visually."""
        return server._bounded(
            "identifying roles",
            lambda: json.dumps(
                [
                    dict(index=p["index"], role=p["role"], rect=p["rect"])
                    for p in layout(server, reference_path)[0]["panels"]
                ]
            ),
        )

    @tool()
    def select_best_shots(
        project_id: str,
        reference_path: str,
        layout_reference: str | None = None,
        roles: list[str] | None = None,
        choices: list[dict] | None = None,
        music: str = "none",
        duration: float | None = None,
        moving_panels: bool = False,
    ):
        """Build a composition on indexed footage. Optional choices use panel, clip and optional start/end seconds. Saves a revision for approval."""
        return task(
            start,
            project_id,
            reference_path,
            layout_reference,
            roles,
            choices,
            music,
            duration,
            None,
            moving_panels,
        )

    @tool()
    def auto_reframe(
        project_id: str,
        panel: int,
        widen: float = 1,
        anchor: list[float] | None = None,
        commit: bool = False,
        expected_version: int | None = None,
    ):
        """Recompute one tracked crop. Widen above 1 for more room or specify a normalized target box. Preview before commit."""
        return task(
            modify,
            project_id,
            expected_version,
            commit,
            "reframe",
            panel,
            widen,
            anchor,
        )

    @tool()
    def verify_framing(project_id: str):
        """Measure head clearance, eye lines and missing faces in individual rendered panels."""
        d, m, paths, scans = project(server, project_id)
        plan = checked_plan(d, m, scans)
        return server._bounded(
            "checking faces", lambda: json.dumps(verify(paths, plan, v.detector()))
        )

    @tool()
    def verify_composition(project_id: str):
        """Show source moments, framing checks and a visual review sheet. Check intent and repetitive shots manually."""
        d, m, paths, scans = project(server, project_id)
        plan = checked_plan(d, m, scans)
        return server._bounded(
            "reviewing composition",
            lambda: [
                json.dumps(summary(plan, scans, verify(paths, plan, v.detector()))),
                preview(server, d, m, plan),
            ],
        )

    @tool()
    def replace_weak_shots(
        project_id: str,
        panel: int,
        commit: bool = False,
        expected_version: int | None = None,
    ):
        """Try another source for a panel. Commit explicitly against the previewed version."""
        return task(modify, project_id, expected_version, commit, "replace", panel)

    @tool()
    def correct_composition(
        project_id: str, commit: bool = False, expected_version: int | None = None
    ):
        """Try wider crops and alternate moments on failing panels. Keep only measured improvements."""
        return task(modify, project_id, expected_version, commit, "correct")

    @tool()
    def review_edit_quality(project_id: str):
        """Report reference similarity, visual checks and coverage separately. Unmeasured composition stays unknown."""
        d, m = server._project(project_id)
        if m.get("composition"):
            state = ae.load(d)
            if state.get("fingerprint") != ae.fingerprint(server, d):
                raise ValueError("Call review_auto_edit for this revision")
            paths_for(server, m)
            return json.dumps(state["quality"])
        if (d / "remake.json").exists():
            r = ls.read(d / "remake.json")
            return json.dumps(
                dict(
                    reference_similarity=r.get("final_check") or r.get("check"),
                    visual_quality=None,
                    verification_coverage=None,
                    status="review",
                )
            )
        if (d / "automatic.json").exists():
            return json.dumps(
                dict(
                    checks=ae.load(d).get("checks"),
                    visual_quality=None,
                    verification_coverage=None,
                    status="review",
                )
            )
        raise ValueError("Run an automatic edit or a reference comparison first")
