#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""핵심 차트 SVG 생성: 연금저축 중도해지 − 일반계좌 차이(만원), 연 7%, 환급금 재투자.

pension_savings_sim.py 를 먼저 돌려 results.json 을 만든 뒤 저장소 루트에서:
    python research/pension_savings_before_house/make_chart.py
chart_diff_r7.svg 를 이 폴더에 다시 쓴다.
"""
import json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
data = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
grid = data["grid"]

W, H = 360, 250
L, R, T, B = 34, 240, 22, 206
YMIN, YMAX = -60, 90
xs = lambda n: L + (R - L) * (n / 10.0)
ys = lambda v: T + (YMAX - v) * (B - T) / (YMAX - YMIN)

COL_CORAL = "#D83E26"
COL_BLUE = "#2B60BF"
COL_INK = "#121C27"
COL_MUTED = "#536070"
COL_LINE = "#D5DBE2"

series = [
    ("C", COL_CORAL, "", "16.5% · 해외형", "#D83E26"),
    ("A", COL_BLUE, "", "16.5% · 국내형", "#2B60BF"),
    ("D", COL_CORAL, "5 3", "13.2% · 해외형", "#D83E26"),
    ("B", COL_BLUE, "5 3", "13.2% · 국내형", "#2B60BF"),
]

parts = []
parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="연 7퍼센트 수익률에서 보유 기간 1년에서 10년 사이 연금저축 중도해지와 일반계좌의 세후 최종액 차이. 16.5퍼센트 구간 국내주식형 ETF는 모든 기간 0원, 13.2퍼센트 구간 국내주식형은 마이너스, 해외주식형은 플러스이며 13.2퍼센트 구간 해외주식형은 4.2년에서 손익분기가 된다." style="display:block;width:100%;max-width:540px;height:auto;margin:6px auto 0;font-family:\'Noto Sans KR\',\'Apple SD Gothic Neo\',\'Malgun Gothic\',sans-serif;">')
parts.append('<title>연금저축 중도해지 − 일반계좌 세후 차이 (연 7%, 환급금 재투자)</title>')

# grid & y labels
for v in [-60, -30, 0, 30, 60, 90]:
    y = ys(v)
    stroke = COL_INK if v == 0 else COL_LINE
    dash = ' stroke-dasharray="2 3"' if v == 0 else ""
    parts.append(f'<line x1="{L}" y1="{y:.1f}" x2="{R}" y2="{y:.1f}" stroke="{stroke}" stroke-width="{0.9 if v==0 else 0.6}"{dash}/>')
    parts.append(f'<text x="{L-4}" y="{y+2.8:.1f}" font-size="8" fill="{COL_MUTED}" text-anchor="end">{(f"{v:+d}" if v != 0 else "0")}</text>')
parts.append(f'<text x="{L}" y="{T-8}" font-size="8.5" fill="{COL_MUTED}">연금저축 − 일반계좌 (만원)</text>')

# x axis ticks
for n in [1, 2, 3, 5, 7, 10]:
    x = xs(n)
    parts.append(f'<line x1="{x:.1f}" y1="{B}" x2="{x:.1f}" y2="{B+3}" stroke="{COL_INK}" stroke-width="0.7"/>')
    parts.append(f'<text x="{x:.1f}" y="{B+14}" font-size="8" fill="{COL_MUTED}" text-anchor="middle">{n}</text>')
parts.append(f'<text x="{R}" y="{H-4}" font-size="8.5" fill="{COL_MUTED}" text-anchor="end">보유 기간(년)</text>')

# lines
def points(key):
    rows = grid[key]["rows"]
    pts = []
    for n in range(0, 11):
        if n == 0:
            v = -0.165 * 600 if key == "B" else (-0.033 * 600 if key in ("B", "D") else 0.0)
            # n=0: A/C 0, B/D -19.8 (13.2% 구간만 -3.3%p * 600)
            v = 0.0 if key in ("A", "C") else -19.8
        else:
            v = rows[f"r7_n{n}"]["diff"] if n in [1, 2, 3, 5, 7, 10] else None
            if v is None:
                # 4, 6, 8, 9년은 해석식으로 계산
                r = 1.07 ** n
                c = 0.165 if key in ("A", "C") else 0.132
                tg = 0.0 if key in ("A", "B") else 0.154
                k = 1 - tg
                if key == "A":
                    v = 0.0
                elif key == "B":
                    v = -19.8 * r
                elif key == "C":
                    v = 0.12859 * 600 * (r - 1)
                else:
                    v = 0.100672 * 600 * r - 0.133672 * 600
        pts.append((n, v))
    return pts

for key, color, dash, label, lcol in series:
    pts = points(key)
    d = " ".join(("M" if i == 0 else "L") + f"{xs(n):.1f},{ys(v):.1f}" for i, (n, v) in enumerate(pts))
    da = f' stroke-dasharray="{dash}"' if dash else ""
    parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"{da}/>')

# BEP marker for D
gstar = 1.327797
nstar = math.log(gstar) / math.log(1.07)
parts.append(f'<circle cx="{xs(nstar):.1f}" cy="{ys(0):.1f}" r="2.6" fill="{COL_CORAL}" stroke="#FFFFFF" stroke-width="1"/>')
parts.append(f'<text x="{xs(nstar)-4:.1f}" y="{ys(0)-8:.1f}" font-size="8.2" font-weight="700" fill="{COL_CORAL}" text-anchor="end">손익분기 4.2년</text>')

# direct labels on right
end_labels = {
    "C": ("16.5% · 해외형", 74.62),
    "D": ("13.2% · 해외형", 38.62),
    "A": ("16.5% · 국내형", 0.0),
    "B": ("13.2% · 국내형", -38.95),
}
for key, (name, val) in end_labels.items():
    y = ys(val)
    col = COL_CORAL if key in ("C", "D") else COL_BLUE
    vtxt = f"+{val:.1f}" if val > 0 else (f"{val:.1f}" if val < 0 else "0.0")
    parts.append(f'<text x="{R+5}" y="{y-1:.1f}" font-size="8.2" font-weight="700" fill="{COL_INK}">{name}</text>')
    parts.append(f'<text x="{R+5}" y="{y+9:.1f}" font-size="9.5" font-weight="800" fill="{col}">{vtxt}</text>')

parts.append("</svg>")
svg = "\n".join(parts)
(HERE / "chart_diff_r7.svg").write_text(svg, encoding="utf-8")
print(svg[:400])
print("len", len(svg))
