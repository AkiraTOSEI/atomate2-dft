# plan.md

## 目的

`spec.md` で定義した以下を実装する。

- MatterGen / MEGNet の元データ取得
- schema inspection
- 0.0-5.0 eV の bin サンプリング
- `reference_bandgap.csv` 生成
- `notes.md` / `schema_inspection.md` 生成
- `proposed_poscars_bandgap/<subdir>/` への POSCAR 群出力
- `material_summary.csv` 生成
- smoke test 2 件 / full run 50 件を同一コードパスで作れる driver

今回の計画では、既存の DFT 実行 workflow は原則変更しない。  
主対象は dataset preparation 側と、その出力を既存 workflow に接続する adapter である。

## 前提

- Python 実行環境は `atomate2` conda env を使う
- MatterGen と MEGNet は別 workspace に出力する
- DFT workflow に渡す単位は `proposed_poscars_bandgap/<subdir>/`
- `<subdir>` 直下に `.vasp` 群と `material_summary.csv` を同居させる
- 既存 reader の調査結果から、`material_summary.csv` は少なくとも `mp_id` 列を持ち、かつ `mp_id` を 3 列目に置く
- 将来 `compute_convex_hull.py` にも流せるよう、`source` 列も持たせる前提で実装する
- 実装は fail fast を優先し、握り潰しはしない

## 実装方針

- 共通ロジックは 1 つの utility ファイルに寄せる
- dataset 固有処理は MatterGen / MEGNet で別 CLI に分ける
- smoke / full の違いは件数パラメータだけにし、分岐ロジックは増やさない
- `notes.md` と `schema_inspection.md` は、判断理由と schema 差分を残すための副産物として自動生成する
- download, inspect, sample, export を同じスクリプトの中で順に処理できるようにする
- ただし unit test しやすいよう、I/O と純ロジックは関数レベルでは分ける

## 予定ファイル

最小構成として以下を想定する。

- `scripts/bandgap_ref_utils.py`
- `scripts/prepare_mattergen_ref.py`
- `scripts/prepare_megnet_ref.py`
- `scripts/prepare_bandgap_ref_datasets.py`
- `tests/test_bandgap_ref_utils.py`
- `tests/test_prepare_mattergen_ref.py`
- `tests/test_prepare_megnet_ref.py`

役割は以下。

| ファイル | 役割 |
| --- | --- |
| `scripts/bandgap_ref_utils.py` | 共通 sampling、ID 正規化、CSV schema、workspace 作成、notes 出力 helper |
| `scripts/prepare_mattergen_ref.py` | MatterGen 取得、header 確認、3 split 読込、sampling、POSCAR / CSV 出力 |
| `scripts/prepare_megnet_ref.py` | MEGNet 取得、schema inspection、ID 決定、sampling、POSCAR / CSV 出力 |
| `scripts/prepare_bandgap_ref_datasets.py` | dataset / mode 指定で MatterGen / MEGNet を順に呼ぶ driver |
| `tests/*` | sampling、schema 変換、ID 生成、CSV 出力のローカル検証 |

必要以上に抽象化せず、共通化は「sampling と出力 helper」までに留める。

## フェーズ

### Phase 1: 共通 utility と出力 schema を固める

目的:
- MatterGen / MEGNet の双方で再利用する最小ロジックを先に固定する

作業:
- band gap 範囲フィルタ関数を実装
- 10 bin 生成関数を実装
- bin ごとの目標件数選定ロジックを実装
- 候補不足時の隣接 bin 補完ロジックを実装
- `structure_id` の filesystem-safe 化 helper を実装
- `reference_bandgap.csv` の writer を実装
- `material_summary.csv` の writer を実装
- `notes.md` 追記 helper を実装
- dataset workspace / `<subdir>` 作成 helper を実装

この phase の完了条件:
- pure function 部分を unit test で検証できる
- `material_summary.csv` の出力列順を固定できる

### Phase 2: `material_summary.csv` adapter を確定する

目的:
- 既存 workflow との接続仕様をコード上でも固定する

作業:
- 現行 reader に合わせて `material_summary.csv` の最小列を定義する
- 想定 schema は `dataset_name`, `source`, `mp_id` を基本とする
- `mp_id` を 3 列目に出力する writer を作る
- `<subdir>/material_summary.csv` と `<subdir>/*.vasp` が 1 セットになる前提をコードに反映する
- dataset workspace で `<BG_CAL_SCRIPT>` を実行できるよう、`template_ws` copy/symlink の helper を用意する

この phase の完了条件:
- `template_ws/calculate_bandgap.py` と `template_ws/submit_all_jobs_bandgap.sh` が読む想定に合う CSV を生成できる

### Phase 3: MatterGen pipeline を実装する

目的:
- `mp_20` を対象に、raw CSV から smoke/full 用出力を作れるようにする

作業:
- MatterGen repo が無ければ clone する処理を実装
- `git lfs pull` と unzip を行う処理を実装
- `train.csv`, `val.csv`, `test.csv` の探索を実装
- 3 split の header を確認し、差異があれば `notes.md` に記録する
- `material_id`, `cif`, `dft_band_gap` の存在確認を実装
- `dft_band_gap` の numeric 変換と欠損除外を実装
- split 情報と source 情報を保持したまま連結する
- sampling を適用する
- `Structure.from_str(cif, fmt="cif")` で復元する
- `structure_id = material_id` で `.vasp` を書く
- `reference_bandgap.csv` を書く
- `material_summary.csv` を `<subdir>` へ書く
- skip した候補と補欠採用を `notes.md` に残す

この phase の完了条件:
- MatterGen smoke 2 件分の `<subdir>` を生成できる

### Phase 4: MEGNet pipeline を実装する

目的:
- MEGNet raw JSON の実 schema に従って smoke/full 用出力を作れるようにする

作業:
- figshare 取得処理を実装
- raw JSON を `<MEGNET_RAW_DIR>/mp.2018.6.1.json` として扱う
- JSON root 型の inspection を実装
- record list 正規化を実装
- 最初の 1 record の key 一覧を `schema_inspection.md` に出力する
- `structure` / `band_gap` / ID 相当列の検出を実装
- 必要なら `structure_id = megnet_{source_index:06d}` を採番する
- numeric 変換と欠損除外を実装
- sampling を適用する
- `Structure.from_str(..., fmt="cif")` で復元する
- `.vasp`、`reference_bandgap.csv`、`material_summary.csv` を出力する
- schema 差分と skip 理由を `notes.md` に残す

この phase の完了条件:
- MEGNet smoke 2 件分の `<subdir>` を生成できる
- `schema_inspection.md` が必ず出る

### Phase 5: 共通 driver を実装する

目的:
- dataset / mode 指定で同一コードパスを叩けるようにする

作業:
- `--dataset mattergen|megnet|all` を受ける
- `--mode smoke|full` を受ける
- `--download-if-missing` を受ける
- `--subdir-suffix` を受ける
- mode に応じて件数パラメータだけを切り替える
- 出力先 workspace を自動生成する

想定例:

```bash
python scripts/prepare_bandgap_ref_datasets.py --dataset mattergen --mode smoke --download-if-missing
python scripts/prepare_bandgap_ref_datasets.py --dataset megnet --mode smoke --download-if-missing
python scripts/prepare_bandgap_ref_datasets.py --dataset all --mode full --download-if-missing
```

この phase の完了条件:
- MatterGen / MEGNet の両方を同じ driver から起動できる

### Phase 6: ローカル検証と smoke 実行前確認

目的:
- DFT 投入前に、dataset preparation の出力が仕様通りか確認する

作業:
- unit test を `pytest` で実行する
- smoke mode で出力された `reference_bandgap.csv` を目視確認する
- `<subdir>` に `.vasp` が 2 件あることを確認する
- `material_summary.csv` の列順と `mp_id` 3 列目を確認する
- MatterGen / MEGNet の `notes.md` と `schema_inspection.md` を確認する
- dataset workspace で `<BG_CAL_SCRIPT>` を実行できる形になっているか確認する

この phase の完了条件:
- smoke 実行前に必要なファイルが一式揃っている

## 検証計画

テストは 2 層で行う。

1. pure logic の unit test
- bin 分割
- 候補不足時の補完順
- random seed = 42 の再現性
- `structure_id` 正規化
- `reference_bandgap.csv` の列 schema
- `material_summary.csv` の列順

2. fixture ベースの parser test
- MatterGen 風 CSV の最小 fixture
- MEGNet 風 JSON の最小 fixture
- schema 差分が `notes.md` / `schema_inspection.md` に反映されること

network や実データ依存の処理は unit test に入れず、CLI の手動確認で扱う。

## 実装順

実装順は以下で進める。

1. `bandgap_ref_utils.py`
2. `prepare_mattergen_ref.py`
3. `prepare_megnet_ref.py`
4. `prepare_bandgap_ref_datasets.py`
5. `tests/`
6. smoke 出力の実確認

この順にすると、sampling と CSV schema を先に固定できるため、dataset ごとの差分を狭い範囲に閉じ込められる。

## 既知のリスク

- MatterGen の unzip 後パスが `spec.md` 想定と異なる可能性がある
- MEGNet の JSON schema が想定と違う可能性がある
- `figshare` / Git LFS の download はネットワーク依存で失敗し得る
- `setup_bandgap_workspaces_and_submit_jobs.sh` は相対パス前提のため、dataset workspace 側の `cwd` を誤ると動かない
- `material_summary.csv` は現行 reader には合っても、将来 reader が増えると列追加が必要になる可能性がある

## 今回の実装でやらないこと

- DFT job スクリプトの大規模変更
- `setup_bandgap_workspaces_and_submit_jobs.sh` 自体のロジック変更
- `relax_bandgap.py` の skip / DB 登録経路の整理
- 再計算後の集計スクリプト詳細
- `alex_mp_20` の full 対応

まずは `mp_20` と `megnet_mp2018_6_1` の smoke/full 準備コードを最小実装で成立させる。
