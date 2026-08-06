# kiro 하이브리드 캘리브레이션 튜토리얼

kirocrew로 실행한 작업의 실제 kiro-cli 비용이 얼마였을지 추정하는 절차를
처음부터 끝까지 따라 한다. 왜 이 계산이 맞는지 궁금하면
`docs/kiro-calibration-methodology.md`를 함께 읽는다.

## 전제

- **token-stats 설치** — 아직 설치하지 않았다면 `README.md`의 "설치" 절을
  먼저 따른다.
- **kiro-cli 로그인 확인** — 터미널에서 아래 명령이 계정 정보를 출력하는지
  확인한다. 오류가 나면 `kiro-cli login`으로 다시 로그인한다.

  ```bash
  kiro-cli whoami
  ```

- **kirocrew 설치** — [kirocrew](https://github.com/kirodotdev/kirocrew)가
  설치돼 있고 `KIROCREW_HOME`(또는 기본값 `~/.kiro/crew`)이 접근 가능해야
  한다. kirocrew 자체의 설치 방법은 kirocrew 저장소 문서를 따른다.
- **run 원장 파일** — kiro-stats는 기존 계약상 `--ledger`(run_ledger.jsonl)가
  필수다. 이미 갖고 있지 않다면 `README.md`의 "Kiro 실험 실행 (kiro-run)"
  절을 따라 `kiro-run --dry-run ... --out out/kiro_run_ledger.jsonl`로 최소
  원장을 만들어 둔다(캘리브레이션 절 자체는 이 원장 내용과 조인하지 않는다 —
  선행 요건일 뿐이다).

## ① 작업을 턴으로 나눠 kirocrew에서 1~3회 실행

캘리브레이션은 "어느 턴이 어느 작업인지" 알아야 비율을 계산할 수 있다.
작업을 시작할 때마다 프롬프트 첫 줄에 아래 형식으로 단계를 echo하게
지시한다(`STAGE_BEGIN` 리터럴이 포함돼야 kiro-stats의 기본 마커 정규식이
인식한다).

```
이 작업을 시작하기 전에 먼저 아래 셸 명령을 실행해 단계를 표시해줘:

echo "MYTASK_STAGE_BEGIN <단계> GLOBAL"

그 다음 다음 작업을 진행해줘: <실제로 시킬 작업 설명>
```

예를 들어 "설계 → 구현 → 검증" 세 단계로 나눈 작업이면, kirocrew로 세
번(또는 한 세션 안에서 세 턴) 실행하며 매 단계 시작 시 마커를 다르게
찍는다.

```
echo "MYTASK_STAGE_BEGIN design GLOBAL"
echo "MYTASK_STAGE_BEGIN implement GLOBAL"
echo "MYTASK_STAGE_BEGIN verify GLOBAL"
```

턴 하나에 여러 작업을 섞지 않는다 — 작업을 바꿀 때마다 새 프롬프트(새
턴)로 시작해야 정확하게 분류된다(`docs/kiro-calibration-methodology.md`의
"한계" 참고).

**어떻게 실행하나 — 반드시 게이트웨이(대시보드) 경유여야 한다.** kirocrew의
사용량 원장은 게이트웨이 계층이 턴을 완료할 때 기록된다 — **`kirocrew chat`
CLI로 돌린 턴은 원장에 기록되지 않는다**(실측 확인). 따라서:

1. `kirocrew gateway` 로 게이트웨이를 띄운다(브라우저 대시보드가 열린다).
2. 대시보드에서 새 채팅 슬롯을 만들고(슬롯 이름을 기억해 둔다 — ③의
   `--slot` 값이다), 위 마커 프롬프트로 턴을 하나씩 보낸다.
3. 첫 셸 명령에서 승인(approve) 요청이 뜨면 "신뢰(trust)"를 선택한다 —
   승인하지 않으면 턴이 셸 승인 대기 상태로 멈춘 채 응답이 오지 않는다
   (헤드리스·무인 실행에서 흔한 함정이다).

실행이 끝나면 kirocrew 원장(`<KIROCREW_HOME>/usage/tokens/
YYYY-MM-DD.jsonl`)과 ACP 세션 파일(`~/.kiro/sessions/cli/<id>.jsonl`)이
남는다. 원장에 이번 슬롯의 레코드가 턴 수만큼 있는지 먼저 확인해 두면
③에서 헤매지 않는다.

## ② kiro-cli로 같은 작업을 1회 직접 실행

같은 작업을 이번엔 kirocrew 없이 `kiro-cli`로 직접 한 번 돌려 총 크레딧
실측값을 얻는다.

```bash
kiro-cli chat --no-interactive --trust-all-tools "<위와 동일한 작업 설명>"
```

`--trust-all-tools`(단축 `-a`)가 **필수**다 — 이 플래그 없이 헤드리스로
돌리면 kiro-cli가 셸 명령 실행을 거부해(`Command execute_bash is rejected`)
실제 작업이 수행되지 않고, footer의 크레딧도 거부 응답 비용일 뿐이라
캘리브레이션 총액으로 쓸 수 없다.

명령이 끝나면 stderr 마지막에 아래와 같은 footer 줄이 찍힌다. 이 값이
`--calibration-total`에 넣을 총액이다.

```
▸ Credits: 1.9924
```

## ③ kiro-stats 명령 실행

`--acp-sessions`(ACP 세션 디렉터리)와 `--slot`(kirocrew 원장에서 조인할
슬롯), 그리고 ②에서 읽은 총액을 `--calibration-total`로 넘긴다.
`--acp-session`으로 세션 id를 명시하면 자동 매칭보다 안전하다(아래 FAQ
참고).

```bash
.venv/bin/kiro-stats \
  --db ~/Library/Application\ Support/kiro-cli/data.sqlite3 \
  --ledger out/kiro_run_ledger.jsonl \
  --out out/kiro-stats.md --json out/kiro-stats.json \
  --acp-sessions ~/.kiro/sessions/cli \
  --acp-session <ACP_SESSION_ID> \
  --slot <SLOT_NAME> \
  --calibration-total 1.9924
```

- `<ACP_SESSION_ID>`는 `~/.kiro/sessions/cli/`에 있는 `.jsonl` 파일 이름에서
  확장자를 뺀 값이다.
- `<SLOT_NAME>`은 kirocrew 원장에서 이번 실행이 기록된 슬롯 이름이다.
  여기서 "kirocrew 원장"은 `--ledger`로 준 run 원장 파일과 **다른 파일**
  (`<KIROCREW_HOME>/usage/tokens/YYYY-MM-DD.jsonl`)이다 —
  모르면 `--slot unknown`처럼 임의 값을 넣어 한 번 실행해 본다. kiro-stats가
  exit 2와 함께 원장에 실제로 존재하는 슬롯 목록을 stderr로 알려준다
  (`--slot`을 아예 생략하면 "필수" 오류만 나오고 목록은 나오지 않는다).
- `--calibration-total`을 생략하면 구조(턴 수·credits(measured)·비율) 표만
  나오고 추정(calibrated) 열은 생략된다 — 총액 없이 구조만 보고 싶을 때
  쓴다.

## ④ 표 해석

`out/kiro-stats.md`의 "## kiro 하이브리드 캘리브레이션" 절에 아래 형태의
표가 렌더된다.

| 작업 | 턴 수 | credits(measured) | 비율 | kiro-cli 추정(calibrated) |
|---|---|---|---|---|
| design | 1 | 0.31 | 20% | 0.40 |
| implement | 1 | 1.37 | 55% | 1.10 |
| verify | 1 | 0.71 | 25% | 0.50 |
| unclassified | 0 | 0.00 | 0% | 0.00 |
| 합계 | 3 | 2.39 | 100% | 1.9924 |

- **`credits(measured)`** 열은 kirocrew 원장이 실제로 기록한 값이다 —
  이 실행 자체의 진짜 비용이며 추정이 아니다.
- **`kiro-cli 추정(calibrated)`** 열은 ②에서 읽은 총액을 비율로 나눈
  값이다 — **실측이 아니다.** "이 작업을 kirocrew 없이 kiro-cli로 직접
  했다면 대략 이 정도 크레딧이 들었을 것이다"라는 계산값이다.
- 행에 `⚠ 서브에이전트 포함` 표시가 있으면, 그 작업 턴 안에서 서브에이전트
  호출이 있었다는 뜻이다 — 서브에이전트 크레딧은 부모 턴에 합산돼 있어
  분리할 수 없다(방법론 문서의 "서브에이전트는 부모 턴 라벨을 물려받는
  근사다" 참고).
- `unclassified` 행이 전체 credits의 30%를 넘으면 리포트에 신뢰도 경고가
  함께 뜬다 — 아래 FAQ의 "unclassified가 많다" 항목을 본다.

## FAQ — 문제 해결

**조인이 exit 2로 실패한다 (수 불일치 / 후보 0건 / 후보 2건 이상)**

`--acp-session`을 명시했는데 그 세션의 Prompt 턴 수와 `--slot`이 가리키는
kirocrew 레코드 수가 다르면 exit 2다 — 세션 id나 슬롯 이름을 다시
확인한다. `--acp-session`을 생략해 자동 매칭을 쓰는 경우, 후보가 0건이면
"턴 수가 맞는 세션이 없다"거나 "시간 구간이 안 겹친다"는 뜻이고, 2건
이상이면 어느 세션인지 스스로 판단할 수 없다는 뜻이다 — stderr에 나열되는
후보의 세션 id·시간 창·턴 수를 보고 `--acp-session`으로 직접 지정한다.

캘리브레이션 절에 도달하기 전, `조인된 대화 0건: 모든 conversation_id가
SQLite에 없습니다`라는 **다른 exit 2**를 만날 수도 있다 — 이것은
캘리브레이션이 아니라 kiro-stats의 기본 조인(`--ledger`의 run 원장 ↔
`--db` 대화) 실패다. `--ledger` 파일의 `conversation_id`가 실제 그 DB에
존재하는 대화를 가리켜야 한다.

전제 절의 `kiro-run --dry-run`으로 만든 원장이라면 **이 오류는 반드시
난다** — dry-run은 실제 kiro-cli를 호출하지 않으므로(가짜 invoker) 원장의
`conversation_id`가 `null`로 남는다. 캘리브레이션 절은 이 원장 내용과
조인하지 않으므로(전제 절 참고), 원장 각 행의 `conversation_id`를 그 DB에
이미 존재하는 **아무 대화 id로나** 덮어써도 캘리브레이션 결과에는 영향이
없다. 존재하는 대화 id는 이렇게 뽑는다:

```bash
sqlite3 "<--db에 준 경로>" "SELECT conversation_id FROM conversations_v2 LIMIT 1"
```

뽑은 id를 원장 JSONL의 `"conversation_id": null` 자리에 넣으면 기본 조인이
통과한다. (실제 kiro 실험 분석까지 겸하려면 dry-run이 아닌 실 실행 원장을
쓰는 것이 정도다 — README의 kiro-run 절 참고.)

**unclassified 턴이 많다**

`STAGE_BEGIN` 마커를 찍지 않은 턴은 전부 `unclassified`로 잡힌다 — 다음
실행부터는 작업을 바꿀 때마다 ①의 echo 지시를 빠짐없이 넣는다. 이미 끝난
실행이라 다시 돌릴 수 없다면, 프로파일 TOML에 `[marker_sets]` rules를
선언해 도구 호출 패턴(명령·경로)만으로 사후 분류하는 방법도 있다 —
`docs/profile-schema.md`의 `[marker_sets]` 절과
`[segmentation] acp_marker_set` 키를 본다.

**`kiro-cli whoami`가 실패한다 / 로그인 만료**

`kiro-cli login`으로 다시 로그인한 뒤 `kiro-cli whoami`가 계정 정보를
출력하는지 재확인하고 나서 ①·②를 다시 실행한다. 로그인 만료 상태로
kirocrew를 실행하면 세션 파일과 원장 자체가 생기지 않거나 중간에 끊길 수
있다.
