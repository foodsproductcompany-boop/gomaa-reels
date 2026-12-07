import wave, numpy as np, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib as B
SCENES = [sc["s"] for sc in B.timeline]
SR = 44100
rng = np.random.default_rng(1)

def read(p):
    with wave.open(p) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768

# scene starts from the rendered (frame-rounded) durations
starts, t = [], 0.0
for sc in B.timeline:
    d = int(round(sc["dur"] * B.FPS)) / B.FPS
    starts.append((sc["s"], t, d)); t += d
N = int(t * SR) + SR
voice, music, sfx = np.zeros(N), np.zeros(N), np.zeros(N)

def add(buf, x, at):
    i = int(at * SR); buf[i:i + len(x)] += x[:max(0, N - i)]

# --- Egyptian maqsum drum loop (dum tek - tek dum - tek -) at 104 bpm ---
bpm = 104; eighth = 60 / bpm / 2
def dum():
    n = int(0.35 * SR); tt = np.arange(n) / SR
    f = 55 + 70 * np.exp(-tt * 25)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 9) * 0.9
def tek(v=0.5):
    n = int(0.09 * SR); tt = np.arange(n) / SR
    noise = rng.standard_normal(n); hp = np.diff(noise, prepend=0)
    return (hp * 0.35 + np.sin(2 * np.pi * 2200 * tt) * 0.3) * np.exp(-tt * 55) * v
def shaker():
    n = int(0.05 * SR); tt = np.arange(n) / SR
    return np.diff(rng.standard_normal(n), prepend=0) * np.exp(-tt * 80) * 0.08
pattern = ["D", "T", None, "T", "D", None, "T", None]
pos, step = 0.0, 0
while pos < t:
    p = pattern[step % 8]
    if p == "D": add(music, dum(), pos)
    elif p == "T": add(music, tek(0.45), pos)
    add(music, shaker(), pos + eighth / 2)
    pos += eighth; step += 1
def chaching():
    n = int(0.6 * SR); tt = np.arange(n) / SR
    a = np.sin(2 * np.pi * 1318 * tt) * np.exp(-tt * 6)
    b = np.sin(2 * np.pi * 1975 * tt) * np.exp(-np.maximum(tt - 0.08, 0) * 6) * (tt > 0.08)
    c = np.diff(rng.standard_normal(n), prepend=0) * np.exp(-tt * 40) * 0.3
    return (a + b) * 0.35 + c
def pop():
    n = int(0.12 * SR); tt = np.arange(n) / SR
    return np.sin(2 * np.pi * (500 + 900 * tt / 0.12) * tt) * np.exp(-tt * 30) * 0.35
def whoosh():
    n = int(0.3 * SR); tt = np.arange(n) / SR
    env = np.sin(np.pi * tt / 0.3) ** 2
    x = rng.standard_normal(n); y = np.convolve(x, np.ones(20) / 20, "same")
    return y * env * 0.5

for s, st, d in starts:
    v = read(f"vo/{s['id']}.wav"); vd = len(v) / SR
    add(voice, v, st)
    if st > 0: add(sfx, whoosh(), st - 0.12)
    if "add" in s: add(sfx, chaching(), st + s["add_at"] * vd)
    for p in s["props"]:
        if p[0] not in ("plane",): add(sfx, pop(), st + p[1] * vd)
    if s["id"] == "comments":
        for i in range(6): add(sfx, pop() * 0.8, st + 0.3 + i * 0.42)

# duck music under voice
env = np.convolve(np.abs(voice), np.ones(4410) / 4410, "same")
duck = 1 - 0.55 * np.clip(env / 0.03, 0, 1)
mix = voice * 1.0 + music * 0.4 * duck + sfx * 0.6
mix = mix[:int(t * SR)]
mix = np.tanh(mix * 1.1) * 0.95
with wave.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "r3d", "public", "mix.wav"), "w") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
print("audio", t)
