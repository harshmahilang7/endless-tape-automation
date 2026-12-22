"""Sound: voice + horror score + effects, all synthesised here (no samples, no downloads).
  python engine/mix.py [--solo NAME]   reads data/timeline.json, data/cues.json, data/voice.wav (optional) -> data/mix.wav
script.json: "music": "dread" (default) | "none" | "path/to/own-music.mp3" (the user's own licensed track)
  "tension": [[second, 0..1], ...]   how thick and loud the score is; it also falls silent just before every sting / scream
  "ghostvoice": [[from, to, at, gain, kind], ...]   a piece of the user's own voice as an effect; kind: whisper | low | echo
Phones cannot play the deep bass: everything that must frighten has energy between 250 Hz and 4 kHz."""
import json, subprocess, sys
from pathlib import Path
import numpy as np
from scipy.linalg import solve_toeplitz
from scipy.signal import butter, sosfilt, lfilter, fftconvolve, resample_poly
from scipy.io import wavfile
SR = 48000; P = Path('.'); J = lambda f: json.loads((P / f).read_text(encoding='utf-8')); T = J('data/timeline.json'); S = J('script.json'); C = J('data/cues.json')['cues']
N = int(T['duration'] * SR); rg = np.random.default_rng(11); TAU = 2 * np.pi
tt = lambda d: np.arange(int(d * SR)) / SR; noise = lambda d: rg.standard_normal(int(d * SR))
def flt(x, lo=None, hi=None, o=2):
    if lo: x = sosfilt(butter(o, lo, 'hp', fs=SR, output='sos'), x)
    if hi: x = sosfilt(butter(o, hi, 'lp', fs=SR, output='sos'), x)
    return x
nrm = lambda x: x / (np.abs(x).max() + 1e-9)
def res(x, f, bw):  # one ringing resonance
    r = np.exp(-np.pi * bw / SR); return lfilter([1 - r], [1, -2 * r * np.cos(TAU * f / SR), r * r], x)
def wobble(n, rate, lo, hi):
    k = max(4, int(n / SR * rate) + 3); q = np.linspace(0, k - 1, n); i = np.minimum(q.astype(int), k - 2); u = q - i; u = u * u * (3 - 2 * u); v = rg.uniform(lo, hi, k); return v[i] * (1 - u) + v[i + 1] * u
saw = lambda f: 2 * np.mod(np.cumsum(f) / SR + rg.random(), 1) - 1
def env(n, a, r): t = np.arange(n) / SR; return np.minimum(1, t / a) * np.minimum(1, (n / SR - t) / r)
def put(o, x, at): i = int(at * SR); j = min(len(o), i + len(x)); o[i:j] += x[:j - i] if j > i else 0
def modes(fs, dec, d, hit=0.002): t = tt(d); return sum(a * np.sin(TAU * f * t + k) * np.exp(-t * q) for k, (f, a, q) in enumerate(zip(fs, 1 / (1 + 0.25 * np.arange(len(fs))), dec))) * np.minimum(1, t / hit)

# ---------- effects ----------
def thump(f=70, d=0.35): t = tt(d); return np.tanh(2.2 * np.sin(TAU * np.cumsum(f * (1 + 0.8 * np.exp(-t * 35))) / SR) * np.exp(-t * 13))
def wood(f=190): t = tt(0.5); return modes((f, f * 2.3, f * 3.9, f * 6.1), (16, 24, 34, 50), 0.5) + 0.9 * thump(85, 0.5) + 0.7 * flt(noise(0.5), 500, 3500) * np.exp(-t * 70)
def knock(d):
    o = np.zeros(int(2.2 * SR)); [put(o, wood(180 + 14 * k) * (0.75 + 0.14 * k), a) for k, a in enumerate((0, 0.42, 0.84))]; return o
def heart(d):
    d = d or 3; o = np.zeros(int((d + 0.6) * SR)); a = 0
    while a < d:
        for q, g in ((0, 1), (0.25, 0.7)): t = tt(0.4); put(o, g * (thump(52, 0.4) + 0.55 * np.tanh(3 * np.sin(TAU * 105 * t)) * np.exp(-t * 26) + 0.25 * flt(noise(0.4), 200, 700) * np.exp(-t * 40)), a + q)
        a += 0.82
    return o
def strings(notes, d, glide=0.0, bright=4500, trem=11, voices=5):
    n = int(d * SR); u = np.arange(n) / n; x = np.zeros(n)
    for f in notes:
        for _ in range(voices): x += saw(f * (1 + rg.uniform(-0.012, 0.012)) * (1 + glide * u) * (1 + 0.006 * wobble(n, 7, -1, 1)))
    x *= 1 - 0.45 * (0.5 + 0.5 * np.sin(TAU * trem * np.arange(n) / SR)); return flt(x, 300, bright) / (len(notes) * voices) ** 0.5
def hit():
    t = tt(3); return np.tanh(1.8 * np.sin(TAU * np.cumsum(38 + 90 * np.exp(-t * 11)) / SR)) * np.exp(-t * 1.7) + 0.8 * np.tanh(2 * flt(noise(3), 60, 900)) * np.exp(-t * 7) + 0.5 * modes((87, 131, 197, 311, 467, 733), (2, 2.4, 3, 4, 5, 7), 3)
def sting(d):
    x = strings((622, 659, 740, 932, 988, 1397), 2.6, 0.05, 7000, 13, 4); t = tt(2.6); x = nrm(x) * np.minimum(1, t / 0.006) * np.exp(-t * 1.5); o = hit() * 0.9; put(o, 1.6 * x, 0)
    put(o, 0.35 * nrm(modes((2110, 2790, 3560, 4380), (3, 4, 5, 6), 2)), 0); return o
def shock(d): o = np.zeros(int(2.4 * SR)); [put(o, nrm(strings((1109, 1175, 1568, 1661), 0.3, 0.02, 8000, 1, 4)) * env(int(0.3 * SR), 0.004, 0.12), a) for a in (0, 0.27, 0.54, 0.81)]; put(o, 0.7 * hit()[:int(2.2 * SR)], 0); return o
def riser(d):
    d = d or 2; n = int(d * SR); u = np.arange(n) / n; return nrm(strings((233, 247, 349, 370, 494), d, 1.1, 6000, 9 + 0 * d, 4)) * u ** 2 + 0.45 * nrm(flt(noise(d), 900, 7000)) * u ** 3.2 + 0.5 * np.tanh(2 * np.sin(TAU * np.cumsum(55 + 90 * u ** 2) / SR)) * u ** 2
def suck(d): d = d or 1.1; x = noise(d) * np.exp(-tt(d) * 4.5 / d); x = flt(x, 250, 5000) + 0.6 * nrm(modes((311, 415, 622, 880, 1245), (3,) * 5, d)) * np.exp(-tt(d) * 3); x = x[::-1].copy(); x[-240:] *= np.linspace(1, 0, 240); return x
def boom(d): return hit()
def creak(d):
    d = d or 1.4; n = int(d * SR); f = wobble(n, 6, 28, 130) * (1 + 0.5 * np.arange(n) / n); ph = np.cumsum(f) / SR; p = np.diff(np.floor(ph), prepend=0) * rg.uniform(0.5, 1.2, n)
    return sum(a * res(p, q, b) / 1 for q, b, a in ((430, 50, 1), (870, 70, 1), (1480, 90, 0.9), (2350, 140, 0.7), (3300, 200, 0.4))) * np.sin(np.pi * np.arange(n) / n) ** 0.5
def voiced(f0, forms, rough=0.3, air=0.15):  # a throat: pulses + breath through formants
    n = len(f0); f = f0 * (1 + rough * 0.12 * rg.standard_normal(n).cumsum() / np.sqrt(np.arange(n) + 1) / 3) * (1 + rough * 0.18 * wobble(n, 45, -1, 1)); s = saw(f); s = s * (1 - rough * 0.6 * (np.mod(np.cumsum(f / 2) / SR, 1) < 0.5)) + air * rg.standard_normal(n)
    return sum(a * nrm(res(s, q, b)) for q, b, a in forms)
def scream(d):
    d = d or 1.9; n = int(d * SR); u = np.arange(n) / n; f = np.interp(u, (0, 0.1, 0.45, 0.8, 1), (520, 1050, 1290, 1130, 620)) * (1 + 0.025 * np.sin(TAU * 7.5 * u * d)); hi = voiced(f, ((1250, 180, 1), (2900, 260, 0.9), (4100, 400, 0.6)), 0.5, 0.35)
    lo = voiced(f * 0.21, ((480, 120, 1), (980, 160, 0.9), (2300, 300, 0.5)), 1.0, 0.4); x = np.tanh(2.6 * nrm(hi)) + 0.8 * np.tanh(2.5 * nrm(lo)); return x * np.interp(u, (0, 0.03, 0.75, 1), (0, 1, 0.8, 0))
def growl(d):
    d = d or 2; n = int(d * SR); u = np.arange(n) / n; x = voiced(wobble(n, 3, 42, 74), ((330, 90, 1), (690, 110, 1), (1350, 200, 0.7), (2600, 400, 0.35)), 1.1, 0.5); return np.tanh(2 * nrm(x)) * (0.55 + 0.45 * wobble(n, 13, 0, 1)) * np.sin(np.pi * u) ** 0.6
def breath(d):  # wet, close: in through the teeth, out through the throat
    o = np.zeros(int(2.6 * SR)); a = noise(0.9); b = noise(1.3); put(o, 0.7 * nrm(res(a, 1900, 700) + 0.7 * res(a, 3300, 900)) * np.sin(np.pi * tt(0.9) / 0.9) ** 1.5, 0)
    r = 0.55 + 0.45 * np.sin(TAU * np.cumsum(wobble(len(b), 4, 22, 34)) / SR); put(o, nrm(res(b, 620, 260) + 0.8 * res(b, 1250, 400) + 0.4 * res(b, 2600, 700)) * r * np.sin(np.pi * tt(1.3) / 1.3) ** 0.8, 1.0); return o
def whisper(d):
    d = d or 2; o = np.zeros(int((d + 0.4) * SR)); a = 0
    while a < d: l = rg.uniform(0.09, 0.24); x = noise(l); k = rg.integers(3); f = ((700, 1200), (350, 2300), (450, 900))[k]; put(o, (nrm(res(x, f[0] * 1.15, 200) + res(x, f[1] * 1.1, 260) + 0.5 * res(x, 3400, 700)) + (rg.random() < 0.4) * 0.6 * nrm(flt(x, 4200, 9000))) * np.sin(np.pi * tt(l) / l) * rg.uniform(0.4, 1), a); a += l * rg.uniform(0.7, 1.25)
    return o * np.sin(np.pi * np.arange(len(o)) / len(o)) ** 0.4
def crack(d):  # neck bones
    d = d or 0.9; o = np.zeros(int((d + 0.3) * SR)); a = 0
    while a < d: t = tt(0.12); put(o, rg.uniform(0.4, 1) * (flt(noise(0.12), 900, 7000) * np.exp(-t * 130) + 0.8 * modes((rg.uniform(600, 1100), rg.uniform(1500, 2300)), (60, 80), 0.12, 0.0005)), a); a += rg.choice([0.03, 0.05, 0.09, 0.2])
    return o
def clang(d, f=612, g=1.0): b = noise(2.2) * np.exp(-tt(2.2) * 220); return nrm(modes([f * k for k in (1, 1.52, 2.09, 2.83, 3.77, 4.9, 6.2)], (3.4, 4, 5, 6.5, 8, 11, 15), 2.2, 0.0006)) * g + 0.5 * nrm(flt(b, 1200, 9000)) + 0.35 * thump(120, 2.2)
def plate(d):  # a steel plate set down: touches twice
    o = np.zeros(int(2.4 * SR)); f = rg.uniform(560, 700); put(o, clang(0, f), 0); put(o, 0.45 * clang(0, f), 0.085); put(o, 0.2 * clang(0, f), 0.14); return o
def scrape(d):  # nails on steel
    d = d or 1.4; n = int(d * SR); x = rg.standard_normal(n); f = wobble(n, 5, 0.94, 1.07); k = np.cumsum(f) / SR; s = sum(a * np.sin(TAU * q * k + 2.2 * flt(x, None, 90) * 3) for q, a in ((2380, 1), (2467, 0.8), (3610, 0.6), (4720, 0.4))); return (nrm(s) * wobble(n, 26, 0.1, 1) + 0.7 * nrm(flt(x, 2500, 9000)) * wobble(n, 40, 0, 1)) * np.sin(np.pi * np.arange(n) / n) ** 0.6
def eat(d):  # wet chewing
    d = d or 1.6; o = np.zeros(int((d + 0.4) * SR)); a = 0
    while a < d:
        l = rg.uniform(0.16, 0.24); m = int(l * SR); c = (rg.random(m) < 0.012) * rg.standard_normal(m); x = 0.8 * nrm(res(noise(l), rg.uniform(500, 900), 300)) + 1.0 * nrm(sum(res(c, q, 180) for q in (900, 1700, 2900))); put(o, x[:m] * np.sin(np.pi * np.arange(m) / m) ** 0.7, a); a += l + rg.uniform(0.05, 0.13)
    return o
def howl(d): d = 3.4; n = int(d * SR); u = np.arange(n) / n; f = np.interp(u, (0, 0.2, 0.6, 1), (330, 610, 575, 390)) * (1 + 0.008 * np.sin(TAU * 5 * u * d)); p = TAU * np.cumsum(f) / SR; return flt((np.sin(p) + 0.45 * np.sin(2 * p) + 0.2 * np.sin(3 * p)) * np.sin(np.pi * u) ** 0.7, 250, 1500)
def thunder(d):
    t = tt(4.5); c = sum(np.where(t > a, np.exp(-np.maximum(0, t - a) * 16), 0) * g for a, g in ((0, 1), (0.07, 0.7), (0.19, 0.9), (0.34, 0.5))); return 0.9 * np.tanh(2 * flt(noise(4.5), 200, 4500) * c) + 1.3 * np.tanh(1.6 * flt(noise(4.5), 40, 420)) * np.exp(-t * 0.95) * wobble(len(t), 7, 0.35, 1)
def box(d):  # a broken wind-up toy: our own little tune, slightly flat, slowing down
    o = np.zeros(int(6 * SR)); a = 0
    for k, m in enumerate((76, 74, 71, 72, 69, 68, 71, 64)): f = 440 * 2 ** ((m - 69 + 12) / 12) * rg.uniform(0.985, 1.004); put(o, modes((f, f * 2.76, f * 5.4), (3.2, 7, 14), 1.8, 0.001) * rg.uniform(0.7, 1), a); a += 0.34 + 0.05 * k
    return o
def bells(fs, at, dec, d): o = np.zeros(int(d * SR)); [put(o, sum(np.sin(TAU * f * rg.uniform(0.99, 1.01) * tt(0.5)) for f in fs) * np.exp(-tt(0.5) * dec), a) for a in at]; return o
def rain(d): d = d or 5; n = int(d * SR); c = (rg.random(n) < 260 / SR) * rg.uniform(0.2, 1, n); return 0.5 * nrm(flt(noise(d), 700, 6500)) + 0.7 * nrm(res(c, 2300, 900) + res(c, 3900, 1300)) + 0.25 * nrm(flt(noise(d), 120, 420))
def fire(d): d = d or 4; n = int(d * SR); k = (rg.random(n) < 14 / SR).astype(float); return flt(noise(d), 150, 700) * wobble(n, 8, 0.3, 1) + flt(np.convolve(k, np.exp(-np.arange(500) / 70), 'same'), 900, 5000) * 1.4
def wind(d):  # howling through a gap in the door
    d = d or 5; n = int(d * SR); x = rg.standard_normal(n); B = 512; f = wobble(n, 0.55, 330, 900); o = np.zeros(n); zi = np.zeros((2, 2))
    for i in range(0, n, B):
        for k, (m, bw) in enumerate(((1, 60), (1.98, 130))): r = np.exp(-np.pi * bw / SR); y, zi[k] = lfilter([1 - r], [1, -2 * r * np.cos(TAU * f[i] * m / SR), r * r], x[i:i + B], zi=zi[k]); o[i:i + B] += y * (1, 0.5)[k]
    return nrm(o) * wobble(n, 0.8, 0.15, 1) + 0.3 * nrm(flt(x, 200, 1500)) * wobble(n, 0.6, 0.2, 1)
G = {'knock': (knock, .8), 'heart': (heart, .55), 'boom': (boom, .7), 'sting': (sting, .85), 'shock': (shock, .8), 'riser': (riser, .5), 'suck': (suck, .5), 'creak': (creak, .45), 'whisper': (whisper, .3), 'breath': (breath, .42), 'scream': (scream, .85), 'growl': (growl, .5), 'crack': (crack, .5), 'plate': (plate, .42), 'scrape': (scrape, .3), 'eat': (eat, .4), 'howl': (howl, .22), 'thunder': (thunder, .75), 'box': (box, .24), 'rain': (rain, .16), 'fire': (fire, .2), 'wind': (wind, .24),
     'payal': (lambda d: flt(bells((3100, 4170, 5230, 6170), (0, .1, .17, .31, .42, .55), 17, 1.2), 1500, 9000), .2), 'drip': (lambda d: bells((980, 1460), (0, .9), 22, 1.6), .25), 'bell': (lambda d: modes((196, 392.5, 523, 784, 1180), (1.2, 1.6, 2, 3, 5), 3.5), .4),
     'whoosh': (lambda d: flt(noise(.8), 250, 3200) * np.sin(np.pi * tt(.8) / .8) ** 2, .4), 'snap': (lambda d: flt(noise(.12), 700, 6000) * np.exp(-tt(.12) * 60), .5)}
LONG = ('rain', 'fire', 'wind'); SHOCK = ('sting', 'shock', 'scream')
if '--solo' in sys.argv:
    k = sys.argv[sys.argv.index('--solo') + 1]; wavfile.write(P / f'data/fx-{k}.wav', SR, (nrm(G[k][0](None)) * 30000).astype(np.int16)); sys.exit()
bad = [c['type'] for c in C if c['type'] not in G]
if bad: sys.exit('unknown sound: ' + ', '.join(sorted(set(bad))) + '\nknown: ' + ' '.join(G))
def pan(o, x, at, p=0.0):
    i = int(at * SR); x = x[:max(0, N - i)]
    if i >= 0 and len(x): o[i:i + len(x), 0] += x * (1 - p); o[i:i + len(x), 1] += x * (1 + p)
near, far, amb = np.zeros((N, 2)), np.zeros((N, 2)), np.zeros((N, 2))
for c in C:
    ty = c['type']; f, g = G[ty]; x = nrm(f(c.get('len'))) * g * c['gain']
    if ty in LONG: k = min(len(x) // 2, int(.35 * SR)); x[:k] *= np.linspace(0, 1, k); x[-k:] *= np.linspace(1, 0, k)
    pan(amb if ty in LONG else near, x, c['t'], 0 if ty in SHOCK + ('heart', 'boom', 'suck') else rg.uniform(-.3, .3))
    if ty not in LONG + ('heart',): pan(far, x * (.8 if ty in ('howl', 'box', 'thunder', 'whisper') else .4), c['t'])
# ---------- voice ----------
vo = np.zeros(N); vf = P / 'data/voice.wav'
if vf.exists() and '--no-voice' not in sys.argv: _, v = wavfile.read(vf); v = v.astype(np.float64) / 32768; vo[:min(N, len(v))] = v[:N]
def whispered(x):  # the same words without a throat: the voice's own filter shape, driven by noise
    y = resample_poly(x, 1, 3); W, H, p = 600, 150, 26; w = np.hanning(W); o = np.zeros(len(y) + W); y = np.append(y[0], y[1:] - 0.9 * y[:-1])
    for i in range(0, len(y) - W, H):
        s = y[i:i + W] * w; r = np.correlate(s, s, 'full')[W - 1:W + p]
        if r[0] < 1e-7: continue
        r[0] *= 1.0005; a = solve_toeplitz(r[:-1], r[1:]); e = lfilter([1], np.r_[1, -a], rg.standard_normal(W)); o[i:i + W] += e * w * np.sqrt(r[0] / ((e * w) ** 2).sum())
    return resample_poly(o, 3, 1)
for a, b, at, g, kind in S.get('ghostvoice', []) if vo.any() else []:
    x = vo[int(a * SR):int(b * SR)].copy(); k = min(len(x) // 4, 900); x[:k] *= np.linspace(0, 1, k); x[-k:] *= np.linspace(1, 0, k)
    if kind == 'whisper': x = whispered(x)
    elif kind == 'low':  # the thing speaking under her
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f64le', '-ar', str(SR), '-ac', '1', '-i', '-', '-af', f'asetrate={int(SR * .68)},aresample={SR},atempo={1 / .68:.4f}', '-f', 'f64le', '-'], input=x.tobytes(), capture_output=True, check=True).stdout; x = np.tanh(3 * nrm(np.frombuffer(raw, np.float64)))
    x = nrm(x) * g
    for n, q in enumerate((1, .5, .25) if kind != 'low' else (1,)): pan(near if n == 0 and kind != 'echo' else far, x * q, at + n * .37, (0, .5, -.5)[n] if kind != 'low' else 0)
# ---------- score ----------
t = np.arange(N) / SR; mus = S.get('music', 'dread'); bed = np.zeros((N, 2)); ten = S.get('tension', [[0, .5], [T['duration'], 1]]); ten = np.interp(t, *zip(*ten))
if mus == 'dread':
    n0 = 277.18  # c# d g# : a minor second and a tritone that never resolve
    for ch in (0, 1):
        s = np.zeros(N)
        for k, (m, a) in enumerate(((1, 1), (1.0595, .8), (1.498, .5), (2.119, .45))):
            for _ in range(3): s += a * saw(n0 * m * (1 + rg.uniform(-.004, .004)) * (1 + .004 * wobble(N, 4.5, -1, 1))) * wobble(N, .35, .25, 1)
        s = flt(s, 230, 2100); hi = sum(np.sin(TAU * np.cumsum(f * (1 + .002 * wobble(N, 5, -1, 1))) / SR) * wobble(N, .4, 0, 1) for f in (2217, 2349, 3322))
        low = np.tanh(2.4 * (np.sin(TAU * (55 + ch * .2) * t) + .6 * np.sin(TAU * 58.3 * t))) * (.6 + .4 * np.sin(TAU * .09 * t)); pul = flt(rg.standard_normal(N), 220, 900) * (.5 + .5 * np.sin(TAU * .5 * t)) ** 3
        bed[:, ch] = nrm(s) * (.1 + .24 * ten) + nrm(hi) * .028 * ten + nrm(low) * (.05 + .07 * ten) + nrm(pul) * .05
elif mus != 'none':
    raw = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-stream_loop', '-1', '-i', mus, '-t', str(T['duration']), '-af', 'loudnorm=I=-20', '-ac', '2', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout, np.int16).reshape(-1, 2) / 32768; bed[:len(raw)] = raw[:N] * 0.5
# the silence before the scare
hush = np.ones(N)
for c in C:
    if c['type'] in SHOCK: k = c['t']; hush = np.minimum(hush, np.interp(t, (k - .75, k - .4, k - .02, k + .02), (1, .05, .05, 1)))
# ---------- space ----------
def ir(d, dec, lo, hi, s): x = np.random.default_rng(s).standard_normal(int(d * SR)) * np.exp(-tt(d) * dec); x = flt(x, lo, hi); return x / np.sqrt((x ** 2).sum())
hall = lambda x, g: np.stack([fftconvolve(x[:, ch], ir(2.8, 2.1, 220, 4200, 5 + ch))[:N] for ch in (0, 1)], 1) * g
room = np.stack([fftconvolve(vo, ir(.7, 8, 250, 5000, 9 + ch))[:N] for ch in (0, 1)], 1)
if vo.any(): duck = np.convolve(np.repeat(np.array(T['env']) > .1, SR // 30)[:N].astype(float), np.ones(9600) / 9600, 'same'); duck = np.pad(duck, (0, N - len(duck)))[:, None]
else: duck = 0
h = hush[:, None]; mix = vo[:, None] * 1.4 + .1 * room + bed * .85 * h * (1 - .5 * duck) + amb * h * (1 - .55 * duck) + (near + hall(far, .55)) * (1 - .55 * duck)
k = int(.5 * SR); mix[-k:] *= np.linspace(1, 0, k)[:, None]
# loud like the big channels, with a soft ceiling
rms = np.sqrt((mix[np.abs(mix).max(1) > .02] ** 2).mean()); mix *= .165 / rms; mix = np.where(np.abs(mix) > .6, np.sign(mix) * (.6 + .33 * np.tanh((np.abs(mix) - .6) / .33)), mix)
wavfile.write(P / 'data/mix.wav', SR, (mix * 32767).astype(np.int16)); print(f'data/mix.wav {N / SR:.1f}s, {len(C)} cues, voice: {"yes" if vo.any() else "no"}, music: {mus}')
