from pathlib import Path
import shutil

import pytest

from okf.publish.model import Finding, InboundRef, build_model


@pytest.fixture
def bundle_copy(fixture_bundle, tmp_path) -> Path:
    target = tmp_path / "bundle"
    shutil.copytree(fixture_bundle, target)
    return target


def write_inbound(bundle: Path, documents: str) -> None:
    path = bundle / "references" / "inbound.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text('okf_inbound_version: "0.1"\ndocuments:\n' + documents, encoding="utf-8")


def add_section(bundle: Path, concept: str, heading: str) -> None:
    path = bundle / f"{concept}.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\n{heading}\n\nText.\n", encoding="utf-8")


def test_referenced_from_public_documents_only(bundle_copy):
    write_inbound(
        bundle_copy,
        "  - {title: Private deck, cites: [rules/no-spoilers]}\n"
        "  - {title: Public deck, url: 'https://example.com/deck', visibility: public, cites: [rules/no-spoilers]}\n",
    )
    model, findings = build_model(bundle_copy)
    assert findings == []
    assert model.referenced_from("rules/no-spoilers") == [InboundRef("Public deck", "https://example.com/deck", ())]


def test_referenced_from_skips_private_concepts_and_missing_sections(bundle_copy):
    model, _ = build_model(bundle_copy)
    private_id = next(cid for cid, concept in model.concepts.items() if concept.visibility == "private")
    write_inbound(
        bundle_copy,
        f"  - {{title: Private concept, visibility: public, cites: [{private_id}]}}\n"
        "  - {title: Missing section, visibility: public, cites: ['rules/no-spoilers#nowhere']}\n",
    )
    model, findings = build_model(bundle_copy)
    assert findings == []
    assert model.referenced_from(private_id) == []
    assert model.referenced_from("rules/no-spoilers") == []


def test_referenced_from_groups_sections(bundle_copy):
    add_section(bundle_copy, "rules/no-spoilers", "## Zeta {#zeta}")
    add_section(bundle_copy, "rules/no-spoilers", "## Alpha {#alpha}")
    write_inbound(
        bundle_copy,
        "  - title: B deck\n"
        "    visibility: public\n"
        "    cites: ['rules/no-spoilers#zeta', 'rules/no-spoilers#alpha', 'rules/no-spoilers#zeta']\n"
        "  - {title: A deck, visibility: public, cites: [rules/no-spoilers]}\n",
    )
    model, _ = build_model(bundle_copy)
    assert model.referenced_from("rules/no-spoilers") == [
        InboundRef("A deck", "", ()),
        InboundRef("B deck", "", ("alpha", "zeta")),
    ]


def test_inbound_invalid_finding(bundle_copy):
    path = bundle_copy / "references" / "inbound.yaml"
    path.parent.mkdir()
    path.write_text("okf_inbound_version: 2\ndocuments: []\n", encoding="utf-8")
    model, findings = build_model(bundle_copy)
    assert Finding("P_INBOUND_INVALID", "references/inbound.yaml", 'okf_inbound_version must be the string "0.1"') in findings
    assert model.inbound == ()
