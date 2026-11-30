#!/usr/bin/env python3
"""Spectres sonores du banc came libre (came gauche, id 105) : gains de la boucle de courant
d'origine (25/11, run 2), ÷ 2 et ÷ 4 (30/11). Chaque enregistrement est exprimé en dB au-dessus de
son propre fond (moteur à 0 A), pour pouvoir comparer des séances enregistrées à des niveaux
différents.

    python3 make_fig_spectres.py --orig audio_run2.m4a --half audio_gains_half.m4a \
        --quarter audio_gains_quarter.m4a --out fig_spectres_gains.png

Les audios (> 1 MiB) sont dans dash-reports/sim2real-logs/. Décalages audio − session :
run 2 +4,677 s, ÷ 2 −0,50 s, ÷ 4 −1,494 s (analyze.py, recalage sur le coup de SYNC).
"""
import argparse, os, subprocess, tempfile
import numpy as np, scipy.io.wavfile as wavfile, scipy.signal as sig
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt

SESSIONS = {
  'orig': dict(off=4.677, ref=(13.9, 18.9), span=(77, 175),
               title="25/11 — gains de courant d'origine (Kp_I 0,2067 / Ki_I 2398)",
               steps=[('A2d', 79.93, 94.93), ('A2e', 99.14, 114.14), ('A2f', 118.34, 126.05),
                      ('A2g', 130.25, 145.25), ('A3a', 149.46, 159.46), ('A3b', 163.66, 172.04)],
               press={'A2e': (104.6, 111.1), 'A2f': (123.3, 126.05), 'A2g': (135.3, 142.2), 'A3b': (165.0, 172.0)}),
  'half': dict(off=-0.50, ref=(1.5, 4.6), span=(11, 117),
               title='30/11 — gains de courant ÷ 2 (0,1034 / 1199)',
               steps=[('A2d', 13.91, 28.91), ('A2e', 33.12, 48.12), ('A2f', 52.32, 67.32),
                      ('A2g', 71.53, 86.53), ('A3a', 90.73, 100.73), ('A3b', 104.94, 114.94)],
               press={'A2e': (38.1, 45.1), 'A2f': (57.3, 64.3), 'A2g': (76.5, 83.5), 'A3b': (105.5, 114.9)}),
  'quarter': dict(off=-1.494, ref=(1.6, 4.6), span=(11, 117),
               title='30/11 — gains de courant ÷ 4 (0,0517 / 600)',
               steps=[('A2d', 13.91, 28.91), ('A2e', 33.11, 48.11), ('A2f', 52.32, 67.32),
                      ('A2g', 71.52, 86.52), ('A3a', 90.73, 100.73), ('A3b', 104.93, 114.93)],
               press={'A2e': (38.1, 45.1), 'A2f': (57.3, 64.3), 'A2g': (76.5, 83.5), 'A3b': (105.5, 114.9)}),
}
COLORS = {'orig': '#d62728', 'half': '#1f77b4', 'quarter': '#2ca02c'}
LABELS = {'orig': 'origine', 'half': '÷ 2', 'quarter': '÷ 4'}
STEP_TITLES = {'A2e': 'A2e  kp 50 / kd 0,1, appui', 'A2f': 'A2f  kp 50 / kd 5, appui',
               'A2g': 'A2g  kp 200 / kd 1, appui', 'A3b': 'A3b  kp 0 / kd 5, tourné'}


def load(path):
    if path.lower().endswith('.wav'):
        fs, x = wavfile.read(path)
    else:
        tmp = tempfile.NamedTemporaryFile(suffix='.wav', delete=False).name
        try:
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', path, '-ac', '1', '-ar', '48000', tmp], check=True)
        except (FileNotFoundError, subprocess.CalledProcessError):
            subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@48000', '-c', '1', path, tmp], check=True)
        fs, x = wavfile.read(tmp); os.unlink(tmp)
    x = x.astype(float)
    if x.ndim > 1:
        x = x.mean(axis=1)
    return fs, x / np.abs(x).max()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--orig', required=True); ap.add_argument('--half', required=True)
    ap.add_argument('--quarter', required=True); ap.add_argument('--out', default='fig_spectres_gains.png')
    a = ap.parse_args()
    paths = {'orig': a.orig, 'half': a.half, 'quarter': a.quarter}
    fig = plt.figure(figsize=(16, 14))
    gs = fig.add_gridspec(4, 4, height_ratios=[1, 1, 1, 1.1], hspace=.5, wspace=.25)
    spec = {}
    for r, key in enumerate(['orig', 'half', 'quarter']):
        c = SESSIONS[key]; fs, x = load(paths[key]); off = c['off']
        cut = lambda t0, t1: x[int((t0 + off) * fs):int((t1 + off) * fs)]
        fr, R = sig.welch(cut(*c['ref']), fs, nperseg=4096)
        a0, a1 = c['span']
        f, t, S = sig.spectrogram(cut(a0, a1), fs, nperseg=4096, noverlap=3072)
        D = 10 * np.log10(S / np.interp(f, fr, R)[:, None] + 1e-12)
        ax = fig.add_subplot(gs[r, :])
        pm = ax.pcolormesh(t + a0, f, D, shading='auto', vmin=0, vmax=60, cmap='magma')
        ax.set_yscale('log'); ax.set_ylim(150, 10000)
        ticks = [200, 500, 700, 1000, 1400, 2000, 2500, 5000, 7100, 10000]
        ax.set_yticks(ticks); ax.set_yticklabels(['200', '500', '700', '1k', '1,4k', '2k', '2,5k', '5k', '7,1k', '10k'])
        ax.set_ylabel('Hz (log)'); ax.set_title(c['title'], fontsize=11, loc='left')
        for n, s0, s1 in c['steps']:
            ax.axvline(s0, color='c', lw=.6)
            ax.text((s0 + s1) / 2, 8200, n, color='w', ha='center', fontsize=9, fontweight='bold')
        ax.set_xlim(a0, a1); ax.set_xlabel('temps de session mit_bench (s)')
        fig.colorbar(pm, ax=ax, pad=.01).set_label('dB au-dessus du fond')
        spec[key] = {}
        for n, (p0, p1) in c['press'].items():
            ff, P = sig.welch(cut(p0, p1), fs, nperseg=8192)
            spec[key][n] = (ff, 10 * np.log10(P / np.interp(ff, fr, R)))
    for j, n in enumerate(['A2e', 'A2f', 'A2g', 'A3b']):
        ax = fig.add_subplot(gs[3, j])
        for key in ['orig', 'half', 'quarter']:
            ff, d = spec[key][n]; ax.semilogx(ff, d, color=COLORS[key], lw=.8, label=LABELS[key])
        for v in (700, 1400, 2100, 7100):
            ax.axvline(v, color='k', lw=.4, ls=':')
        ax.set_xlim(150, 10000); ax.set_ylim(-10, 90); ax.set_title(STEP_TITLES[n], fontsize=10); ax.set_xlabel('Hz')
        if j == 0:
            ax.set_ylabel('dB au-dessus du fond (appui)')
        ax.legend(fontsize=8, loc='upper left')
    fig.suptitle('Came gauche libre (id 105), MIT : effet des gains de la boucle de courant sur le spectre sonore', fontsize=13)
    plt.savefig(a.out, dpi=80, bbox_inches='tight')
    print('wrote', a.out)


if __name__ == '__main__':
    main()
