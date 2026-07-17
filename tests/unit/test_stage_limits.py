"""Finding 4 — "## 한계" 문구가 render()의 md와 cli_stage.py의 stats.json에서
같은 소스(`tokenstats.stage.render._LIMITS` / `limits_text()`)에서만 나오는지 검증한다.
이전에는 두 파일에 문구가 각자 하드코딩돼 있었고, 이미 한쪽(JSON)이 일부 문장을
누락한 채로 어긋나 있었다(마커-증거 대사 항목의 뒷문장 소실)."""
from tokenstats.stage.render import _LIMITS, limits_text


def test_limits_text_reconstructs_full_sentences_from_md_lines():
    items = limits_text()
    # _LIMITS의 md 표시 줄바꿈(2번 항목)이 다시 하나의 완전한 문장으로 합쳐진다.
    assert any("루프 배치 턴" in t and "표본에서 제외" in t and "관찰 결과다" in t
               for t in items)
    # 이전에 JSON에서만 소실됐던 3번 항목의 뒷문장도 복원된다.
    assert any("마커만" in t and "산출물 요구가 있는 단계(step2b 등)에서만 강한 신호다" in t
               for t in items)


def test_limits_text_item_count_matches_md_bullet_count():
    bullet_count = sum(1 for line in _LIMITS if line.startswith("- "))
    assert len(limits_text()) == bullet_count


def test_render_and_json_limits_are_the_same_source():
    """render()가 내는 md의 '## 한계' 절이 limits_text()의 각 문장을 (줄바꿈만 제외하고)
    그대로 포함하는지 — 즉 md와 stats.json이 같은 `_LIMITS` 하나에서만 파생돼 이제는
    어긋날 수 없는 구조인지 — 확인한다."""
    from tokenstats.stage.render import render

    from tokenstats.core.profile import Profile

    profile = Profile(name="unit-test", cells=[], default_reps=[1], n=1,
                      run_id_template="{arm}-n{n}-r{rep}")
    data, reps, ms = {}, [1], {"EP1": {"w_m_tokens": 100}}
    md = render(data, reps, "v", profile, ms)
    limits_section = md.split("## 한계", 1)[1]
    flattened = " ".join(line.strip() for line in limits_section.splitlines())
    for item in limits_text():
        assert item in flattened, item
