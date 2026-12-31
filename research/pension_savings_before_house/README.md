# 연금저축 중도해지, 세액공제 16.5%면 손해 없을까 — 600만원·10년 계산

psystat 글 [연금저축 중도해지, 세액공제 16.5%면 손해 없을까 — 600만원·10년 계산](https://psystat.tistory.com/249)의 숫자를 다시 계산하는 코드다.

## 실행

저장소 루트에서:

```bash
python research/pension_savings_before_house/pension_savings_sim.py   # 192개 조합 계산 → results.json, data/pension_savings_sim_grid.csv
python research/pension_savings_before_house/make_chart.py            # results.json을 읽어 chart_diff_r7.svg 생성
```

표준 라이브러리만 쓴다(별도 설치 필요 없음). `pension_savings_sim.py`는 계산 결과를 이 폴더의 `results.json`과 `data/pension_savings_sim_grid.csv`에 다시 쓰고, 콘솔에는 요약과 검산 결과를 출력한다. 글을 쓸 때 나온 결과는 `results.json`에 있다. 기준일은 2026-12-31.

## 데이터

- `data/pension_savings_sim_grid.csv`: 시나리오 8가지(A~H) × 연 수익률 4가지 × 기간 6가지 = 192개 조합의 계산 결과(입력 데이터가 아니라 `pension_savings_sim.py`의 출력 표). 열은 `scenario,c,product,mode,rate,years,G,general,pension,diff`.
- 외부 가격 데이터는 쓰지 않는다. 모든 값은 아래 가정으로 계산한 이론값이다.
- `chart_diff_r7.svg`: 연 7%·환급금 재투자에서 보유 기간별 `연금저축 − 일반계좌` 차이(만원). `make_chart.py`가 `results.json`으로 만든다.

시나리오 코드:

| 코드 | 세액공제율 | 일반계좌 상품 | 환급금 |
|---|---|---|---|
| A | 16.5% | 국내주식형 ETF (매매차익 0%) | 재투자 |
| B | 13.2% | 국내주식형 ETF | 재투자 |
| C | 16.5% | 해외주식형 ETF (매매차익 15.4%) | 재투자 |
| D | 13.2% | 해외주식형 ETF | 재투자 |
| E | 16.5% | 국내주식형 ETF | 소비 |
| F | 13.2% | 국내주식형 ETF | 소비 |
| G | 16.5% | 해외주식형 ETF | 소비 |
| H | 13.2% | 해외주식형 ETF | 소비 |

## 계산 방법

| 항목 | 내용 |
|---|---|
| 납입 | 연금저축에 600만원을 처음 한 번 납입(거치). IRP를 합친 900만원이면 같은 비율 |
| 세액공제 | 16.5%(총급여 5,500만원 이하, 99.0만원) 또는 13.2%(초과, 79.2만원), 지방소득세 포함 |
| 수익률·기간 | 연 복리 0%, 4%, 7%, 10% / 1·2·3·5·7·10년 |
| 연금계좌 | 운용 중 과세 없음(과세이연). 해지 시 계좌 잔액 전액에 기타소득세 16.5%(지방세 포함) |
| 일반계좌 | 국내주식형 ETF 매매차익 0%, 해외주식형(국내상장) ETF 매매차익 15.4%. 손실이면 세금 0% |
| 환급금 | 납입 시점에 받는다고 단순화. 같은 ETF에 재투자하거나 소비 |
| 손실 구간 | 계좌 잔액이 원금보다 작으면 과세표준은 잔액(소득세법 시행령 제40조의3 제5항) |
| 제외 | 수수료, 증권거래세(ETF 면제), 분배금, 금융소득종합과세, 과표기준가와 매매차익의 차이, 환급 지연 |

계산식 (`G = (1 + r)^n`, `c` = 세액공제율, `t_g` = 일반계좌 매매차익 세율):

```
일반계좌                  = 600 × [1 + (G − 1) × (1 − t_g)]
연금저축(환급 재투자)     = 600 × G × (1 − 0.165) + 600 × c × [1 + (G − 1) × (1 − t_g)]
연금저축(환급 소비)       = 600 × G × (1 − 0.165) + 600 × c
차이                      = 연금저축 − 일반계좌
손실(G < 1)이면 일반계좌  = 600 × G, 연금저축 = 600 × G × (1 − 0.165) + 환급금의 최종 가치
```

결과 키 (`results.json`):

- `grid`: 192개 조합 전체. 각 조합의 `general`, `pension`, `diff`(만원)
- `main_table_r7`: 연 7%일 때 A~D의 기간별 차이(글 표 1·2)
- `consumed_vs_reinvest_r7`: 환급금 소비 vs 재투자 비교
- `bep`: 손익분기 누적 수익률 `G_star`와 수익률별 손익분기 보유 기간(년). `type`이 `wash`면 모든 기간 차이 0, `root`면 `G_star`에서 부호가 바뀜
- `loss`: 누적 −20%, −40% 손실 구간의 세후 금액과 기타소득세 예시
- `keep_to_pension_r7_n10`: 55세 이후 연금수령(분리과세 5.5%)과 중도해지 비교(연 7%·10년)
- `annual_contribution`, `annual_contribution_bep_year`: 매년 600만원씩 적립식으로 납입 후 해지(글 표 B)와 첫 이득 연차
- `refund_delay_1y_r7`: 환급금이 1년 늦게 들어오는 경우의 차이 변화
- `checks`: 검산 5건(상쇄 항등식, 직접계산, BEP, 부호전환, 손실 구간). 모두 `pass: true`여야 한다

## 세법 근거와 출처 (2026-12-31 확인)

- 소득세법 제59조의3(연금계좌세액공제): 연금저축 600만원, IRP 합산 900만원, 공제율 15%·12%(지방세 포함 16.5%·13.2%) — [국가법령정보센터](https://www.law.go.kr/LSW/lsLinkProc.do?efYd=20260101&joNo=005903&lsNm=%EC%86%8C%EB%93%9D%EC%84%B8%EB%B2%95&mode=11)
- 소득세법 제20조의3(연금소득): 세액공제 받은 납입액과 운용수익이 연금외수령 과세대상 — [국가법령정보센터](https://www.law.go.kr/LSW/lsLinkProc.do?efYd=20260101&joNo=002003&lsNm=%EC%86%8C%EB%93%9D%EC%84%B8%EB%B2%95&mode=11)
- 소득세법 제129조(원천징수세율): 연금외수령 기타소득 15%(지방세 포함 16.5%), 연금소득세율 — [국가법령정보센터](https://www.law.go.kr/LSW/lsLinkProc.do?efYd=20260101&joNo=012900&lsNm=%EC%86%8C%EB%93%9D%EC%84%B8%EB%B2%95&mode=11)
- 소득세법 시행령 제40조의3(연금계좌의 인출순서 등): 과세제외금액 우선 인출, 손실 시 반대 순서 차감 — [국가법령정보센터](https://www.law.go.kr/LSW/lsLinkProc.do?joNo=004003&lsNm=%EC%86%8C%EB%93%9D%EC%84%B8%EB%B2%95+%EC%8B%9C%ED%96%89%EB%A0%B9&mode=11)
- 소득세법 시행령 제20조의2(부득이한 인출): 요양, 천재지변, 사망·해외이주, 재난 입원, 개인회생·파산 등 — [국가법령정보센터](https://www.law.go.kr/LSW/lsLinkProc.do?efYd=20260101&joNo=002002&lsNm=%EC%86%8C%EB%93%9D%EC%84%B8%EB%B2%95+%EC%8B%9C%ED%96%89%EB%A0%B9&mode=11)
- IRP 중도인출 사유(무주택자 주택구입 등): 근로자퇴직급여보장법 시행령 제14조. 세법상 부득이한 사유가 아니다 — [금융감독원 통합연금포털](https://www.fss.or.kr/fss/main/contents.do?menuNo=201003), [연금저축 안내](https://www.fss.or.kr/fss/main/contents.do?menuNo=200978)
- 연금소득세율(2026): 70세 미만 5%(5.5%), 70~80세 4%(4.4%), 80세 이상 3%(3.3%), 종신계약 3%(3.3%, 2026년 지급분부터) — [국세청 세율 안내](https://www.nts.go.kr/nts/cm/cntnts/cntntsView.do?cntntsId=7888&mi=2312), [2026년 개정세법 해설](https://www.nts.go.kr/comm/nttFileDownload.do?fileKey=617843548eff58cc011fa6db00da4cf8)
- ETF 과세: 국내주식형 매매차익 비과세(분배금 15.4%), 그 외 국내상장 ETF 매매차익 15.4% — [한국거래소 ETF 세금제도](https://regulation.krx.co.kr/contents/RGL/03/03060105/RGL03060105.jsp), [전국투자자교육협의회](https://www.kcie.or.kr/guide/3/18/web_view?content_idx=900)
- ISA: 3년 의무보유, 일반형 200만원·서민형 400만원 비과세, 초과분 9.9% 분리과세, 만기 60일 내 연금 전환 시 10%(최대 300만원) 추가 세액공제 — [신한은행 ISA 안내](https://solgit.shinhan.com/sc26100001.html)
- 2027-01-01 시행 소득세법 제59조의3: 청년 퇴직연금(IRP) 납입분 15% 우대 신설(2026-12-22 공포) — [국가법령정보센터](https://www.law.go.kr/LSW/lsLinkProc.do?chrClsCd=010202&efYd=20270101&joNo=005903&lsNm=%EC%86%8C%EB%93%9D%EC%84%B8%EB%B2%95&mode=11)

이 글은 2026년 12월 31일 기준 세법과 공개 자료로 계산한 분석이며 투자 권유가 아니다. 과거 기록일 뿐이며 특정 상품을 사거나 팔라는 뜻이 아니다.
