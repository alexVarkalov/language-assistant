from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.exercises import import_folders, review, validate
from scripts.exercises.common import extracted_json, request_params, summary, to_exercise_json
from vocab_bot.exercises import load_exercises, parse_exercise

EXTRACTED = {
    "title": " 1.2 Proszę dopisać zaimki ",
    "instructions": "",
    "items": [
        {
            "prompt": "Co lubisz pić? ___ (zielona herbata).",
            "answers": ["Zieloną herbatę"],
            "answers_from_screenshot": True,
            "alternatives": [["Zieloną herbatę", " "]],
        },
        {
            "prompt": "___ pomaga Kasia? ___ (pani Anna)",
            "answers": ["Komu", "Pani Annie"],
            "answers_from_screenshot": False,
            "alternatives": [[], ["Annie"]],
        },
    ],
}


def _message(payload: dict, stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(
        stop_reason=stop_reason, stop_details=None, content=[SimpleNamespace(type="text", text=json.dumps(payload))]
    )


def test_extracted_json_becomes_a_valid_exercise_file() -> None:
    exercise = to_exercise_json(EXTRACTED, topic="Celownik")

    assert exercise == {
        "topic": "Celownik",
        "title": "1.2 Proszę dopisać zaimki",
        "items": [
            {"prompt": "Co lubisz pić? ___ (zielona herbata).", "answer": "Zieloną herbatę"},
            {
                "prompt": "___ pomaga Kasia? ___ (pani Anna)",
                "answers": ["Komu", "Pani Annie"],
                "alternatives": [[], ["Annie"]],
            },
        ],
    }
    assert len(parse_exercise("celownik-1.2", exercise).gaps) == 3


def test_summary_fills_the_gaps_and_marks_worked_out_answers() -> None:
    first, second = summary(EXTRACTED).splitlines()
    assert first.startswith(" ") and "[Zieloną herbatę]" in first
    assert second.startswith("?") and "[Komu] pomaga Kasia? [Pani Annie]" in second


def test_refusals_and_cut_off_answers_are_errors() -> None:
    assert extracted_json(_message(EXTRACTED)) == EXTRACTED
    for reason in ("refusal", "max_tokens"):
        with pytest.raises(Exception, match="declined|cut off"):
            extracted_json(_message(EXTRACTED, reason))


def test_request_sends_the_image_and_a_json_schema(tmp_path: Path) -> None:
    image = tmp_path / "a.png"
    image.write_bytes(b"\x89PNG")
    params = request_params([image], "claude-opus-5-5")
    content = params["messages"][0]["content"]
    assert content[0]["source"]["media_type"] == "image/png"
    assert params["output_config"]["format"]["type"] == "json_schema"
    assert params["model"] == "claude-opus-5-5"


def test_validate_reports_good_and_bad_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "good.json").write_text(json.dumps(to_exercise_json(EXTRACTED, topic="Celownik")))
    assert validate.main([str(tmp_path), "--show"]) == 0
    assert "[Komu] pomaga Kasia? [Pani Annie]" in capsys.readouterr().out

    (tmp_path / "bad.json").write_text(json.dumps({"topic": "x", "title": "x", "items": [{"prompt": "no gap"}]}))
    assert validate.main([str(tmp_path)]) == 1
    assert "BAD bad.json" in capsys.readouterr().err


class FakeBatches:
    """Message Batches stand-in: ends at once and answers every request with EXTRACTED."""

    def __init__(self) -> None:
        self.created: list[list[dict]] = []
        self.status = "ended"

    def create(self, requests: list[dict]) -> SimpleNamespace:
        self.created.append(requests)
        return SimpleNamespace(id=f"batch-{len(self.created)}")

    def retrieve(self, _batch_id: str) -> SimpleNamespace:
        counts = SimpleNamespace(succeeded=0, processing=1)
        return SimpleNamespace(processing_status=self.status, request_counts=counts)

    def results(self, _batch_id: str):  # type: ignore[no-untyped-def]
        for request in reversed(self.created[-1]):  # results come in any order
            ok = request["custom_id"] != "img-0001"
            result = (
                SimpleNamespace(type="succeeded", message=_message(EXTRACTED))
                if ok
                else SimpleNamespace(type="errored")
            )
            yield SimpleNamespace(custom_id=request["custom_id"], result=result)


@pytest.fixture
def screenshots(tmp_path: Path) -> Path:
    root = tmp_path / "shots"
    for topic, names in (("Biernik", ["Screenshot 1.png", "Screenshot 2.png"]), ("Wołacz", ["Screenshot 3.png"])):
        (root / topic).mkdir(parents=True)
        for name in names:
            (root / topic / name).write_bytes(b"\x89PNG")
    (root / "Biernik" / "notes.txt").write_text("skip")
    (root / ".hidden").mkdir()
    return root


@pytest.fixture
def fake_client(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    client = SimpleNamespace(messages=SimpleNamespace(batches=FakeBatches()))
    anthropic = SimpleNamespace(Anthropic=lambda: client)
    monkeypatch.setitem(__import__("sys").modules, "anthropic", anthropic)
    monkeypatch.setattr(import_folders, "load_dotenv_if_present", lambda: None)
    return client


def test_folder_names_become_topics_and_ids(screenshots: Path, tmp_path: Path) -> None:
    todo, done = import_folders.plan(screenshots, tmp_path / "out")
    assert done == []
    assert [(item.topic, item.exercise_id) for item in todo] == [
        ("Biernik", "biernik-1"),
        ("Biernik", "biernik-2"),
        ("Wołacz", "wolacz-3"),
    ]


def test_import_writes_files_and_a_second_run_only_retries_failures(
    screenshots: Path, tmp_path: Path, fake_client: SimpleNamespace
) -> None:
    out = tmp_path / "out"
    batches = fake_client.messages.batches

    assert import_folders.main([str(screenshots), "--out", str(out)]) == 0

    assert len(batches.created[0]) == 3
    assert sorted(path.name for path in out.glob("*.json")) == ["biernik-1.json", "wolacz-3.json"]
    assert {exercise.topic for exercise in load_exercises(out)} == {"Biernik", "Wołacz"}
    assert not (out / import_folders.STATE_FILE).exists()

    # biernik-2 failed: the second run sends only that one; a third sends nothing.
    import_folders.main([str(screenshots), "--out", str(out)])
    assert [r["custom_id"] for r in batches.created[1]] == ["img-0000"]
    assert len(batches.created[1]) == 1
    import_folders.main([str(screenshots), "--out", str(out)])
    assert len(batches.created) == 2


def test_a_running_batch_is_not_submitted_twice(
    screenshots: Path, tmp_path: Path, fake_client: SimpleNamespace
) -> None:
    out = tmp_path / "out"
    batches = fake_client.messages.batches
    batches.status = "in_progress"

    import_folders.main([str(screenshots), "--out", str(out), "--no-wait"])
    import_folders.main([str(screenshots), "--out", str(out), "--no-wait"])

    assert len(batches.created) == 1
    assert (out / import_folders.STATE_FILE).exists()
    batches.status = "ended"
    import_folders.main([str(screenshots), "--out", str(out), "--no-wait"])
    assert sorted(path.name for path in out.glob("*.json")) == ["biernik-1.json", "wolacz-3.json"]
    assert len(batches.created) == 1  # the failed one waits for the next run


def test_dry_run_calls_nothing(screenshots: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert import_folders.main([str(screenshots), "--out", str(tmp_path / "out"), "--dry-run"]) == 0
    assert "2 topics; 0 screenshots already imported, 3 to extract" in capsys.readouterr().out


def _png(width: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + width.to_bytes(4, "big") + (20).to_bytes(4, "big") + b"rest"


def test_review_page_puts_each_exercise_next_to_its_screenshot(tmp_path: Path) -> None:
    shots = tmp_path / "shots"
    (shots / "Celownik").mkdir(parents=True)
    (shots / "Celownik" / "Screenshot 1.png").write_bytes(_png(120))
    (shots / "Biernik").mkdir()
    (shots / "Biernik" / "Screenshot 2.png").write_bytes(_png(900))
    out = tmp_path / "exercises"
    out.mkdir()
    good = to_exercise_json(EXTRACTED, topic="Celownik", title="1.2")
    (out / "celownik-1.json").write_text(json.dumps(good, ensure_ascii=False))
    (out / "biernik-2.json").write_text(json.dumps({"topic": "Biernik", "items": []}))
    (out / "wolacz-9.json").write_text(json.dumps(good | {"topic": "Wołacz"}, ensure_ascii=False))
    (out / ".import-batch.json").write_text("{}")

    page_path = tmp_path / "review.html"
    assert review.main([str(out), "--screenshots", str(shots), "--out", str(page_path)]) == 0
    page = page_path.read_text()

    assert page.count('class="card') == 3
    assert 'Exercise review &middot; <span id="progress"></span> of 3' in page
    assert '<b class="ans">Komu</b> pomaga Kasia? <b class="ans" title="also: Annie">Pani Annie<sup>+</sup></b>' in page
    assert "Small screenshot (120 px wide)" in page
    assert "900 px" not in page
    assert "The validator refuses this file" in page
    assert page.count("data:image/png;base64,") == 2
    assert "no screenshot found" in page


def test_png_width_reads_the_header_and_ignores_other_files() -> None:
    assert review.png_width(_png(349)) == 349
    assert review.png_width(b"\xff\xd8 a jpeg") is None
