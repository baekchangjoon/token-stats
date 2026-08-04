# Kiro 분석 리포트 (tool=kiro-stats)

- 과금모드: bedrock_token
- 세그먼테이션: mode=markers (라벨: measured)

## 원장 분석 (arm·role·stage·EP·char·credit)

| arm | credit(중앙값) | shared_chars | variable_chars | output_chars |
|---|---|---|---|---|
| flat_opus | — | 0 | 0 | 0 |

## 마커 분석 (단계·산출물유형)

- 파이프라인 run: 1

| 단계 | cost_usd | out_tokens |
|---|---|---|
| plan | 0.1005 | 300 |
| build | 0.71289 | 6200 |
| verify | 0.31599 | 600 |

| 산출물유형 | 건수 | chars |
|---|---|---|
| SQL | 1 | 800 |
| TestCode | 1 | 4200 |

## 한계 (limits)

| code | message |
|---|---|
| bedrock_region_surcharge_unmodeled | cross-region 리전 서차지 미반영(근사) |
| ep_cross_correction_disabled | --endpoints 미제공 — EP 교차보정 비활성 |
