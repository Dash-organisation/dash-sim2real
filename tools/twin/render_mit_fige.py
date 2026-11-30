"""Side-by-side video of the standing plant frozen in MIT (journal 2026-11-30 §5.13).

Rendered in a container with EGL (MUJOCO_GL=egl): the paths below are that container's staging
paths; point UP at a checkout that has the model and the meshes. Usage:
    python3 render_mit_fige.py kp200     # -> DASH01_twin_MIT_fige_kp200.mp4
    python3 render_mit_fige.py kp500
"""
import os, re, sys
os.environ.setdefault("MUJOCO_GL", "egl")
import numpy as np, mujoco
from PIL import Image, ImageDraw, ImageFont
UP = "/mnt/user-data/uploads/Dash-01"
MODEL = UP + "/code/dash-sim2real/BalanceRL/model/stand_xshape.xml"
MESHDIR = UP + "/MuJoCo/EXPORT_assembly-xshape/xshape_closed/meshes/"
C_AKE, C_AK60 = 2.176 * 0.85, 4.655 * 0.85
COM_SHIFT = (-0.0234, 0.0048)          # plumb-line measurement (journal 30/11 §5.9)

def load():
    s = open(MODEL).read()
    s = re.sub(r'file="[^"]*/meshes/', 'file="' + MESHDIR, s)
    s = s.replace("<visual>", "<visual>", 1)
    m = mujoco.MjModel.from_xml_string(s)
    t = m.body("torso").id
    m.body_ipos[t, 0] += COM_SHIFT[0]; m.body_ipos[t, 1] += COM_SHIFT[1]
    m.vis.global_.offwidth = 1920; m.vis.global_.offheight = 1080
    m.mat_reflectance[:] = 0.0
    return m

class Sim:
    def __init__(self, m, kp, kd=1.0, hip=(120.0, 4.0)):
        self.m = m; self.d = mujoco.MjData(m)
        mujoco.mj_resetDataKeyframe(m, self.d, 0); mujoco.mj_forward(m, self.d)
        names = [m.actuator(i).name for i in range(m.nu)]
        self.jq = np.array([m.jnt_qposadr[m.actuator_trnid[i, 0]] for i in range(m.nu)])
        self.jv = np.array([m.jnt_dofadr[m.actuator_trnid[i, 0]] for i in range(m.nu)])
        i = [m.numeric(k).name for k in range(m.nnumeric)].index("nominal_ctrl")
        self.qs = m.numeric_data[m.numeric_adr[i]:m.numeric_adr[i] + m.nu].copy()
        hipm = np.array(["hip" in n for n in names])
        self.c = np.where(hipm, C_AK60, C_AKE)
        self.KP = np.where(hipm, hip[0], kp); self.KD = np.where(hipm, hip[1], kd)
        self.lim = m.actuator_ctrlrange[:, 1]; self.frozen = False
    def step(self, n):
        for _ in range(n):
            if self.frozen: return
            q = self.d.qpos[self.jq]; qd = self.d.qvel[self.jv]
            self.d.ctrl[:] = np.clip(self.c * (self.KP * (self.qs - q) - self.KD * qd), -self.lim, self.lim)
            mujoco.mj_step(self.m, self.d)
            if not np.all(np.isfinite(self.d.qpos)) or abs(self.d.qpos[4]) > np.radians(80):
                self.frozen = True     # lying on the floor: stop integrating, keep the last frame
    def pitch(self): return np.degrees(self.d.qpos[4])
    def com(self): return self.d.subtree_com[self.m.body("torso").id].copy()

def frame(r, sim, cam, W, H):
    r.update_scene(sim.d, camera=cam)
    sc = r.scene
    c = sim.com()
    if sc.ngeom < sc.maxgeom:      # CoM projected on the floor (red disc)
        g = sc.geoms[sc.ngeom]
        mujoco.mjv_initGeom(g, mujoco.mjtGeom.mjGEOM_CYLINDER, np.array([0.03, 0.03, 0.002]),
                            np.array([c[0], c[1], 0.003]), np.eye(3).ravel(), np.array([0.9, 0.1, 0.1, 1.0], np.float32))
        sc.ngeom += 1
    return r.render()

PANELS = {
    "kp500": [(500.0, 1.0, "kp_MIT 500 / kd 1  (maximum du drive)"),
              (2000.0, 10.0, "kp_MIT 2000 / kd 10  (4× au-dessus du maximum)")],
    "kp200": [(200.0, 1.0, "kp_MIT 200 / kd 1  (gain nominal de la politique)"),
              (2000.0, 10.0, "kp_MIT 2000 / kd 10  (4× au-dessus du maximum)")],
}


def main(out="dash01_mit_fige.mp4", W=960, H=900, sim_seconds=3.0, fps_sim=60, fps_out=30, panels="kp500"):
    m = load()
    sims = [Sim(m, kp, kd=kd) for kp, kd, _ in PANELS[panels]]
    titles = [t for _, _, t in PANELS[panels]]
    cam = mujoco.MjvCamera(); cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = [-0.25, 0.0, 0.40]; cam.distance = 2.2; cam.azimuth = 90; cam.elevation = -4
    r = mujoco.Renderer(m, H, W)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 26)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
    except OSError:
        font = small = ImageFont.load_default()
    import subprocess
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{2*W}x{H+90}", "-r", str(fps_out), "-i", "-", "-c:v", "libx264",
                             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    steps = int(round(1000 / fps_sim))
    nframes = int(sim_seconds * fps_sim)
    hold_first = fps_out          # 1 s still at the start
    for k in range(nframes + 1):
        imgs = []
        for s, ti in zip(sims, titles):
            if k > 0: s.step(steps)
            im = Image.fromarray(frame(r, s, cam, W, H))
            dr = ImageDraw.Draw(im)
            dr.text((20, 18), ti, fill=(255, 255, 255), font=font)
            dr.text((20, 54), f"t = {k/fps_sim:4.2f} s    tangage du torse {s.pitch():+5.1f}°", fill=(255, 230, 120), font=small)
            imgs.append(im)
        canvas = Image.new("RGB", (2 * W, H + 90), (20, 20, 24))
        canvas.paste(imgs[0], (0, 0)); canvas.paste(imgs[1], (W, 0))
        dr = ImageDraw.Draw(canvas)
        dr.line([(W, 0), (W, H)], fill=(20, 20, 24), width=4)
        dr.text((20, H + 12), "DASH-01, jumeau MuJoCo (stand_xshape.xml, centre de gravité mesuré) : pose de départ figée en MIT, loi du drive mesurée,", fill=(220, 220, 220), font=small)
        dr.text((20, H + 44), "abductions kp 120 / kd 4. Disque rouge : centre de gravité projeté au sol. Avant du robot à droite. Ralenti ×0,5.", fill=(220, 220, 220), font=small)
        b = np.asarray(canvas).tobytes()
        for _ in range(hold_first if k == 0 else fps_out // fps_sim if fps_out >= fps_sim else 1):
            proc.stdin.write(b)
    proc.stdin.close(); proc.wait()
    print("wrote", out, "pitch end", [round(s.pitch(), 1) for s in sims])

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "still":
        m = load(); s = Sim(m, 500.0)
        cam = mujoco.MjvCamera(); cam.type = mujoco.mjtCamera.mjCAMERA_FREE
        cam.lookat[:] = [-0.25, 0.0, 0.40]; cam.distance = 2.2; cam.azimuth = 90; cam.elevation = -4
        r = mujoco.Renderer(m, 900, 960); Image.fromarray(frame(r, s, cam, 960, 900)).save("still.png"); print("still ok")
    else:
        which = sys.argv[1] if len(sys.argv) > 1 else "kp500"
        main(out=f"DASH01_twin_MIT_fige_{which}.mp4", panels=which)
