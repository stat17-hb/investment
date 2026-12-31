#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""연금저축 중도해지 vs 일반계좌 세후 비교 시뮬레이션 (기준일 2026-12-31).

psystat "연금저축 중도해지, 세액공제 16.5%면 손해 없을까 — 600만원·10년 계산"의 숫자를 다시 계산한다.
실행 (저장소 루트에서):
    python research/pension_savings_before_house/pension_savings_sim.py

결과는 이 폴더의 results.json, data/pension_savings_sim_grid.csv 로 다시 쓴다.
차트(chart_diff_r7.svg)는 make_chart.py 가 results.json 을 읽어 만든다.

가정 요약
- 연금저축(세액공제 받은 납입분만)에 600만원을 거치 1회 납입, n년 뒤 전액 연금외수령(중도해지).
- 세액공제율 c: 16.5%(총급여 5,500만원 이하) 또는 13.2%(초과). 지방소득세 포함.
- 환급금 R = 600 * c. 납입 시점(t=0)에 받아 같은 수익률 r의 일반계좌에 재투자하거나 소비한다고 단순화.
- 운용수익률 r은 연 복리. 연금계좌 안에서는 과세이연(0%), 일반계좌는 마지막에 매매차익 과세.
- 기타소득세율 tau = 16.5%(지방소득세 포함): 해지 시 (세액공제 받은 납입액 + 운용수익) 전액에 과세.
- 손실(G<1)이면 일반계좌는 세금 0, 연금계좌는 시행령 제40조의3 ⑤에 따라 원금 미달액이 과세대상(세액공제분)에서
  먼저 차감되어 과세표준 = 계좌 잔액이 된다. 즉 토해낼 세금 = 16.5% * (600*G).
- 일반계좌 매매차익 세율 t_g: 국내주식형 ETF 0%, 해외주식형(국내상장) ETF 15.4%. 분배금 없음 가정.
- 환급금 재투자 계좌도 같은 상품(같은 t_g)에 넣는다.
"""
import json, math
from pathlib import Path

P = 600.0          # 만원
TAU = 0.165        # 연금외수령 기타소득세(지방세 포함)
C_LOW, C_HIGH = 0.165, 0.132
TG = {"국내주식형": 0.0, "해외주식형": 0.154}
RATES = [0.0, 0.04, 0.07, 0.10]
YEARS = [1, 2, 3, 5, 7, 10]
SCEN = [
    ("A", C_LOW, "국내주식형", "재투자"),
    ("B", C_HIGH, "국내주식형", "재투자"),
    ("C", C_LOW, "해외주식형", "재투자"),
    ("D", C_HIGH, "해외주식형", "재투자"),
    ("E", C_LOW, "국내주식형", "소비"),
    ("F", C_HIGH, "국내주식형", "소비"),
    ("G", C_LOW, "해외주식형", "소비"),
    ("H", C_HIGH, "해외주식형", "소비"),
]


def general_final(G, tg, P=P):
    """일반계좌 세후 최종액(만원). 손실 구간에서는 과세 없음."""
    if G >= 1.0:
        return P + (P * G - P) * (1.0 - tg)
    return P * G


def pension_final(G, c, tg, mode, P=P):
    """연금저축 중도해지 세후 최종액(만원) + 받은 환급금의 최종 가치 포함."""
    R = P * c
    if G >= 1.0:
        clawback = TAU * P * G                       # 세액공제분 원금 + 운용수익 전액
        refund_end = R * (1.0 + (G - 1.0) * (1.0 - tg)) if mode == "재투자" else R
    else:
        clawback = TAU * P * G                       # 손실 먼저 과세대상에서 차감 → 과표 = 계좌 잔액
        refund_end = R * G if mode == "재투자" else R  # 손실이면 일반계좌도 세금 없음
    return P * G - clawback + refund_end


def diff(G, c, tg, mode, P=P):
    return pension_final(G, c, tg, mode, P) - general_final(G, tg, P)


def bep_growth(c, tg, mode):
    """차이(G) = P*(A*G - B) (G>=1 구간)의 해를 분류한다.
    - wash: 모든 G에서 정확히 0
    - always_win: G>1이면 항상 양수(1에서 0)
    - root: G*>1에서 부호 전환(그보다 길면 이득)
    - at_one: G=1에서만 0, G>1이면 손실(수익이 나면 항상 손해)
    - root_loss: G<1(손실)에서만 이득, G>1이면 손실
    - never: 모든 G>0에서 손실
    """
    k = 1.0 - tg
    if mode == "재투자":
        A = (1.0 - TAU) - (1.0 - c) * k
        B = (1.0 - c) * (1.0 - k)
    else:  # 소비
        A = (1.0 - TAU) - k
        B = 1.0 - c - k
    if abs(A) < 1e-12:
        if abs(B) < 1e-12:
            return {"type": "wash", "G": None}
        return {"type": "never", "G": None}
    g = B / A
    if A > 0:
        if g <= 1.0 + 1e-12:
            return {"type": "always_win", "G": 1.0}
        return {"type": "root", "G": g}
    # A < 0: G가 커질수록 불리
    if g >= 1.0 - 1e-12:
        return {"type": "at_one_loss", "G": 1.0}
    if 0 < g < 1.0:
        return {"type": "root_loss", "G": g}
    return {"type": "never", "G": None}


def bep_years(info, r):
    """연 수익률 r일 때 손익분기 보유 기간(년). inf=없음/0%=제외."""
    t = info["type"]
    if t == "wash":
        return float("inf")  # 차이 0(이득도 손해도 아님)
    if t in ("never", "at_one_loss"):
        return float("inf")
    if t == "always_win":
        return 0.0 if r > 0 else float("inf")
    if t == "root_loss":
        return float("inf")  # 양의 수익률로는 도달 불가
    if t == "root":
        if r <= 0:
            return float("inf")
        return math.log(info["G"]) / math.log(1 + r)
    return float("inf")


def main():
    out = {"assumptions": {
        "P_manwon": P, "tau_yngeum_exit": TAU, "c": [C_LOW, C_HIGH], "tg": TG,
        "rates": RATES, "years": YEARS, "기준일": "2026-12-31"}}

    # 1) 전체 그리드
    grid = {}
    for key, c, prod, mode in SCEN:
        tg = TG[prod]
        rows = {}
        for r in RATES:
            for n in YEARS:
                G = (1 + r) ** n
                rows[f"r{int(r*100)}_n{n}"] = {
                    "G": round(G, 6),
                    "general": round(general_final(G, tg), 2),
                    "pension": round(pension_final(G, c, tg, mode), 2),
                    "diff": round(diff(G, c, tg, mode), 2),
                }
        grid[key] = {"c": c, "product": prod, "mode": mode, "tg": tg, "rows": rows}
    out["grid"] = grid

    # 2) r=7% 핵심 표 (A~D)
    main_table = {}
    for key, c, prod, mode in SCEN[:4]:
        tg = TG[prod]
        main_table[key] = [round(diff((1.07) ** n, c, tg, mode), 2) for n in YEARS]
    out["main_table_r7"] = {"years": YEARS, "diff": main_table}

    # 3) 소비 vs 재투자 (r=7%)
    consumed_table = {}
    for c, label in [(C_LOW, "16.5%"), (C_HIGH, "13.2%")]:
        for prod in ["국내주식형", "해외주식형"]:
            tg = TG[prod]
            consumed_table[f"{label}_{prod}"] = {
                "재투자": [round(diff((1.07) ** n, c, tg, "재투자"), 2) for n in YEARS],
                "소비": [round(diff((1.07) ** n, c, tg, "소비"), 2) for n in YEARS],
            }
    out["consumed_vs_reinvest_r7"] = {"years": YEARS, "rows": consumed_table}

    # 4) BEP
    bep = {}
    for key, c, prod, mode in SCEN:
        tg = TG[prod]
        info = bep_growth(c, tg, mode)
        by_rate = {}
        for r in RATES:
            y = bep_years(info, r)
            if y is None:
                by_rate[str(r)] = "none"
            elif y == float("inf"):
                by_rate[str(r)] = "inf"
            else:
                by_rate[str(r)] = round(y, 2)
        bep[key] = {"c": c, "product": prod, "mode": mode, "type": info["type"],
                    "G_star": None if info["G"] is None else round(info["G"], 6), "years": by_rate}
    out["bep"] = bep

    # 5) 손실 구간 (누적 -20%, -40%)
    loss = {}
    for Gl, label in [(0.8, "-20%"), (0.6, "-40%")]:
        row = {}
        for key, c, prod, mode in SCEN:
            tg = TG[prod]
            row[key] = {
                "general": round(general_final(Gl, tg), 2),
                "pension": round(pension_final(Gl, c, tg, mode), 2),
                "diff": round(diff(Gl, c, tg, mode), 2),
            }
        # 예시: 16.5% 국내 재투자: 계좌잔액, 기타소득세, 실수령
        V = P * Gl
        row["example_16.5_domestic"] = {
            "account_value": round(V, 2), "clawback": round(TAU * V, 2),
            "after_tax_withdraw": round(V * (1 - TAU), 2),
            "refund": round(P * C_LOW, 2),
            "refund_after_same_return": round(P * C_LOW * Gl, 2),
        }
        loss[label] = row
    out["loss"] = loss

    # 6) 55세 이후 연금수령(분리과세 5.5%) vs 중도해지: r=7%, n=10
    G10 = 1.07 ** 10
    pen_rate = 0.055
    keep = {}
    for key, c, prod, mode in SCEN[:4]:
        tg = TG[prod]
        R = P * c
        refund_end = R * (1 + (G10 - 1) * (1 - tg))
        keep[key] = {
            "break_now": round(pension_final(G10, c, tg, "재투자"), 2),
            "keep_to_pension": round(P * G10 * (1 - pen_rate) + refund_end, 2),
            "general": round(general_final(G10, tg), 2),
            "gain_vs_break": round(P * G10 * (1 - pen_rate) + refund_end - pension_final(G10, c, tg, "재투자"), 2),
            "gain_vs_general": round(P * G10 * (1 - pen_rate) + refund_end - general_final(G10, tg), 2),
        }
    out["keep_to_pension_r7_n10"] = keep

    # 7) 적립식 보조 비교: 매년 초 600만원, n년 납입 후 n년 말 전액 해지 (각 납입분이 vintages)
    #    각 연도 납입분의 G_i = (1+r)^(n-i), i=1..n. 환급금은 매년 납입 시점에 받아 같은 상품에 재투자.
    def annual_diff(c, tg, mode, r, n):
        return sum(diff((1 + r) ** (n - i), c, tg, mode) for i in range(1, n + 1))

    annual = {}
    annual_bep = {}
    for key, c, prod, mode in SCEN[:4]:
        tg = TG[prod]
        for r in [0.04, 0.07, 0.10]:
            vals = {}
            for n in [3, 5, 7, 10]:
                vals[str(n)] = round(annual_diff(c, tg, mode, r, n), 2)
            annual[f"{key}_r{int(r*100)}"] = vals
            first_pos = None
            for n in range(1, 31):
                if annual_diff(c, tg, mode, r, n) > 1e-9:
                    first_pos = n
                    break
            annual_bep[f"{key}_r{int(r*100)}"] = first_pos
    out["annual_contribution"] = annual
    out["annual_contribution_bep_year"] = annual_bep

    # 8) 환급금 1년 지연 민감도: 환급금이 1년 늦게 들어와 (G/(1+r))만큼 성장한다고 볼 때 차이 변화 (r=7%)
    delay = {}
    for key, c, prod, mode in SCEN[:4]:
        if mode != "재투자":
            continue
        tg = TG[prod]
        row = {}
        for n in [3, 5, 10]:
            G = 1.07 ** n
            R = P * c
            base = diff(G, c, tg, mode)
            delayed = (P * G * (1 - TAU) + R * (G / 1.07) if tg == 0 and G >= 1 else
                       P * G * (1 - TAU) + R * (1 + (G / 1.07 - 1) * (1 - tg))) - general_final(G, tg)
            row[str(n)] = {"base": round(base, 2), "delayed_1y": round(delayed, 2),
                           "delta": round(delayed - base, 2)}
        delay[key] = row
    out["refund_delay_1y_r7"] = delay

    # 9) 검산: 독립적 현금흐름 계산으로 몇 개 케이스 재계산
    checks = []
    # (a) 16.5% 국내 7% 5년: 완전 상쇄 항등식
    G = 1.07 ** 5
    a = diff(G, 0.165, 0.0, "재투자")
    checks.append(("A 상쇄 항등식 r7 n5", round(a, 10), abs(a) < 1e-9))
    # (b) 직접 계산: 13.2% 해외 7% 10년
    G = 1.07 ** 10
    R = 600 * 0.132
    acct = 600 * G
    tax = 0.165 * acct
    after = acct - tax
    refund = R * (1 + (G - 1) * 0.846)
    pen = after + refund
    gen = 600 + (600 * G - 600) * 0.846
    checks.append(("D 직접계산 r7 n10", round(pen - gen, 4), abs(pen - gen - diff(G, 0.132, 0.154, "재투자")) < 1e-9))
    # (c) BEP 검산: 13.2% 해외 G*=B/A → 해당 G에서 diff 0
    info = bep_growth(0.132, 0.154, "재투자")
    d0 = diff(info["G"], 0.132, 0.154, "재투자")
    checks.append(("D BEP 검산", round(d0, 10), abs(d0) < 1e-9))
    # (d) 7% 4.192년에서 diff≈0 (연 단위 이산 근사는 4년/5년 사이 부호 확인)
    y = bep_years(info, 0.07)
    d4 = diff(1.07 ** 4, 0.132, 0.154, "재투자")
    d5 = diff(1.07 ** 5, 0.132, 0.154, "재투자")
    checks.append(("D BEP 4.19년 부호전환", f"y={y:.3f}, n4={d4:.2f}, n5={d5:.2f}", d4 < 0 < d5))
    # (e) 손실 구간: 13.2% 국내 -20% → -3.3% * 480
    dloss = diff(0.8, 0.132, 0.0, "재투자")
    checks.append(("B 손실 -20%", round(dloss, 4), abs(dloss - (-0.033 * 480)) < 1e-9))
    out["checks"] = [{"name": c[0], "value": c[1], "pass": bool(c[2])} for c in checks]

    outdir = Path(__file__).resolve().parent
    (outdir / "results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    # CSV (전체 그리드)
    lines = ["scenario,c,product,mode,rate,years,G,general,pension,diff"]
    for key, c, prod, mode in SCEN:
        for r in RATES:
            for n in YEARS:
                row = grid[key]["rows"][f"r{int(r*100)}_n{n}"]
                lines.append(f"{key},{c},{prod},{mode},{r},{n},{row['G']},{row['general']},{row['pension']},{row['diff']}")
    (outdir / "data").mkdir(exist_ok=True)
    (outdir / "data" / "pension_savings_sim_grid.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 콘솔 요약
    print("== r=7% 차이(연금-일반, 만원), 환급 재투자 ==")
    print("기간", YEARS)
    for k, v in main_table.items():
        print(k, SCEN[[s[0] for s in SCEN].index(k)][1:], v)
    print("\n== BEP ==")
    for k, v in bep.items():
        print(k, v["c"], v["product"], v["mode"], v["type"], v["G_star"], v["years"])
    print("\n== 소비 vs 재투자 r=7% ==")
    for k, v in consumed_table.items():
        print(k, "재투자", v["재투자"], "소비", v["소비"])
    print("\n== 손실 ==")
    for Gl, row in loss.items():
        print(Gl, {k: row[k]["diff"] for k in ["A", "B", "C", "D", "E", "F", "G", "H"]}, row["example_16.5_domestic"])
    print("\n== 연금수령(5.5%) r7 n10 ==")
    for k, v in keep.items():
        print(k, v)
    print("\n== 적립식 차이(만원) ==")
    for k, v in annual.items():
        print(k, v)
    print("\n== 적립식 손익분기(첫 이득 연차) ==")
    print(annual_bep)
    print("\n== 환급 1년 지연 ==")
    for k, v in delay.items():
        print(k, v)
    print("\n== 검산 ==")
    for c in out["checks"]:
        print(c)


if __name__ == "__main__":
    main()
