"""
Builds a local review page: every exercise next to the screenshot it came from, the gaps filled in.

    uv run python -m scripts.exercises.review data/exercises --screenshots path/to/screenshots
    open data/exercises-review.html

Left: the screenshot (click to zoom); right: the sentences as the app asks them, answers in green (+ = more
accepted answers, hover to see them). A file the validator refuses is shown with its error; a screenshot
narrower than MIN_WIDTH px is flagged, since small text is where extraction misreads diacritics. Tick
"Looks right" or write what to change; "Copy my notes" puts the notes on the clipboard. Ticks and notes are
kept in the browser.

The page embeds the screenshots and the answers, so it is course material: it goes to data/ (gitignored),
never into the repo or anywhere public. Large pages may not open from disk in every browser; then serve the
folder: `python3 -m http.server -d data 8765 --bind 127.0.0.1` and open localhost:8765/exercises-review.html
("Copy my notes" also needs that in some browsers).
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import struct
import sys
from pathlib import Path

from scripts.exercises.common import MEDIA_TYPES
from scripts.exercises.import_folders import exercise_id
from scripts.exercises.validate import files
from vocab_bot.exercises import Exercise, ExerciseFormatError, load_exercise_file

MIN_WIDTH = 350


def screenshots_by_id(root: Path | None) -> dict[str, Path]:
    """The screenshot each exercise was imported from (one subfolder per topic, as import_folders reads it)."""
    found: dict[str, Path] = {}
    if root is None or not root.is_dir():
        return found
    for folder in root.iterdir():
        if folder.is_dir() and not folder.name.startswith("."):
            for image in folder.iterdir():
                if image.suffix.lower() in MEDIA_TYPES:
                    found[exercise_id(folder.name, image)] = image
    return found


def png_width(data: bytes) -> int | None:
    """The width from a PNG header, or None for anything else (then nothing is flagged)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">I", data[16:20])[0]


def exercise_html(exercise: Exercise) -> str:
    rows = []
    for number, item in enumerate(exercise.items, start=1):
        text = [html.escape(item.parts[0])]
        for gap, part in zip(item.gaps, item.parts[1:], strict=True):
            others = gap.answers[1:]
            title = f' title="also: {html.escape("; ".join(others))}"' if others else ""
            plus = "<sup>+</sup>" if others else ""
            text.append(f'<b class="ans"{title}>{html.escape(gap.answer)}{plus}</b>{html.escape(part)}')
        hint = f" <i>({html.escape(item.hint)})</i>" if item.hint else ""
        rows.append(f"<li value={number}>{''.join(text)}{hint}</li>")
    instructions = f'<p class="instr">{html.escape(exercise.instructions)}</p>' if exercise.instructions else ""
    return f"{instructions}<ol>{''.join(rows)}</ol>"


def card(path: Path, shot: Path | None) -> str:
    flags: list[str] = []
    try:
        exercise = load_exercise_file(path)
        topic, title, body = exercise.topic, exercise.title, exercise_html(exercise)
    except (ExerciseFormatError, OSError, json.JSONDecodeError) as error:
        topic, title, body = "", path.name, ""
        flags.append(f"The validator refuses this file: {error}")
    if shot is None:
        image = '<p class="none">no screenshot found</p>'
    else:
        data = shot.read_bytes()
        width = png_width(data)
        if width is not None and width < MIN_WIDTH:
            flags.append(f"Small screenshot ({width} px wide): check every answer, diacritics especially.")
        encoded = base64.b64encode(data).decode()
        image = f'<img src="data:{MEDIA_TYPES[shot.suffix.lower()]};base64,{encoded}" alt="screenshot">'
    flag_list = "".join(f"<li>{html.escape(flag)}</li>" for flag in flags)
    return f"""
<section class="card{" flagged" if flags else ""}" data-id="{html.escape(path.stem)}">
  <header><span class="topic">{html.escape(topic)}</span> <h2>{html.escape(title)}</h2>
    <code>{html.escape(path.stem)}</code></header>
  {f'<ul class="flags">{flag_list}</ul>' if flags else ""}
  <div class="cols"><div class="shot">{image}</div><div class="ex">{body}</div></div>
  <div class="review">
    <label><input type="checkbox" class="ok"> Looks right</label>
    <textarea placeholder="What's wrong? (e.g. 3: also accept …; delete)"></textarea>
  </div>
</section>"""


def build(exercises: Path, screenshots: Path | None) -> tuple[str, int]:
    shots = screenshots_by_id(screenshots)
    paths = files([exercises])
    cards = [card(path, shots.get(path.stem)) for path in paths]
    return PAGE.replace("{{COUNT}}", str(len(paths))).replace("{{CARDS}}", "".join(cards)), len(paths)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("exercises", type=Path, help="folder of exercise files (data/exercises)")
    parser.add_argument("--screenshots", type=Path, help="the folder the exercises were imported from")
    parser.add_argument("--out", type=Path, default=Path("data/exercises-review.html"))
    args = parser.parse_args(argv)
    if not args.exercises.is_dir():
        print(f"{args.exercises} is not a folder", file=sys.stderr)
        return 1
    page, count = build(args.exercises, args.screenshots)
    args.out.write_text(page, encoding="utf-8")
    print(f"wrote {args.out} ({count} exercises)")
    return 0


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Exercise review</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  :root { color-scheme: light dark; --line: color-mix(in srgb, currentColor 18%, transparent);
          --ans: #1a7f37; --flag: #b35900; }
  body { font: 15px/1.5 -apple-system, system-ui, sans-serif; margin: 0 auto; max-width: 1200px; padding: 16px; }
  .bar { position: sticky; top: 0; z-index: 1; background: Canvas; padding: 10px 0; display: flex; gap: 12px;
         align-items: center; flex-wrap: wrap; border-bottom: 1px solid var(--line); }
  .bar h1 { font-size: 18px; margin: 0 auto 0 0; }
  button { font: inherit; padding: 6px 12px; border-radius: 8px; border: 1px solid var(--line);
           background: transparent; color: inherit; cursor: pointer; }
  .card { border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; margin: 16px 0; }
  .card.done { opacity: .55; }
  header h2 { display: inline; font-size: 16px; margin: 0; }
  header code { display: block; font-size: 12px; opacity: .6; }
  .topic { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; opacity: .7; }
  .flags { margin: 8px 0; padding: 8px 12px 8px 28px; border-radius: 8px; color: var(--flag);
           background: color-mix(in srgb, var(--flag) 10%, transparent); }
  .cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; margin-top: 8px; }
  @media (max-width: 800px) { .cols { grid-template-columns: 1fr; } }
  .shot { overflow: auto; max-height: 80vh; }
  .shot img { width: 100%; height: auto; border: 1px solid var(--line); border-radius: 6px; cursor: zoom-in; }
  .shot img.zoom { width: auto; max-width: none; cursor: zoom-out; }
  .ans { color: var(--ans); border-bottom: 2px solid var(--ans); }
  .instr { font-style: italic; opacity: .8; margin-top: 0; }
  ol { padding-left: 24px; margin: 0; } li { margin: 3px 0; }
  .review { display: flex; gap: 12px; align-items: flex-start; margin-top: 10px; }
  .review label { white-space: nowrap; padding-top: 4px; }
  textarea { flex: 1; min-height: 34px; font: inherit; border-radius: 8px; border: 1px solid var(--line);
             padding: 4px 8px; background: transparent; color: inherit; }
  .none { opacity: .6; font-style: italic; }
  .hide-done .card.done { display: none; }
</style></head><body>
<div class="bar"><h1>Exercise review &middot; <span id="progress"></span> of {{COUNT}}</h1>
  <label><input type="checkbox" id="hideDone"> Hide checked</label>
  <button id="copy">Copy my notes</button></div>
<p>Left: the screenshot (click to zoom). Right: what the app will ask, answers in <b class="ans">green</b>
(<sup>+</sup> = more accepted answers, hover to see them). Orange boxes are warnings. Tick “Looks right” or
write what to change, then “Copy my notes”. Ticks and notes are kept in this browser.</p>
{{CARDS}}
<script>
  const KEY = "exercise-review";
  const state = JSON.parse(localStorage.getItem(KEY) || "{}");
  const cards = [...document.querySelectorAll(".card")];
  const save = () => { localStorage.setItem(KEY, JSON.stringify(state)); progress(); };
  function progress() {
    document.getElementById("progress").textContent =
      cards.filter(c => state[c.dataset.id]?.ok || state[c.dataset.id]?.note?.trim()).length + " reviewed";
  }
  for (const card of cards) {
    const id = card.dataset.id, ok = card.querySelector(".ok"), note = card.querySelector("textarea");
    const s = state[id] || {};
    ok.checked = !!s.ok; note.value = s.note || ""; card.classList.toggle("done", !!s.ok);
    ok.onchange = () => {
      state[id] = { ...state[id], ok: ok.checked };
      card.classList.toggle("done", ok.checked);
      save();
    };
    note.oninput = () => { state[id] = { ...state[id], note: note.value }; save(); };
    card.querySelector("img")?.addEventListener("click", e => e.target.classList.toggle("zoom"));
  }
  document.getElementById("hideDone").onchange = e => document.body.classList.toggle("hide-done", e.target.checked);
  document.getElementById("copy").onclick = async () => {
    const lines = cards.flatMap(c => {
      const s = state[c.dataset.id] || {};
      if (s.note?.trim()) return [c.dataset.id + ": " + s.note.trim()];
      return s.ok ? [] : [c.dataset.id + ": (not reviewed)"];
    });
    await navigator.clipboard.writeText(lines.length ? lines.join("\\n") : "All exercises look right.");
    const button = document.getElementById("copy");
    button.textContent = "Copied ✓";
    setTimeout(() => (button.textContent = "Copy my notes"), 1500);
  };
  progress();
</script></body></html>
"""

if __name__ == "__main__":
    sys.exit(main())
