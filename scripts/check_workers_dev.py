#!/usr/bin/env python3
"""wrangler の設定で `workers_dev = false` が明示されているかを検査する。

`*.workers.dev` の URL は zone の外にあり、WAF も hostname 単位の Access も効かない。
`workers_dev` を書かないと、route の無い worker は deploy のたびに公開 URL が開く
(dashboard や API で閉じても次の deploy で戻る)。そこで全 worker・全 env に明示させる。

  - PR で追加・変更した wrangler 設定の違反 → error (exit 1)
  - 触っていない既存ファイルの違反           → warning (止めない)

例外は ALLOWED に worker 名で載せる。`preview_urls` は検査しない
(Release Wave の切り替え前の確認が version preview URL を使う)。

  python3 check_workers_dev.py <base-sha> [<repo>]   # base..HEAD の変更分を error
  python3 check_workers_dev.py --all [<repo>]        # 全ファイルを error
"""

import json
import re
import subprocess
import sys
import tomllib

# workers.dev を開けておく worker と理由。直ったら消す。
ALLOWED = {
    "alc-recorder": "点呼端末のファームが直接接続 (独自ドメインへ移行中)",
    "alc-recorder-staging": "同上 (staging)",
    "cf-billing-monitor": "CI と手動の /trigger が使う (独自ドメイン無し)",
    "auth-worker-staging": "CI の secret fingerprint 検査が使う",
    "ui-preview": "preview の配信元",
    "alc-dtako-staging": "結合テスト用。Cloudflare Access で保護",
    "alc-vein-staging": "結合テスト用。Cloudflare Access で保護",
    "lab-emscripten-staging": "結合テスト用。Cloudflare Access で保護",
    "lab-unknown-staging": "結合テスト用。Cloudflare Access で保護",
    "lab-probe-emscripten-staging": "結合テスト用。Cloudflare Access で保護",
    "lab-probe-unknown-staging": "結合テスト用。Cloudflare Access で保護",
}

CONFIG = re.compile(r"(^|/)wrangler[^/]*\.(toml|jsonc?)$")
# 文字列 | 行コメント | ブロックコメント | 閉じ括弧の前の余分なカンマ
JSONC = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.S)
TRAILING = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])', re.S)


def parse(path, text):
    if path.endswith(".toml"):
        return tomllib.loads(text)
    text = JSONC.sub(lambda m: m[1] or "", text)
    return json.loads(TRAILING.sub(lambda m: m[1] or "", text))


def violations(cfg):
    """[(worker 名, 場所, 値)] — 明示の false でないもの。env は top の値を継承する。"""
    if "pages_build_output_dir" in cfg:  # Pages には workers_dev が無い
        return []
    top = cfg.get("workers_dev")
    name = cfg.get("name", "")
    scopes = [(name, "トップレベル", top)]
    for env, table in cfg.get("env", {}).items():
        scopes.append((table.get("name", f"{name}-{env}"), f"env.{env}", table.get("workers_dev", top)))
    return [s for s in scopes if s[2] is not False and s[0] not in ALLOWED]


def main(argv):
    if not argv:
        sys.exit(__doc__)
    base, repo = argv[0], argv[1] if len(argv) > 1 else "."

    def git(*args):
        return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True).stdout

    files = [f for f in git("ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0") if CONFIG.search(f)]
    if base == "--all":
        changed = set(files)
    else:
        changed = set(git("diff", "-z", "--name-only", f"{base}...HEAD").split("\0"))

    failed = False
    for path in files:
        level = "error" if path in changed else "warning"
        try:
            found = [
                f"{where} ({name}) の workers_dev が {'未指定' if value is None else value}"
                for name, where, value in violations(parse(path, git("show", f"HEAD:{path}")))
            ]
        except ValueError as e:  # TOMLDecodeError / JSONDecodeError
            found = [f"読めない: {e}"]
        for msg in found:
            print(f"::{level} file={path},title=workers_dev::{msg}。`workers_dev = false` を明示してください")
        failed |= bool(found) and level == "error"
        if not found:
            print(f"OK: {path}")
    if failed:
        print("例外が要る worker は ippoan/ci-workflows の scripts/check_workers_dev.py の ALLOWED に理由つきで足す")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
