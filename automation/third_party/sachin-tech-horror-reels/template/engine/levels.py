"""how far the voice stands above music and effects (dB, 300-3400 Hz) on every line: aim for 8 or more"""
import json, os, sys, numpy as np
if not os.path.exists("data/voice.wav"): sys.exit("no voice in this project yet: run the voice step first")
from scipy.io import wavfile
from scipy.signal import butter, sosfilt
r, m = wavfile.read('data/mix.wav'); r2, v = wavfile.read('data/voice.wav'); T = json.load(open('data/timeline.json', encoding='utf-8')); s = butter(4, [300, 3400], 'band', fs=r, output='sos')
a, b = sosfilt(s, m.mean(1) / 32768), sosfilt(s, v / 32768)
for i, z in enumerate(T['lines']):
    q = slice(int(z['s'] * r), int(z['e'] * r)); x = b[q]; y = a[q][:len(x)]; x = x[:len(y)]; g = (x @ y) / (x @ x); d = 20 * np.log10(g * np.sqrt((x @ x) / ((y - g * x) @ (y - g * x)))); print(f'L{i:<3}{d:6.1f} dB' + ('   <- effects too loud here' if d < 6 else ''))
