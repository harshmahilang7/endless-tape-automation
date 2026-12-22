"""script.json -> data/timeline.json (line times, caption times, mouth envelope).
  python engine/timeline.py                    planned times, from word counts (before the voice exists)
  python engine/timeline.py --voice audio.mp3  exact times from the recorded voice; also writes data/voice.wav
Run in the project folder. No speech model: pauses in the recording are matched to the script's words and punctuation."""
import json, re, subprocess, sys
from pathlib import Path
import numpy as np
sys.stdout.reconfigure(encoding='utf-8')
WPS = 2.15   # words per second while speaking; pauses are added on top (gives about 1.45 words/s overall, like the samples)
P = Path('.'); S = json.loads((P / 'script.json').read_text(encoding='utf-8')); LEAD, OUTRO = S.get('lead', 0.3), S.get('outro', 2.6)
VOICE = sys.argv[sys.argv.index('--voice') + 1] if '--voice' in sys.argv else None
MARK = re.compile(r'[ऀ-ःऺ-ॏ॑-ॗॢॣ!?,।.\-"“”\'…]')
wt = lambda w: len(MARK.sub('', w)) + 1.0
endp = lambda w: bool(re.search(r'[,।!?."”…]$', w))
lines = S['lines']; toks = [(w, i) for i, l in enumerate(lines) for w in l['text'].split() if re.search(r'\w', w)]
words, env = [], []

def plan():
    t = LEAD
    for k, (w, i) in enumerate(toks):
        d = (0.45 + 0.55 * wt(w) / 3.2) / WPS; words.append([w, i, t, t + d]); t += d
        last = k + 1 == len(toks) or toks[k + 1][1] != i
        t += 0.62 if re.search(r'(\.\.\.|…)["”]?$', w) else 0.42 if re.search(r'[।.!?]["”]?$', w) else 0.2 if endp(w) else 0
        if last: t += 0.25
    return words[-1][3]

def align(src):
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src], capture_output=True, text=True).stdout)
    pcm = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True).stdout, np.int16).astype(np.float32) / 32768
    hop = 160; r = np.sqrt(np.convolve(pcm ** 2, np.ones(480) / 480, 'same')[::hop] + 1e-12); db = 20 * np.log10(r + 1e-9); top = np.percentile(db, 95); loud = db > top - 32
    n = len(toks)
    for gap in (0.12, 0.16, 0.2, 0.26, 0.34, 0.45):   # merge short gaps until there are fewer pieces than words
        segs = []; i = 0; on = np.flatnonzero(np.diff(np.r_[0, loud.astype(int), 0]))
        for a, b in on.reshape(-1, 2) / 100:
            if segs and a - segs[-1][1] < gap: segs[-1][1] = b
            else: segs.append([a, b])
        segs = [q for q in segs if q[1] - q[0] > 0.09]
        if len(segs) <= 0.75 * n: break
    M = len(segs); pre = np.r_[0, np.cumsum([wt(w) for w, _ in toks])]
    if M > n: sys.exit(f'{M} pieces of speech but only {n} words: is this the right recording?')
    le = [k + 1 == n or toks[k + 1][1] != toks[k][1] for k in range(n)]; c = sum(b - a for a, b in segs) / pre[-1]
    for _ in range(3):
        best = np.full((M + 1, n + 1), np.inf); arg = np.zeros((M + 1, n + 1), int); best[0, 0] = 0
        for j in range(1, M + 1):
            d = segs[j - 1][1] - segs[j - 1][0]; g = segs[j][0] - segs[j - 1][1] if j < M else 1
            for i in range(j, n - (M - j) + 1):
                p = endp(toks[i - 1][0]); pen = 0 if i == n or p else (0.5 + 14 * max(0, min(g, 0.6) - 0.05)) * (0.5 if le[i - 1] else 1)
                if i < n and p and g < 0.12: pen += 0.6
                k = np.arange(j - 1, i); v = best[j - 1, k] + ((d - c * (pre[i] - pre[k])) / (0.12 + 0.12 * d)) ** 2 + pen; q = int(np.argmin(v)); best[j, i] = v[q]; arg[j, i] = k[q]
        cuts, i = [], n
        for j in range(M, 0, -1): cuts.append((arg[j, i], i)); i = arg[j, i]
        cuts.reverse(); c = float(np.median([(b - a) / (pre[y] - pre[x]) for (a, b), (x, y) in zip(segs, cuts)]))
    for (a, b), (x, y) in zip(segs, cuts):
        t = a
        for k in range(x, y): d = (b - a) * wt(toks[k][0]) / (pre[y] - pre[x]); words.append([toks[k][0], toks[k][1], t + LEAD, t + d + LEAD]); t += d
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-af', f'loudnorm=I=-16:TP=-1.5:LRA=11,adelay={int(LEAD * 1000)}', '-ac', '1', '-ar', '48000', 'data/voice.wav'], check=True)
    e = np.interp(np.arange(int((dur + LEAD) * 30)) / 30 - LEAD, np.arange(len(r)) / 100, r, left=0, right=0); env.extend(np.round(np.clip(e / np.percentile(r[loud], 85), 0, 1), 3).tolist())
    cost = best[M, n] / M; print(f'voice {dur:.1f}s, {M} pieces of speech, match cost {cost:.2f}' + ('  <- HIGH: the recording may not match the script; read data/words.txt' if cost > 4 else '  (good)'))
    return dur + LEAD

(P / 'data').mkdir(exist_ok=True)
if VOICE: endv = align(VOICE)
else:
    endv = plan(); rn = np.random.default_rng(3); env = [0.0] * int((endv + 1) * 30)
    for w, i, a, b in words:
        for f in range(int(a * 30), int(b * 30)): env[f] = float(round(0.25 + 0.75 * abs(np.sin(f * 0.9)) * rn.uniform(0.6, 1), 3))
syl = lambda w: max(1, len(re.findall(r'[aeiouy]+', w.lower())))
T = {'lines': [], 'caps': [], 'env': env}
for i, l in enumerate(lines):
    W = [w for w in words if w[1] == i]; T['lines'].append({'s': round(W[0][2], 3), 'e': round(W[-1][3], 3), 'who': l.get('who', 'narrator')})
    chunks = [c.strip() for c in l['cap'].split('|') if c.strip()]; n = [sum(syl(w) for w in c.replace('/', ' ').split()) for c in chunks]; tot = sum(n); cw = np.r_[0, np.cumsum([wt(w[0]) for w in W])]; cw = cw / cw[-1]; st = [W[0][2]]; acc = 0
    for q in n[:-1]: acc += q / tot; k = min(range(1, len(W)), key=lambda z: abs(cw[z] - acc) - (0.09 if endp(W[z - 1][0]) else 0)) if len(W) > 1 else 0; st.append(max(st[-1] + 0.3, W[k][2]))
    wc = [len(c.replace('/', ' ').split()) for c in chunks]  # same number of Roman and Hindi words: each caption starts exactly on its first spoken word
    if sum(wc) == len(W): st = [W[sum(wc[:k])][2] for k in range(len(chunks))]
    for k, c in enumerate(chunks): T['caps'].append({'s': round(st[k], 3), 'e': round(st[k + 1] if k + 1 < len(st) else W[-1][3] + 0.3, 3), 'text': '\n'.join(x.strip() for x in c.split('/')), 'who': l.get('who', 'narrator')})
for a, b in zip(T['caps'], T['caps'][1:]): a['e'] = min(a['e'], b['s'])
T['words'] = [[round(a, 3), round(b, 3), i, w] for w, i, a, b in words]
T['endAt'] = round(max(words[-1][3], endv if VOICE else 0) + 0.15, 3); T['duration'] = round(T['endAt'] + OUTRO, 3)
(P / 'data/timeline.json').write_text(json.dumps(T, ensure_ascii=False), encoding='utf-8')
(P / 'data/words.txt').write_text('\n'.join(f'{a:7.2f} {b:7.2f}  L{i:<3}{w}' for w, i, a, b in words), encoding='utf-8')
for i, q in enumerate(T['lines']): print(f"L{i:<3}{q['s']:6.2f}-{q['e']:6.2f}  {lines[i]['cap'].replace('*', '')}")
print(f"{len(toks)} words, total {T['duration']:.1f}s" + ('' if VOICE else '  (planned; the voice decides the real length)'))
