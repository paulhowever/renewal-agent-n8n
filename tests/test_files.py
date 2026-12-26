"""Файлы проекта: экспорты без секретов, эталон недоступен стенду, собранное не отстаёт от исходников."""
import json
import re

import pytest

from stand import diagram
from tests.conftest import ROOT

FLOWS = sorted((ROOT / "workflows").glob("*.json"))
SECRET = re.compile(r"sk-[\w-]{16,}|eyJ[\w-]{20,}|BEGIN [A-Z ]*PRIVATE KEY|(?i:bearer\s+[\w.-]{12,})"
                    r"|(?i:\"(password|apikey|token|secret|authorization)\"\s*:\s*\"[^\"=]+\")|://[^/\s\"]+:[^@\s\"]+@")
PERSON = re.compile(r"[\w.+-]+@[\w-]+\.\w{2,}|(?:\+7|\b8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}")
KEY = ("expected.jsonl", "answer_checks", "expected_state", "routes_ok")


@pytest.mark.parametrize("bad", ['"password": "hunter2"', "sk-abcdefghijklmnop1234", "postgres://u:p@h/db",
                                 "Authorization: Bearer abcdefghijklmnop"])
def test_the_secret_search_finds_planted_secrets(bad):
    assert SECRET.search(bad)


@pytest.mark.parametrize("file", FLOWS, ids=lambda f: f.stem)
def test_exports_hold_no_secrets_and_no_client_data(file):
    text = file.read_text()
    assert not SECRET.search(text) and not PERSON.search(text)
    doc = json.loads(text)
    assert not {"pinData", "staticData", "shared"} & set(doc), "в экспорт попали данные запусков"
    for node in doc["nodes"]:
        assert set(node.get("credentials", {})) <= {"postgres", "openAiApi"}
        assert all(set(c) == {"id", "name"} for c in node.get("credentials", {}).values())


def test_exports_match_their_sources(tmp_path, monkeypatch):
    from workflows.src import build
    monkeypatch.setattr(build, "OUT", tmp_path)
    for make in build.ORDER:
        make()
    built = {f.name: f.read_text() for f in tmp_path.glob("*.json")}
    assert built == {f.name: f.read_text() for f in FLOWS}


def test_diagram_page_matches_the_workflows():
    assert (ROOT / "docs/workflows.md").read_text() == diagram.page()


def test_containers_never_see_the_answer_key():
    compose = (ROOT / "docker-compose.yml").read_text()
    mounts = re.findall(r"^\s+- (\./\S+?):", compose, re.M)
    assert sorted(set(mounts)) == ["./db", "./db/init.sql", "./scripts/import.sh", "./workflows"]
    assert re.findall(r"^COPY (?!--from)(.+) \S+$", (ROOT / "Dockerfile").read_text(), re.M) == ["pyproject.toml uv.lock", "stand"]
    for f in [p for folder in ("db", "workflows") for p in (ROOT / folder).rglob("*") if p.is_file() and p.suffix != ".pyc"]:
        assert not any(k in f.read_text() for k in KEY), f


def test_ports_are_local_only():
    ports = re.findall(r'ports: \["([^"]+)"\]', (ROOT / "docker-compose.yml").read_text())
    assert len(ports) == 5 and all(p.startswith("127.0.0.1:") for p in ports)


def test_images_are_pinned_by_digest():
    text = (ROOT / "docker-compose.yml").read_text() + (ROOT / "Dockerfile").read_text()
    images = [i for i in re.findall(r"(?:image: (?:&n8n )?|^FROM |--from=)(\S+)", text, re.M) if i != "*n8n"]
    assert len(images) == 4 and all("@sha256:" in i for i in images)
