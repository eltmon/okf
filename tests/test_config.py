from pathlib import Path

from okf.config import CONFIG_PATH, load_config


def _write_config(bundle: Path, text: str) -> Path:
    path = bundle / CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_absent_config(tmp_path: Path):
    config = load_config(tmp_path)
    assert config.path is None
    assert config.data == {}
    assert config.ignore == ()
    assert config.errors == ()


def test_valid_ignore_and_unknown_keys_kept(tmp_path: Path):
    path = _write_config(tmp_path, "write_mode: direct\nignore: [drafts, '*.tmp.md']\nlint: {x: 1}\n")
    config = load_config(tmp_path)
    assert config.path == path
    assert config.ignore == ("drafts", "*.tmp.md")
    assert config.data["write_mode"] == "direct"
    assert config.data["lint"] == {"x": 1}
    assert config.errors == ()


def test_empty_file_is_an_empty_mapping(tmp_path: Path):
    _write_config(tmp_path, "")
    config = load_config(tmp_path)
    assert config.data == {}
    assert config.errors == ()


def test_yaml_error_is_reported(tmp_path: Path):
    _write_config(tmp_path, "ignore: [unclosed\n")
    config = load_config(tmp_path)
    assert config.data == {}
    assert config.ignore == ()
    assert len(config.errors) == 1
    assert config.errors[0].startswith(".okf/config.yml does not parse: ")


def test_top_level_list_is_reported(tmp_path: Path):
    _write_config(tmp_path, "- a\n- b\n")
    assert load_config(tmp_path).errors == (".okf/config.yml must be a mapping",)


def test_ignore_string_is_reported(tmp_path: Path):
    _write_config(tmp_path, "ignore: x\nwrite_mode: direct\n")
    config = load_config(tmp_path)
    assert config.errors == (".okf/config.yml ignore must be a list of strings",)
    assert config.ignore == ()
    assert config.data["write_mode"] == "direct"


def test_ignore_non_string_entry_is_reported(tmp_path: Path):
    _write_config(tmp_path, "ignore: [1]\n")
    config = load_config(tmp_path)
    assert config.errors == (".okf/config.yml ignore must be a list of strings",)
    assert config.ignore == ()
