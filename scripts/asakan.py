#!/usr/bin/env python3
"""asakan: 朝刊フォルダの号データを更新し、朝刊ページ(index.html)を組み立てる。

使い方:
  python3 asakan.py add   <朝刊フォルダ> <今日の号.json>
  python3 asakan.py build <朝刊フォルダ>

朝刊フォルダには config.json(設定)と editions.json(号の配列、新しい順)を置く。
標準ライブラリだけで動く。
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

MAX_EDITIONS = 60
PLACEHOLDER = "__ASAKAN_DATA__"
TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "template.html"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Problem(Exception):
    """利用者に1行で伝えるエラー。"""


def read_json(path, label):
    if not path.exists():
        raise Problem(f"{label} が見つかりません: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise Problem(f"{label} を読めません(JSON が壊れています): {e}")


def write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".asakan-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def check_config(config):
    if not isinstance(config, dict):
        raise Problem("config.json はオブジェクト({ ... })にしてください")
    for key in ("title", "theme"):
        if not isinstance(config.get(key), str) or not config[key].strip():
            raise Problem(f"config.json に {key} がありません")
    sections = config.get("sections")
    if not isinstance(sections, list) or not sections:
        raise Problem("config.json の sections に欄を1つ以上入れてください")
    for s in sections:
        if not isinstance(s, dict) or not s.get("key") or not s.get("title"):
            raise Problem("config.json の sections の各欄には key と title が必要です")


def check_edition(ed, label="号"):
    if not isinstance(ed, dict):
        raise Problem(f"{label} はオブジェクト({{ ... }})にしてください")
    date = ed.get("date")
    if not isinstance(date, str) or not DATE_RE.match(date):
        raise Problem(f"{label} の date は YYYY-MM-DD の形にしてください(今の値: {date!r})")
    if not isinstance(ed.get("headline"), str) or not ed["headline"].strip():
        raise Problem(f"{label} に headline がありません")
    if not isinstance(ed.get("sections"), list):
        raise Problem(f"{label} の sections は配列にしてください")


def load_editions(folder, required):
    path = folder / "editions.json"
    if not path.exists() and not required:
        return []
    editions = read_json(path, "editions.json")
    if not isinstance(editions, list):
        raise Problem("editions.json は配列([ ... ])にしてください")
    for i, ed in enumerate(editions):
        check_edition(ed, f"editions.json の {i + 1} 番目の号")
    return editions


def build(folder, editions=None):
    config = read_json(folder / "config.json", "config.json")
    check_config(config)
    if editions is None:
        editions = load_editions(folder, required=True)
    if not TEMPLATE.exists():
        raise Problem(f"ひな形が見つかりません: {TEMPLATE}")
    template = TEMPLATE.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise Problem("ひな形に差し込み口がありません")
    data = json.dumps({"config": config, "editions": editions}, ensure_ascii=False)
    # <script> の中に安全に置けるようにする(本文に </script> が入っていても壊れない)
    data = data.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    data = data.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    write_atomic(folder / "index.html", template.replace(PLACEHOLDER, data))
    return len(editions)


def add(folder, edition_file):
    edition = read_json(edition_file, "今日の号のファイル")
    check_edition(edition, "今日の号")
    config = read_json(folder / "config.json", "config.json")
    check_config(config)
    editions = [e for e in load_editions(folder, required=False) if e["date"] != edition["date"]]
    editions.append(edition)
    editions.sort(key=lambda e: e["date"], reverse=True)
    editions = editions[:MAX_EDITIONS]
    write_atomic(
        folder / "editions.json", json.dumps(editions, ensure_ascii=False, indent=1) + "\n"
    )
    return build(folder, editions)


def main(argv):
    if len(argv) == 3 and argv[1] == "build":
        folder = Path(argv[2]).expanduser()
        action = lambda: build(folder)
    elif len(argv) == 4 and argv[1] == "add":
        folder = Path(argv[2]).expanduser()
        action = lambda: add(folder, Path(argv[3]).expanduser())
    else:
        print(__doc__.strip(), file=sys.stderr)
        return 1
    try:
        if not folder.is_dir():
            raise Problem(f"朝刊フォルダが見つかりません: {folder}")
        count = action()
    except Problem as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    print(f"OK: {folder / 'index.html'} を作りました(全 {count} 号)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
