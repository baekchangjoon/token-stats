"""examples/demo 합성 데이터 생성기 — generalization REQ-015/017.

결정성: 시드 고정 PRNG로 UUID를 만들고(uuid.uuid4 금지 — os.urandom 기반),
타임스탬프는 상수 기점에서 증분. 재실행 결과는 커밋본과 byte 동일해야 한다.

산출: run 3개(solo-n3-r1/r2 — 단일 세션 arm, team-n3-r1 — 서브에이전트 arm)의
transcript.jsonl(+서브에이전트 파일), endpoints.json, 합성 SUT 소스 트리,
run_ledger.jsonl(tokenstats.core.ledger_gen.generate_rows로 산출 — 수기 원장 금지).

`--out`으로 생성 위치를 바꿀 수 있다(기본값은 이 스크립트 자신의 디렉터리,
즉 examples/demo/ 자기 자리 — 결정성 테스트가 임시 경로로 재생성해 diff한다).
"""
import argparse
import json
import random
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from tokenstats.core.ledger_gen import generate_rows  # noqa: E402

RNG = random.Random(20260729)
T0 = 1800000000  # 고정 기점 epoch
MODEL = "claude-sonnet-4-5-20260101"


def _uuid() -> str:
    return str(uuid.UUID(int=RNG.getrandbits(128)))


def _hexid(n: int = 17) -> str:
    return _uuid().replace("-", "")[:n]


# ─────────────────────────────────────────── 합성 SUT 소스 (kn_estimator 5분기) ──
# ① 인터페이스→Impl 폴백: ItemService(interface) → ItemServiceImpl
# ② MyBatis 네임스페이스 조인: ItemMapper(interface) + ItemMapper.xml
# ③ depth-2 주입 순회(0.5 감쇠): ItemServiceImpl → AuditService → CryptoUtil
# ④ 미해석 타입 → 중앙값 보정: ItemAdminController → ItemValidationService(파일 없음)
# ⑤ RestTemplate 필드 → external_call: ItemExportController
#
# 스캐너(tokenstats/vendor/kn_estimator/scan.py)는 주입 타입을 "클래스 필드/생성자
# 파라미터" 단위로 수집하므로 분기별로 컨트롤러를 분리했다 — 한 클래스에 5분기를
# 전부 몰아넣으면 모든 엔드포인트가 같은 분기 집합을 공유해(같은 파일이므로) 분기④의
# "미해석 핸들러만 작아야 한다"는 전제가 성립하지 않는다.

SUT_FILES: dict[str, str] = {
    "src/main/java/demo/web/ItemController.java": """\
package demo.web;

import demo.service.ItemService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/items")
public class ItemController {

    private final ItemService itemService;

    public ItemController(ItemService itemService) {
        this.itemService = itemService;
    }

    @GetMapping
    public List<Map<String, Object>> listItems() {
        return itemService.findAll();
    }
}
""",
    "src/main/java/demo/web/ItemAdminController.java": """\
package demo.web;

import demo.service.ItemValidationService;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/items")
public class ItemAdminController {

    private final ItemValidationService itemValidationService;

    public ItemAdminController(ItemValidationService itemValidationService) {
        this.itemValidationService = itemValidationService;
    }

    @PostMapping
    public Map<String, Object> createItem() {
        return itemValidationService.validateAndCreate();
    }
}
""",
    "src/main/java/demo/web/ItemExportController.java": """\
package demo.web;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestTemplate;

import java.util.Map;

@RestController
@RequestMapping("/items")
public class ItemExportController {

    @Autowired
    private RestTemplate restTemplate;

    @GetMapping("/{id}")
    public Map<String, Object> getItem(@PathVariable("id") String id) {
        return restTemplate.getForObject("http://inventory.internal/items/" + id, Map.class);
    }
}
""",
    "src/main/java/demo/service/ItemService.java": """\
package demo.service;

import java.util.List;
import java.util.Map;

public interface ItemService {
    List<Map<String, Object>> findAll();
}
""",
    "src/main/java/demo/service/ItemServiceImpl.java": """\
package demo.service;

import demo.mapper.ItemMapper;

import java.util.List;
import java.util.Map;

public class ItemServiceImpl implements ItemService {

    private final ItemMapper itemMapper;
    private final AuditService auditService;

    public ItemServiceImpl(ItemMapper itemMapper, AuditService auditService) {
        this.itemMapper = itemMapper;
        this.auditService = auditService;
    }

    @Override
    public List<Map<String, Object>> findAll() {
        auditService.recordAccess("findAll");
        return itemMapper.selectAll();
    }
}
""",
    "src/main/java/demo/service/AuditService.java": """\
package demo.service;

public class AuditService {

    private final CryptoUtil cryptoUtil;

    public AuditService(CryptoUtil cryptoUtil) {
        this.cryptoUtil = cryptoUtil;
    }

    public void recordAccess(String action) {
        String signature = cryptoUtil.sign(action);
        System.out.println("audit: " + action + " sig=" + signature);
    }
}
""",
    "src/main/java/demo/service/CryptoUtil.java": """\
package demo.service;

public class CryptoUtil {

    public String sign(String payload) {
        return Integer.toHexString(payload.hashCode());
    }
}
""",
    "src/main/java/demo/mapper/ItemMapper.java": """\
package demo.mapper;

import java.util.List;
import java.util.Map;

public interface ItemMapper {
    List<Map<String, Object>> selectAll();
}
""",
    "src/main/resources/demo/ItemMapper.xml": """\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE mapper PUBLIC "-//mybatis.org//DTD Mapper 3.0//EN" "http://mybatis.org/dtd/mybatis-3-mapper.dtd">
<mapper namespace="demo.mapper.ItemMapper">
    <select id="selectAll" resultType="map">
        SELECT id, name, price FROM items ORDER BY id
    </select>
</mapper>
""",
    "src/test/java/demo/ItemServiceTest.java": """\
package demo;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertNotNull;

class ItemServiceTest {

    @Test
    void findAllReturnsList() {
        assertNotNull(new Object());
    }
}
""",
    "db/migrations/V1__create_items_table.sql": """\
CREATE TABLE items (
    id BIGINT PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    price DECIMAL(12, 2) NOT NULL
);
""",
    "config/app.properties": """\
server.port=8080
demo.items.page-size=20
""",
    "docs/demo-notes.md": """\
# demo SUT 메모

Item API 3개 엔드포인트(GET /items, POST /items, GET /items/{id})의 최소 구현.
""",
}


def write_sut_files(sut_root: Path) -> None:
    for rel, content in SUT_FILES.items():
        p = sut_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)


# ───────────────────────────────────────────────────── endpoints.json ──

ENDPOINTS = {
    "n8": [
        {"controller": "ItemController",
         "file": "src/main/java/demo/web/ItemController.java",
         "method": "GET", "path": "/items", "handler": "listItems", "json": True},
        {"controller": "ItemAdminController",
         "file": "src/main/java/demo/web/ItemAdminController.java",
         "method": "POST", "path": "/items", "handler": "createItem", "json": True},
        {"controller": "ItemExportController",
         "file": "src/main/java/demo/web/ItemExportController.java",
         "method": "GET", "path": "/items/{id}", "handler": "getItem", "json": True},
    ]
}


# ────────────────────────────────────────────── 트랜스크립트 레코드 빌더 ──

_ts_state = {"t": 0}


def _next_ts() -> str:
    _ts_state["t"] += 7
    total = T0 + _ts_state["t"]
    from datetime import datetime, timezone
    dt = datetime.fromtimestamp(total, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _text_block(text: str) -> dict:
    return {"type": "text", "text": text}


def _bash_block(command: str) -> dict:
    return {"type": "tool_use", "id": f"toolu_{_hexid(24)}", "name": "Bash",
            "input": {"command": command}}


def _write_block(path: str, content: str) -> dict:
    return {"type": "tool_use", "id": f"toolu_{_hexid(24)}", "name": "Write",
            "input": {"file_path": path, "content": content}}


def _assistant(blocks: list, out_tokens: int, in_tokens: int, cache_read: int,
              cache_write: int) -> dict:
    jitter = RNG.randint(-15, 15)
    return {"type": "assistant", "timestamp": _next_ts(),
            "message": {"id": f"msg_{_hexid(24)}", "model": MODEL,
                        "usage": {"input_tokens": in_tokens,
                                  "output_tokens": max(5, out_tokens + jitter),
                                  "cache_read_input_tokens": cache_read,
                                  "cache_creation_input_tokens": cache_write},
                        "content": blocks}}


def _tool_result_echo(text: str) -> dict:
    return {"type": "user", "timestamp": _next_ts(),
            "message": {"content": [{"type": "tool_result", "content": text,
                                     "is_error": False}]}}


class _Session:
    """한 세션(run 또는 서브에이전트)의 턴 목록 + cache_read 누적 상태."""

    def __init__(self):
        self.records: list[dict] = []
        self._cache_read = 0

    def say(self, text: str, out_tokens: int, in_tokens: int = 90) -> None:
        self._cache_read += RNG.randint(400, 900)
        self.records.append(_assistant([_text_block(text)], out_tokens, in_tokens,
                                       self._cache_read, RNG.randint(0, 200)))

    def marker(self, stage: str, target: str) -> None:
        cmd = f'echo "STAGE_BEGIN {stage} {target}"'
        self._cache_read += RNG.randint(50, 150)
        self.records.append(_assistant([_bash_block(cmd)], 35, 60, self._cache_read, 0))
        self.records.append(_tool_result_echo(f"STAGE_BEGIN {stage} {target}"))

    def write(self, path: str, content: str, out_tokens: int) -> None:
        self._cache_read += RNG.randint(300, 700)
        self.records.append(_assistant([_write_block(path, content)], out_tokens, 90,
                                       self._cache_read, RNG.randint(100, 400)))


# ───────────────────────────────────────────────────────── run 빌더 ──

def build_solo_transcript() -> list[dict]:
    s = _Session()
    s.say("요구사항을 확인하고 3개 엔드포인트(GET /items, POST /items, "
         "GET /items/{id})에 대한 작업 계획을 세운다.", 220)
    s.marker("plan", "GLOBAL")
    s.say("ItemService → ItemMapper/AuditService → CryptoUtil 체인과 "
         "관리용·조회용 컨트롤러로 나눠 구현한다.", 340)

    s.marker("build", "GET /items")
    s.write("src/main/java/demo/mapper/ItemMapper.java",
           SUT_FILES["src/main/java/demo/mapper/ItemMapper.java"], 260)
    s.write("src/main/resources/demo/ItemMapper.xml",
           SUT_FILES["src/main/resources/demo/ItemMapper.xml"], 140)
    s.write("src/main/java/demo/service/CryptoUtil.java",
           SUT_FILES["src/main/java/demo/service/CryptoUtil.java"], 90)
    s.write("src/main/java/demo/service/AuditService.java",
           SUT_FILES["src/main/java/demo/service/AuditService.java"], 130)
    s.write("src/main/java/demo/service/ItemService.java",
           SUT_FILES["src/main/java/demo/service/ItemService.java"], 70)
    s.write("src/main/java/demo/service/ItemServiceImpl.java",
           SUT_FILES["src/main/java/demo/service/ItemServiceImpl.java"], 210)
    s.write("src/main/java/demo/web/ItemController.java",
           SUT_FILES["src/main/java/demo/web/ItemController.java"], 230)
    s.write("db/migrations/V1__create_items_table.sql",
           SUT_FILES["db/migrations/V1__create_items_table.sql"], 120)

    s.marker("build", "POST /items")
    s.write("src/main/java/demo/web/ItemAdminController.java",
           SUT_FILES["src/main/java/demo/web/ItemAdminController.java"], 180)

    s.marker("build", "GET /items/{id}")
    s.write("src/main/java/demo/web/ItemExportController.java",
           SUT_FILES["src/main/java/demo/web/ItemExportController.java"], 190)
    s.write("config/app.properties", SUT_FILES["config/app.properties"], 60)

    s.marker("verify", "GLOBAL")
    s.write("src/test/java/demo/ItemServiceTest.java",
           SUT_FILES["src/test/java/demo/ItemServiceTest.java"], 150)
    s.write("docs/demo-notes.md", SUT_FILES["docs/demo-notes.md"], 100)
    s.say("정적 점검을 마쳤다 — 3개 엔드포인트 구현과 테스트가 준비됐다.", 90)
    return s.records


def build_team_orchestrator() -> list[dict]:
    s = _Session()
    s.say("작업을 세 파트(plan/build/verify)로 나눠 서브에이전트에 위임한다.", 200)
    s.marker("plan", "GLOBAL")
    s.say("plan 서브에이전트에 GET /items 분석을 맡긴다.", 150)
    s.marker("build", "GLOBAL")
    s.say("build 서브에이전트에 POST /items 구현을 맡긴다.", 150)
    s.marker("verify", "GLOBAL")
    s.say("verify 서브에이전트에 GET /items/{id} 검증을 맡긴다.", 150)
    s.say("세 서브에이전트 결과를 취합해 완료를 보고한다.", 180)
    return s.records


def build_team_subagent(role: str, ep_target: str, focus: str) -> list[dict]:
    s = _Session()
    s.say(f"{ep_target} 담당 — {focus}", 300)
    s.write(f"docs/{role}-notes.md",
           f"# {role} 단계 메모\n\n{ep_target} — {focus}\n", 140)
    s.say("결과를 정리해 오케스트레이터에 보고한다.", 120)
    return s.records


# ───────────────────────────────────────────────────────── 출력 IO ──

def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + "\n")


def generate(out: Path) -> None:
    runs = out / "runs"

    # ── solo-n3-r1 / solo-n3-r2: 단일 세션 arm(direct) ──
    for rep in (1, 2):
        run_id = f"solo-n3-r{rep}"
        _write_jsonl(runs / run_id / "transcript.jsonl", build_solo_transcript())

    # ── team-n3-r1: 서브에이전트 arm ──
    team_id = "team-n3-r1"
    _write_jsonl(runs / team_id / "transcript.jsonl", build_team_orchestrator())
    sub_dir = runs / team_id / "transcript" / "subagents"
    subagents = [
        ("plan", "E1 GET /items", "서비스 체인 분석"),
        ("build", "E2 POST /items", "관리용 컨트롤러 구현"),
        ("verify", "E3 GET /items/{id}", "조회용 컨트롤러 검증"),
    ]
    for role, ep_desc, focus in subagents:
        hexid = _hexid(17)
        records = build_team_subagent(role, ep_desc, focus)
        _write_jsonl(sub_dir / f"agent-{hexid}.jsonl", records)
        meta = {"agentType": role, "description": f"{ep_desc} {focus}",
                "toolUseId": f"toolu_{_hexid(24)}", "spawnDepth": 1}
        meta_path = sub_dir / f"agent-{hexid}.meta.json"
        meta_path.write_text(json.dumps(meta, ensure_ascii=False))

    # ── endpoints.json ──
    (out / "endpoints.json").write_text(
        json.dumps(ENDPOINTS, ensure_ascii=False, indent=2) + "\n")

    # ── 합성 SUT ──
    write_sut_files(out / "sut")

    # ── run_ledger.jsonl — 수기 작성 금지, generate_rows로 산출 ──
    ledger_rows = []
    ledger_rows += generate_rows(runs / "solo-n3-r1", "solo-n3-r1", "solo", 3, 1)
    ledger_rows += generate_rows(runs / "solo-n3-r2", "solo-n3-r2", "solo", 3, 2)
    ledger_rows += generate_rows(runs / "team-n3-r1", "team-n3-r1", "team", 3, 1)
    _write_jsonl(out / "run_ledger.jsonl", ledger_rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent,
                    help="생성 위치 (기본값: examples/demo 자기 자리)")
    args = ap.parse_args(argv)
    generate(args.out)
    print(f"generated: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
