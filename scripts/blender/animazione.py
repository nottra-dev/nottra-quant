"""animazione.py - Build and render the nottra-quant 3D gold coin (Bitcoin) animation.

Usage (from repo root):
  user_data/blender/blender-5.2.3-windows-x64/blender.exe -b -P scripts/blender/animazione.py -- --profile pc
  user_data/blender/blender-5.2.3-windows-x64/blender.exe -b -P scripts/blender/animazione.py -- --profile mobile
  user_data/blender/blender-5.2.3-windows-x64/blender.exe -b -P scripts/blender/animazione.py -- --profile test --still 1

Profiles:
  pc      1920x1080, 12 fps, 4 s (48 frames)
  mobile   720x1280, 12 fps, 4 s (48 frames)
  test     480x270,  12 fps, 4 s, 8 samples (quick preview)

Options:
  --samples N        Cycles samples (default: 16 pc/mobile, 8 test)
  --duration S       seconds (default 4)
  --fps N            frames per second (default 12)
  --outdir PATH      output directory (default: site/assets/3d)
  --keep-frames      keep intermediate PNG frames
  --no-encode        skip ffmpeg encoding
  --still N          render only frame N as preview (no encode)

Scene: gold coin with raised Bitcoin sign (segoeuib), PBR gold with
micro-scratch bump/roughness, 3-point lights, soft shadows, 50 mm camera
with light depth of field and motion blur, AgX, seamless loop.
"""
# ruff: noqa - Blender bpy script: os.path and import order are intentional
import argparse
import math
import os
import shutil
import subprocess
import sys
import time

import bpy
from mathutils import Vector

# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #
def _parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--profile", choices=["pc", "mobile", "test"], default="pc")
    p.add_argument("--samples", type=int, default=None)
    p.add_argument("--duration", type=float, default=4.0)
    p.add_argument("--fps", type=int, default=12)
    p.add_argument("--outdir", default=None)
    p.add_argument("--keep-frames", action="store_true")
    p.add_argument("--no-encode", action="store_true")
    p.add_argument("--still", type=int, default=0)
    return p.parse_args(argv)


ARGS = _parse_args()
PROFILE = ARGS.profile
DURATION = max(0.2, float(ARGS.duration))
FPS = max(1, int(ARGS.fps))

if PROFILE == "pc":
    RES_X, RES_Y = 1920, 1080
    DEFAULT_SAMPLES = 12
elif PROFILE == "mobile":
    RES_X, RES_Y = 720, 1280
    DEFAULT_SAMPLES = 12
else:
    RES_X, RES_Y = 480, 270
    DEFAULT_SAMPLES = 8

SAMPLES = ARGS.samples if ARGS.samples is not None else DEFAULT_SAMPLES
N_FRAMES = max(1, int(round(DURATION * FPS)))

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
OUTDIR = ARGS.outdir or os.path.join(REPO_ROOT, "site", "assets", "3d")
FRAMES_DIR = os.path.join(OUTDIR, "frames_" + PROFILE)
os.makedirs(OUTDIR, exist_ok=True)
os.makedirs(FRAMES_DIR, exist_ok=True)

print(f"[animazione] profile={PROFILE} res={RES_X}x{RES_Y} fps={FPS} dur={DURATION}s "
      f"frames={N_FRAMES} samples={SAMPLES} still={ARGS.still}")
print(f"[animazione] outdir={OUTDIR}")


def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin(hex_rgb):
    r = srgb_to_linear(((hex_rgb >> 16) & 255) / 255.0)
    g = srgb_to_linear(((hex_rgb >> 8) & 255) / 255.0)
    b = srgb_to_linear((hex_rgb & 255) / 255.0)
    return (r, g, b, 1.0)


# --------------------------------------------------------------------------- #
# Clean scene + render settings
# --------------------------------------------------------------------------- #
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.1
try:
    scene.cycles.adaptive_min_samples = 4
except Exception:
    pass
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception:
    pass
# cheaper light paths: gold metal needs glossy bounces, not volume/caustics
try:
    scene.cycles.max_bounces = 3
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 1
    scene.cycles.transparent_max_bounces = 2
    scene.cycles.volume_bounces = 0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
except Exception as exc:
    print("[animazione] render tuning skipped:", exc)
scene.render.use_persistent_data = True
try:
    scene.view_settings.view_transform = "AgX"
except Exception:
    try:
        scene.view_settings.view_transform = "Filmic"
    except Exception:
        pass
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except Exception:
    try:
        scene.view_settings.look = "None"
    except Exception:
        pass
scene.view_settings.exposure = 0.45
scene.render.fps = FPS
scene.render.fps_base = 1.0
scene.render.resolution_x = RES_X
scene.render.resolution_y = RES_Y
scene.render.resolution_percentage = 100
scene.render.use_motion_blur = True
scene.render.motion_blur_shutter = 0.25
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.compression = 15
scene.frame_start = 1
scene.frame_end = N_FRAMES
scene.frame_step = 1

# World: dark studio anthracite
world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.0008, 0.0010, 0.0016, 1.0)
bg.inputs["Strength"].default_value = 1.0

# --------------------------------------------------------------------------- #
# Materials
# --------------------------------------------------------------------------- #
import numpy as np  # bundled with Blender


def make_gold_scratch_image(size=1024):
    """Procedural micro-scratch roughness/bump map (deterministic)."""
    rng = np.random.default_rng(42)
    img = 0.235 + rng.normal(0.0, 0.012, (size, size))
    # micro scratches: short thin lines, brighter or darker
    for _ in range(140):
        x0, y0 = rng.integers(0, size, 2)
        ang = rng.uniform(0.0, math.pi)
        length = int(rng.integers(30, 240))
        ts = np.arange(length)
        xs = (x0 + np.cos(ang) * ts).astype(int) % size
        ys = (y0 + np.sin(ang) * ts).astype(int) % size
        delta = 0.07 if rng.random() < 0.5 else -0.05
        img[ys, xs] = np.clip(img[ys, xs] + delta, 0.12, 0.42)
    img = np.clip(img, 0.12, 0.42).astype(np.float32)
    pix = np.ones((size, size, 4), dtype=np.float32)
    pix[:, :, 0] = img
    pix[:, :, 1] = img
    pix[:, :, 2] = img
    bimg = bpy.data.images.new("GoldScratches", size, size, alpha=False)
    try:
        bimg.colorspace_settings.name = "Non-Color"
    except Exception:
        pass
    bimg.pixels.foreach_set(pix.ravel())
    bimg.pack()
    return bimg


SCRATCH_IMG = make_gold_scratch_image()


def add_material_gold(name="Gold", base_hex=0xD4A017, rough_lo=0.23, rough_hi=0.29,
                      bump=0.02, texture_image=None):
    """True PBR gold: metallic 1, roughness variation + micro-scratch bump."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = hex_lin(base_hex)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = (rough_lo + rough_hi) / 2.0
    for key, val in (("Specular IOR Level", 0.5), ("Specular", 0.5)):
        if key in bsdf.inputs:
            bsdf.inputs[key].default_value = val
    if texture_image is not None:
        try:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = texture_image
            tex.interpolation = "Smart"
            bw = nt.nodes.new("ShaderNodeRGBToBW")
            nt.links.new(tex.outputs["Color"], bw.inputs["Color"])
            nt.links.new(bw.outputs["Val"], bsdf.inputs["Roughness"])
            bmp = nt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = bump
            bmp.inputs["Distance"].default_value = 0.0006
            nt.links.new(tex.outputs["Color"], bmp.inputs["Height"])
            nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
        except Exception as exc:
            print("[animazione] scratch texture skipped:", exc)
    return mat


mat_gold = add_material_gold("Gold", texture_image=SCRATCH_IMG)
mat_gold_text = add_material_gold("GoldText", base_hex=0xE0AC1E, rough_lo=0.18,
                                  rough_hi=0.22, bump=0.0)

# Floor: dark glossy-ish studio surface for soft reflection and shadow
bpy.ops.mesh.primitive_plane_add(size=300, location=(0, 0, -0.505))
floor = bpy.context.object
floor.name = "Floor"
fm = bpy.data.materials.new("Floor")
fm.use_nodes = True
fbsdf = fm.node_tree.nodes["Principled BSDF"]
fbsdf.inputs["Base Color"].default_value = (0.012, 0.015, 0.022, 1.0)
fbsdf.inputs["Roughness"].default_value = 0.55
fbsdf.inputs["Metallic"].default_value = 0.0
floor.data.materials.append(fm)

# --------------------------------------------------------------------------- #
# Coin rig: empty that spins around vertical Z
# --------------------------------------------------------------------------- #
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0.02))
rig = bpy.context.object
rig.name = "CoinRig"

# Coin cylinder lying on its side (local X 90) so the face looks at -Y (camera)
bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=0.5, depth=0.06, location=(0, 0, 0))
coin = bpy.context.object
coin.name = "Coin"
coin.rotation_euler = (math.radians(90), 0, 0)
bev = coin.modifiers.new(name="Bevel", type="BEVEL")
bev.width = 0.004
bev.segments = 4
bev.limit_method = "ANGLE"
coin.data.materials.append(mat_gold)
coin.parent = rig

# Raised Bitcoin symbol on the front face
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0))
btc_rig = bpy.context.object
btc_rig.name = "BTC"
btc_rig.parent = rig
bpy.ops.object.text_add(location=(0, 0, 0))
btc = bpy.context.object
btc.name = "BTC_Text"
btc.data.body = "\u20bf"
for font_candidate in (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
):
    if os.path.exists(font_candidate):
        try:
            btc.data.font = bpy.data.fonts.load(font_candidate)
            print("[animazione] font:", font_candidate)
            break
        except Exception as exc:
            print("[animazione] font load failed:", font_candidate, exc)
btc.data.size = 1.18
btc.data.extrude = 0.008
btc.data.bevel_depth = 0.002
btc.data.bevel_resolution = 3
btc.data.align_x = "CENTER"
btc.data.align_y = "CENTER"
# text lies in XZ plane, normal facing -Y (camera), front of coin at y=-0.03
btc.location = (0, -0.034, 0.005)
btc.rotation_euler = (math.radians(90), 0, 0)
btc.data.materials.append(mat_gold_text)
btc.parent = rig

# --------------------------------------------------------------------------- #
# Lights: 3-point (warm key, cool fill, rim)
# --------------------------------------------------------------------------- #
def add_area_light(name, loc, energy, color, size, target):
    bpy.ops.object.light_add(type="AREA", location=loc)
    l = bpy.context.object
    l.name = name
    l.data.energy = energy
    l.data.color = color
    l.data.size = size
    l.data.use_shadow = True
    con = l.constraints.new(type="TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    return l


target = bpy.data.objects.get("BTC") or coin
key_light = add_area_light("Key", (1.9, -2.0, 1.7), 520, (1.0, 0.82, 0.62), 1.8, rig)
fill_light = add_area_light("Fill", (-2.3, -1.7, 0.5), 130, (0.68, 0.82, 1.0), 2.6, rig)
rim_light = add_area_light("Rim", (0.7, 1.9, 1.5), 650, (1.0, 0.93, 0.82), 1.2, rig)

# --------------------------------------------------------------------------- #
# Camera: 50 mm, 3/4 view, light DOF
# --------------------------------------------------------------------------- #
if PROFILE == "mobile":
    cam_loc = (0.30, -2.30, 0.18)
    focus_dist = 2.34
else:
    cam_loc = (0.50, -3.10, 0.34)
    focus_dist = 3.15
bpy.ops.object.camera_add(location=cam_loc)
cam = bpy.context.object
cam.name = "Camera"
cam.data.lens = 50
cam.data.sensor_width = 36
cam.data.dof.use_dof = True
cam.data.dof.focus_distance = focus_dist
cam.data.dof.aperture_fstop = 4.0
track = cam.constraints.new(type="TRACK_TO")
track.target = rig
track.track_axis = "TRACK_NEGATIVE_Z"
track.up_axis = "UP_Y"
scene.camera = cam

# --------------------------------------------------------------------------- #
# Animation: seamless loop, 360 deg spin with holds on the front face
# --------------------------------------------------------------------------- #
HOLD = 0.25  # fraction of the loop held at front on each end (seam = 2*HOLD)


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def set_pose(frame):
    t = (frame - 1) / float(N_FRAMES)  # 0..(N-1)/N, periodic at 1.0
    if t < HOLD:
        prog = 0.0
    elif t >= 1.0 - HOLD:
        prog = 1.0
    else:
        prog = smoothstep((t - HOLD) / (1.0 - 2.0 * HOLD))
    # spin about vertical Z; small wobble about X
    rig.rotation_euler[0] = math.radians(2.0) * math.sin(2.0 * math.pi * t)
    rig.rotation_euler[1] = 0.0
    rig.rotation_euler[2] = prog * 2.0 * math.pi
    # camera gentle orbit/breathing
    ang = math.radians(3.0) * math.sin(2.0 * math.pi * t)
    dist = (2.30 if PROFILE == "mobile" else 3.10) + 0.06 * math.sin(2.0 * math.pi * t + math.pi / 2.0)
    base_z = 0.18 if PROFILE == "mobile" else 0.34
    cam.location.x = dist * math.sin(ang) + (0.12 if PROFILE == "mobile" else 0.20)
    cam.location.y = -dist * math.cos(ang)
    cam.location.z = base_z + 0.03 * math.sin(2.0 * math.pi * t)
    # lights slide slightly
    key_light.location.x = 1.9 + 0.25 * math.sin(2.0 * math.pi * t)
    key_light.location.y = -2.0 + 0.15 * math.cos(2.0 * math.pi * t)
    fill_light.location.x = -2.3 + 0.2 * math.sin(2.0 * math.pi * t + 1.0)


def build_animation_keys():
    for f in range(1, N_FRAMES + 1):
        set_pose(f)
        rig.keyframe_insert(data_path="rotation_euler", frame=f)
        cam.keyframe_insert(data_path="location", frame=f)
        key_light.keyframe_insert(data_path="location", frame=f)
        fill_light.keyframe_insert(data_path="location", frame=f)


build_animation_keys()
if ARGS.still:
    scene.frame_set(int(ARGS.still))
    still_path = os.path.join(OUTDIR, f"preview_{PROFILE}_{ARGS.still:04d}.png")
    scene.render.filepath = still_path
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"[animazione] STILL_DONE frame={ARGS.still} path={still_path} time={time.time()-t0:.1f}s")
    sys.exit(0)

# --------------------------------------------------------------------------- #
# Render frames with resume (skip frames already on disk)
# --------------------------------------------------------------------------- #
print("[animazione] rendering frames...", flush=True)
t_all = time.time()
rendered = 0
skipped = 0
for f in range(1, N_FRAMES + 1):
    out_path = os.path.join(FRAMES_DIR, f"frame_{f:04d}.png")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
        skipped += 1
        continue
    set_pose(f)
    scene.frame_set(f)
    scene.render.filepath = out_path
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    rendered += 1
    print(f"[animazione] FRAME {f}/{N_FRAMES} time={time.time()-t0:.1f}s", flush=True)
render_time = time.time() - t_all
avg = render_time / max(1, rendered + skipped)
print(f"[animazione] RENDER_DONE frames={N_FRAMES} rendered={rendered} skipped={skipped} "
      f"time={render_time:.1f}s avg={avg:.2f}s/frame", flush=True)

# --------------------------------------------------------------------------- #
# Encode with ffmpeg
# --------------------------------------------------------------------------- #
def find_ffmpeg():
    w = shutil.which("ffmpeg")
    if w:
        return w
    for c in (
        "C:/Users/anelk/AppData/Local/Microsoft/WinGet/Links/ffmpeg.exe",
        "C:/Program Files/ffmpeg/bin/ffmpeg.exe",
    ):
        if os.path.exists(c):
            return c
    return None


FFMPEG = find_ffmpeg()
print(f"[animazione] ffmpeg={FFMPEG}", flush=True)

if not ARGS.no_encode and FFMPEG:
    pat = os.path.join(FRAMES_DIR, "frame_%04d.png")
    base = "moneta-" + ("pc" if PROFILE == "pc" else ("mobile" if PROFILE == "mobile" else "test"))
    webm_out = os.path.join(OUTDIR, base + ".webm")
    mp4_out = os.path.join(OUTDIR, base + ".mp4")
    # size budgets: PC <= 1.5 MB, mobile <= 1 MB per file
    limit_bytes = int(1.5 * 1024 * 1024) if PROFILE == "pc" else int(1.0 * 1024 * 1024)
    start_kbps = 2000 if PROFILE == "pc" else 1350

    def encode_two_pass(kind, out_path, kbps):
        passlog = os.path.join(OUTDIR, "ffpass_" + kind)
        common = ["-y", "-framerate", str(FPS), "-i", pat, "-an"]
        if kind == "webm":
            codec = ["-c:v", "libvpx-vp9", "-row-mt", "1", "-threads", "8",
                     "-deadline", "good", "-cpu-used", "2", "-pix_fmt", "yuv420p",
                     "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps*1.25)}k",
                     "-bufsize", f"{kbps*2}k"]
            p1 = [FFMPEG] + common + codec + ["-pass", "1", "-passlogfile", passlog,
                                              "-f", "webm", os.devnull]
            p2 = [FFMPEG] + common + codec + ["-pass", "2", "-passlogfile", passlog, out_path]
        else:
            codec = ["-c:v", "libx264", "-preset", "slow", "-profile:v", "high",
                     "-pix_fmt", "yuv420p", "-b:v", f"{kbps}k",
                     "-maxrate", f"{int(kbps*1.25)}k", "-bufsize", f"{kbps*2}k",
                     "-movflags", "+faststart"]
            p1 = [FFMPEG] + common + codec + ["-pass", "1", "-passlogfile", passlog,
                                              "-f", "null", os.devnull]
            p2 = [FFMPEG] + common + codec + ["-pass", "2", "-passlogfile", passlog, out_path]
        for i, cmd in enumerate((p1, p2), 1):
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if r.returncode != 0:
                print("[animazione] ffmpeg fail pass", i, r.stdout[-400:])
                return False
        for extra in (passlog + "-0.log", passlog + "-0.log.mbtree"):
            if os.path.exists(extra):
                os.remove(extra)
        return True

    for kind, out_path in (("webm", webm_out), ("mp4", mp4_out)):
        kbps = start_kbps
        for attempt in range(4):
            t1 = time.time()
            ok = encode_two_pass(kind, out_path, kbps)
            size = os.path.getsize(out_path) if os.path.exists(out_path) else 0
            print(f"[animazione] ENCODE {kind} kbps={kbps} ok={ok} time={time.time()-t1:.1f}s "
                  f"size={size} bytes ({size/1024/1024:.2f} MB)", flush=True)
            if ok and 0 < size <= limit_bytes:
                break
            kbps = int(kbps * 0.78)

    # Poster (WebP <= 200 KB) from the first rendered frame
    poster_out = os.path.join(OUTDIR, "poster.webp")
    src_frame = os.path.join(FRAMES_DIR, "frame_0001.png")
    if PROFILE == "pc" and os.path.exists(src_frame):
        quality = 82
        for attempt in range(5):
            cmd_poster = [FFMPEG, "-y", "-loglevel", "error", "-i", src_frame,
                          "-c:v", "libwebp", "-quality", str(quality), "-compression_level", "6",
                          poster_out]
            subprocess.run(cmd_poster, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            psize = os.path.getsize(poster_out) if os.path.exists(poster_out) else 0
            print(f"[animazione] POSTER quality={quality} size={psize} bytes "
                  f"({psize/1024:.1f} KB)", flush=True)
            if 0 < psize <= 200 * 1024:
                break
            quality -= 8

    for fn in (webm_out, mp4_out, poster_out):
        if os.path.exists(fn):
            print(f"[animazione] FILE {fn} = {os.path.getsize(fn)} bytes ({os.path.getsize(fn)/1024/1024:.2f} MB)", flush=True)
elif not FFMPEG:
    print("[animazione] ffmpeg not found; frames only.", flush=True)

if not ARGS.keep_frames:
    try:
        shutil.rmtree(FRAMES_DIR)
        print(f"[animazione] cleaned frames dir {FRAMES_DIR}", flush=True)
    except Exception as exc:
        print("[animazione] cleanup failed:", exc)

print("[animazione] DONE", flush=True)
