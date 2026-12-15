from okf.findings import (
    COMMAND_CODES,
    ERROR,
    LINT,
    Finding,
    command_error,
    finding_dicts,
    sort_findings,
)


def test_line_and_key_formats():
    finding = Finding("LINT", "L_X", "a.md", "m")
    assert finding.line() == "LINT L_X a.md: m"
    assert finding.key() == "LINT:L_X:a.md:m"


def test_tier_constants():
    assert ERROR == "ERROR"
    assert LINT == "LINT"


def test_sort_findings_orders_by_path_code_message():
    first = Finding(LINT, "L_A", "a.md", "x")
    second = Finding(LINT, "L_B", "a.md", "a")
    third = Finding(ERROR, "E_A", "b.md", "a")
    assert sort_findings([third, second, first]) == [first, second, third]


def test_sort_findings_breaks_ties_on_message():
    later = Finding(LINT, "L_A", "a.md", "z")
    earlier = Finding(LINT, "L_A", "a.md", "b")
    assert sort_findings([later, earlier]) == [earlier, later]


def test_finding_dicts_keys():
    finding = Finding(ERROR, "E_X", "a.md", "m")
    assert finding_dicts([finding]) == [
        {"code": "E_X", "message": "m", "path": "a.md", "tier": "ERROR"}
    ]


def test_finding_dicts_extra_keys():
    finding = Finding(LINT, "L_X", "a.md", "m")
    dicts = finding_dicts([finding], extra=lambda f: {"gated": f.code == "L_X"})
    assert dicts == [
        {"code": "L_X", "message": "m", "path": "a.md", "tier": "LINT", "gated": True}
    ]


def test_command_error_format():
    assert command_error("E_BASE_REF", "nope", "is not a commit") == "ERROR E_BASE_REF nope: is not a commit"


def test_command_codes_keys():
    assert set(COMMAND_CODES) == {
        "E_BUNDLE_MISSING",
        "E_CONFIG_INVALID",
        "E_BASE_REF",
        "E_EMBED_FAILED",
        "E_INIT_FAILED",
        "E_UPGRADE_FAILED",
        "E_SOURCE_FAILED",
        "E_NOW_INVALID",
        "E_SYNC_FAILED",
        "E_MIGRATE_FAILED",
        "E_VERIFY_FAILED",
        "E_COMMIT_FAILED",
        "E_NO_VIEWER",
        "E_VIEWER_FAILED",
    }
    assert all(COMMAND_CODES.values())
