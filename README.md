# EDEN

最新技術動向を6時間ごとに自動収集する公開フィードです。
GitHub Actions が `scripts/fetch_feed.py` を実行し、`latest.md` と `data/latest.json` を更新します。
認証は Actions の `GITHUB_TOKEN` のみを使用し、機密情報・個人情報は含みません。

## 最新フィード

- latest.md: https://github.com/ecstasy8008/EDEN/blob/main/latest.md
- Raw: https://raw.githubusercontent.com/ecstasy8008/EDEN/main/latest.md
- JSON: https://raw.githubusercontent.com/ecstasy8008/EDEN/main/data/latest.json

## 監視対象

1. PS5 ELF・自作ユーティリティ
   - リポジトリ: lucaszhongsj/ps5-payloads-atlas, itsPLK/ps5-payloads-mirror, windystrife/ps5-vicefx, ps5-payload-dev/elfldr
   - キーワード検索: `ps5 payload`, `ps5 elf`
2. エミュレータ関連
   - リポジトリ: PCSX2/pcsx2, shadps4-emu/shadPS4
3. Muse関連（Meta AI）
   - GitHubトピック: `muse-ai`
4. Android / 自作・ツール関連
   - GitHubトピック: `android-emulator`

各ジャンルで直近48時間の Releases / 最新コミット / 注目PR / トピック・キーワード別の最新更新リポジトリを収集します。

## 対象リポジトリの追加・削除

`scripts/fetch_feed.py` の `GENRES` を編集してください。

- 特定リポジトリを監視: 対象ジャンルの `"repos"` に `"owner/repo"` を追加（削除は行を消す）
- キーワード検索を追加: `"searches"` に `("表示名", "検索クエリ")` を追加
- トピック監視を追加: `"topics"` にトピック名を追加

変更を push すると、次回の自動実行（6時間ごと）または手動実行（Actions → Update feed → Run workflow）から反映されます。

## 仕組み

- `.github/workflows/update-feed.yml`: cron `0 */6 * * *`（6時間ごと）＋ `workflow_dispatch`（手動実行）
- `scripts/fetch_feed.py`: GitHub REST API で取得し、ジャンル別に `latest.md` / `data/latest.json` を上書き出力。末尾に前回からの差分サマリーとエラーログを含みます
- 差分がある場合のみ自動コミット＆プッシュします
