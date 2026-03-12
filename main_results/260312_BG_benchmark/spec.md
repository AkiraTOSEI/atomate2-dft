set_handling_spec.md

## 1. 目的

このファイルは、以下 2 種類の元データセットを扱い、参照 band gap と再計算 band gap の比較ベンチマーク用入力を作成するための **データセット取り扱い仕様** である。

対象:
- MatterGen の元データセット
- MEGNet の元データセット

この仕様がカバーする範囲:
- 元データの取得
- 元データ schema の確認
- band gap 参照値の抽出
- 構造の復元
- POSCAR の書き出し
- `reference_bandgap.csv` の作成
- `material_summary.csv` の作成
- smoke test 用の最小実行
- full run 用の 50 件選定

この仕様が **直接はカバーしない** 範囲:
- DFT ジョブ自体の実装変更
- `setup_bandgap_workspaces_and_submit_jobs.sh` のロジック変更
- 再計算後の統計集計ロジック詳細
- 学習済みモデルの訓練や評価

---

## 2. 変数とディレクトリ

以下の変数名をこの仕様内で使う。

```text
<REPO_ROOT>        = /home/afujii/coding/atomate_dft
<WORK_DIR>         = <REPO_ROOT>/workspace/Codex_BG_ref
<BG_CAL_SCRIPT>    = <WORK_DIR>/setup_bandgap_workspaces_and_submit_jobs.sh
<SUMMARIZE_SCRIPT> = <WORK_DIR>/summarize_bandgap_ref_cal.py

<MATTERGEN_REPO>   = <WORK_DIR>/external/mattergen
<MEGNET_RAW_DIR>   = <WORK_DIR>/raw_megnet

<MATTERGEN_WS>     = <WORK_DIR>/mattergen_ref
<MEGNET_WS>        = <WORK_DIR>/megnet_ref
<DATASET_WS>       = <MATTERGEN_WS> または <MEGNET_WS>
<DATASET_TEMPLATE> = <DATASET_WS>/template_ws
<DATASET_SUBDIR>   = dataset 名と run 種別が分かる subdir 名
<POSCAR_CASE_DIR>  = <DATASET_WS>/proposed_poscars_bandgap/<DATASET_SUBDIR>
```

Codex は必要に応じて以下の補助ファイルを作成してよい。

```text
<DATASET_WS>/notes.md
<DATASET_WS>/schema_inspection.md
<DATASET_WS>/reference_bandgap.csv
<DATASET_WS>/proposed_poscars_bandgap/
<DATASET_TEMPLATE>/
<POSCAR_CASE_DIR>/
<POSCAR_CASE_DIR>/material_summary.csv
```

Codex は必要に応じて、以下のような dataset preparation 用コードを
`<WORK_DIR>` 直下または `<WORK_DIR>/scripts/` 配下に作成してよい。

- MatterGen ダウンロード / schema inspection / サンプリング / POSCAR 書き出し / CSV 生成コード
- MEGNet ダウンロード / schema inspection / サンプリング / POSCAR 書き出し / CSV 生成コード
- 共通 utility コード

`<BG_CAL_SCRIPT>` を dataset workspace 用に実行する場合は、
current working directory を `<DATASET_WS>` にし、
`<DATASET_TEMPLATE>` には `<WORK_DIR>/template_ws` の copy または symlink を置いてよい。
このとき `<BG_CAL_SCRIPT>` が参照する `./proposed_poscars_bandgap/*/` は
`<DATASET_WS>/proposed_poscars_bandgap/*/` を意味する。

---

## 3. 絶対条件

1. MatterGen と MEGNet は **必ず別 workspace** にすること
2. まずは full 50 件ではなく、**各データセット 2 件ずつ**で smoke test を行うこと
3. 元データの schema を勝手に決め打ちしないこと
4. MEGNet 側は、**ダウンロード直後に必ず 1 件だけ inspection** して schema を確認すること
5. 参照 band gap は、元データにある値をそのまま使い、勝手に補正しないこと
6. `reference_bandgap.csv` には、参照値だけでなく **出所情報** を必ず残すこと
7. `material_summary.csv` の header / 列順は、**`<BG_CAL_SCRIPT>` またはその下流の reader 実装を調べて一致させること**
8. ただし識別子として使われる列には、必ず **POSCAR の stem** を入れること
9. 途中で想定 schema と実データが違った場合、その差分は `<DATASET_WS>/notes.md` に残すこと
10. 構造復元に失敗したデータは黙って捨てず、skip 理由を `notes.md` に残した上で別候補で補完すること
11. DFT workflow に渡す POSCAR 群は、必ず `<DATASET_WS>/proposed_poscars_bandgap/<DATASET_SUBDIR>/` にまとめること
12. `<DATASET_SUBDIR>` は dataset 由来を区別できる名前にすること
13. `<DATASET_SUBDIR>` 直下には、選定した `.vasp` 群と `material_summary.csv` を同居させること

---

## 4. 共通サンプリング方針

参照 band gap の比較ベンチマークは、以下のルールで対象構造を選ぶ。

### 4.1 対象 band gap 範囲
- 対象範囲は **0.0–5.0 eV**
- 0.0 は含めてよい
- 5.0 ちょうどは最終 bin に含めてよい

### 4.2 bin 分割
- 0.5 eV 幅の 10 bin に分ける
- bin 例:
  - [0.0, 0.5)
  - [0.5, 1.0)
  - ...
  - [4.5, 5.0]

### 4.3 目標件数
- full run では **各データセット 50 件**
- 原則として **各 bin から 5 件ずつ**
- smoke test では **各データセット 2 件**

### 4.4 候補不足時の補完
- ある bin の候補数が不足する場合、その bin は全件採用する
- 不足分は、**隣接 bin から bin 中心に近い順** に補完する
- tie がある場合は random seed = 42 を使って決定する

### 4.5 除外条件
以下のレコードは候補から除外する。
- band gap が NaN / null / 欠損
- band gap が数値でない
- band gap が 0.0–5.0 eV 範囲外
- 構造が復元できない
- POSCAR 書き出しに失敗する
- structure ID が最終的に一意にならない

---

## 5. 共通出力仕様

各 dataset workspace では、少なくとも以下を作る。

### 5.1 `reference_bandgap.csv`
このファイルを、後続の比較処理における **authoritative source** とする。

必須列:
- `dataset_name`
- `structure_id`
- `reference_bandgap_eV`
- `source_material_id`
- `source_split`
- `source_index`
- `raw_source`
- `bandgap_column`
- `id_origin`
- `note`

列の意味:
- `dataset_name`  
  例: `mattergen_mp20`, `mattergen_alex_mp20`, `megnet_mp2018_6_1`
- `structure_id`  
  このベンチマークで使う一意 ID。POSCAR stem と一致させる
- `reference_bandgap_eV`  
  元データに記録されている band gap
- `source_material_id`  
  元データ側の material id がある場合に入れる。無い場合は空欄可
- `source_split`  
  train / val / test など。無い場合は空欄可
- `source_index`  
  元データ中の index。MatterGen 側で不要なら空欄可
- `raw_source`  
  元ファイルの由来。例: `datasets/mp_20/train.csv`, `mp.2018.6.1.json`
- `bandgap_column`  
  参照値を取った列名。例: `dft_band_gap`, `band_gap`
- `id_origin`  
  `material_id`, `generated_from_index`, `existing_id_column` など
- `note`  
  追加メモ

### 5.2 `proposed_poscars_bandgap/`
このディレクトリの直下には、dataset 由来ごとの `<subdir>` を作る。  
実際に `<BG_CAL_SCRIPT>` に渡す単位は `<subdir>` 1 個であり、選定された各構造は
`<DATASET_WS>/proposed_poscars_bandgap/<subdir>/` に `.vasp` 形式で保存する。

例:

```text
<MATTERGEN_WS>/proposed_poscars_bandgap/mattergen_mp20_smoke/
<MEGNET_WS>/proposed_poscars_bandgap/megnet_mp2018_6_1_smoke/
<MATTERGEN_WS>/proposed_poscars_bandgap/mattergen_mp20_full/
<MEGNET_WS>/proposed_poscars_bandgap/megnet_mp2018_6_1_full/
```

ファイル名:
- `<structure_id>.vasp`

要件:
- `structure_id` は filesystem-safe な文字列にする
- 空白は避ける
- `/` や制御文字は使わない
- 既存ファイルと衝突しないこと

### 5.3 `material_summary.csv`
このファイルは `<BG_CAL_SCRIPT>` との接続用 adapter として作る。

配置場所:
- `<DATASET_WS>/proposed_poscars_bandgap/<subdir>/material_summary.csv`

要件:
- 既存 workflow の parser / reader を確認して、**header と列順を完全に合わせる**
- parser が期待する識別子列には **POSCAR stem** を入れる
- MatterGen 側でも MEGNet 側でも、その識別子列は downstream 上 `mp_id` 扱いでもよい
- ただしここでの `mp_id` は、**本物の Materials Project ID とは限らない**

### 5.4 `notes.md`
必要に応じて以下を記録する。
- 想定 schema と実データ schema の差
- skip した record とその理由
- `material_summary.csv` schema を parser に合わせるために行った判断
- MEGNet の実データ inspection 結果

---

## 6. MatterGen データセットの扱い

## 6.1 方針
MatterGen 側は、まず **`mp_20` を優先** する。  
`alex_mp_20` は optional extension とし、`mp_20` の smoke test / full run が安定してから扱う。

理由:
- `mp_20` の方が軽い
- 参照 band gap 列として `dft_band_gap` を扱う前提が明確
- split ごとの raw CSV を直接読みやすい

## 6.2 取得手順
MatterGen repo を clone し、Git LFS でデータを pull する。

```bash
git clone https://github.com/microsoft/mattergen.git <MATTERGEN_REPO>
cd <MATTERGEN_REPO>

git lfs install

# mp_20
git lfs pull -I data-release/mp-20/ --exclude=""
unzip data-release/mp-20/mp_20.zip -d datasets

# optional: alex_mp_20
git lfs pull -I data-release/alex-mp/alex_mp_20.zip --exclude=""
unzip data-release/alex-mp/alex_mp_20.zip -d datasets
```

注意:
- このベンチマークでは、MatterGen の cache dataset は必須ではない
- まずは raw CSV を直接読むこと
- もし unzipped 後のディレクトリ構成が想定と違う場合は、`find` 等で `train.csv`, `val.csv`, `test.csv` を探索し、結果を `notes.md` に残すこと

## 6.3 探索対象
まず以下を探す。

```text
<MATTERGEN_REPO>/datasets/mp_20/train.csv
<MATTERGEN_REPO>/datasets/mp_20/val.csv
<MATTERGEN_REPO>/datasets/mp_20/test.csv
```

optional extension:
```text
<MATTERGEN_REPO>/datasets/alex_mp_20/train.csv
<MATTERGEN_REPO>/datasets/alex_mp_20/val.csv
<MATTERGEN_REPO>/datasets/alex_mp_20/test.csv
```

## 6.4 MatterGen 側で使う列
MatterGen raw CSV では、少なくとも以下の列を期待する。

- `material_id`
- `cif`
- `dft_band_gap`

Codex は最初に 3 split それぞれについて header を確認し、以下を行うこと:
1. 必要列の存在確認
2. header の差があれば `notes.md` に記録
3. `dft_band_gap` が実際に数値列として読めるか確認
4. 欠損率を軽く確認

もし列名が想定と異なる場合:
- 勝手に無視せず、意味的に対応する列を 1 つ特定する
- その判断理由を `notes.md` に書く
- `bandgap_column` には実際に使った列名を書く

## 6.5 MatterGen 側の処理手順
1. `train.csv`, `val.csv`, `test.csv` を pandas で読む
2. 3 split を連結する
3. `dft_band_gap` を numeric に変換する
4. 欠損や非数値を除外する
5. `0.0 <= dft_band_gap <= 5.0` を満たす候補を抽出する
6. 共通サンプリング方針に従って件数を選ぶ
7. `cif` から `pymatgen.Structure.from_str(cif, fmt="cif")` で構造を復元する
8. `<MATTERGEN_WS>/proposed_poscars_bandgap/<material_id>.vasp` として保存する
9. `reference_bandgap.csv` を保存する

## 6.6 MatterGen 側の ID 規則
- `structure_id = material_id`
- `source_material_id = material_id`
- `source_split = train / val / test`
- `source_index` は各 split 内 row index または連結後 index を使ってよいが、何を使ったか `notes.md` に残すこと
- `dataset_name` は `mattergen_mp20` を使う
- optional extension では `mattergen_alex_mp20` を使う

## 6.7 MatterGen 側の `reference_bandgap.csv` 例
```csv
dataset_name,structure_id,reference_bandgap_eV,source_material_id,source_split,source_index,raw_source,bandgap_column,id_origin,note
mattergen_mp20,mp-1234,1.234,mp-1234,train,57,datasets/mp_20/train.csv,dft_band_gap,material_id,
```

## 6.8 MatterGen 側の失敗時処理
- `cif` が読めない場合は skip して補欠候補を採用する
- 同一 `material_id` が重複する場合は、split をまたいだ重複の有無を確認し、最終 `structure_id` が一意になるように処理する
- 重複解消ルールは `notes.md` に残すこと

---

## 7. MEGNet データセットの扱い

## 7.1 方針
MEGNet 側は、README で案内されている **`MP-crystals-2018.6.1`** を使う。

ただし、この仕様作成時点では **figshare の実配布 JSON を直接 inspection していない**。  
そのため、Codex は実装開始時に **必ず最初に 1 件だけ schema inspection** を行い、その結果に合わせて後続を確定すること。

## 7.2 取得手順
MEGNet 側は figshare から取得する。

方針:
1. figshare の `Graphs_of_materials_project` ページから `MP-crystals-2018.6.1` を取得する
2. ダウンロード物を `<MEGNET_RAW_DIR>/` に置く
3. 展開後、主データ JSON を確認する
4. 主データ JSON は最終的に以下のローカル名で扱ってよい

```text
<MEGNET_RAW_DIR>/mp.2018.6.1.json
```

もしダウンロード後のファイル名が違う場合:
- ローカルで `mp.2018.6.1.json` に rename してよい
- 元ファイル名は `notes.md` に記録すること

## 7.3 MEGNet 側の mandatory schema inspection
最初に以下を行う。

1. JSON root の型を確認する
   - list か
   - dict か
2. root が dict の場合、record list に相当する key を特定する
3. 最初の 1 record の key 一覧を保存する
4. `schema_inspection.md` を作る
5. 期待する key が存在するか確認する

**期待する key（要確認）**
- `structure` : CIF 文字列
- `band_gap` : 参照 band gap
- 可能なら `material_id`
- downstream 実装例では他に `formation_energy_per_atom`, `G`, `K` を持つ場合がある

inspection 結果は必ず以下に残す。
```text
<MEGNET_WS>/schema_inspection.md
```

## 7.4 MEGNet 側で使う列
MEGNet 側では、inspection 後に以下を使う。

最優先:
- `structure`
- `band_gap`

可能なら使う:
- `material_id` あるいは安定 ID に相当する列

もし `material_id` 相当が無い場合:
- 元 JSON 上の index から内部 ID を作る
- 形式:
  - `megnet_000001`
  - `megnet_000002`
  - ...

このとき:
- `structure_id = megnet_{source_index:06d}`
- `source_material_id` は空欄
- `id_origin = generated_from_index`

## 7.5 MEGNet 側の処理手順
1. `<MEGNET_RAW_DIR>/mp.2018.6.1.json` を読む
2. record list に正規化する
3. `band_gap` を numeric に変換する
4. 欠損や非数値を除外する
5. `0.0 <= band_gap <= 5.0` を満たす候補を抽出する
6. 共通サンプリング方針に従って件数を選ぶ
7. `structure` を `pymatgen.Structure.from_str(record["structure"], fmt="cif")` で復元する
8. `<MEGNET_WS>/proposed_poscars_bandgap/<structure_id>.vasp` として保存する
9. `reference_bandgap.csv` を保存する

## 7.6 MEGNet 側の ID 規則
### 7.6.1 安定 ID 列がある場合
- `structure_id = <その列の値>`
- `source_material_id = <その列の値>`
- `id_origin = existing_id_column`

### 7.6.2 安定 ID 列が無い場合
- `structure_id = megnet_{source_index:06d}`
- `source_material_id = ""`
- `id_origin = generated_from_index`

### 7.6.3 `dataset_name`
- `megnet_mp2018_6_1`

## 7.7 MEGNet 側の `reference_bandgap.csv` 例
ID 列が無い場合:
```csv
dataset_name,structure_id,reference_bandgap_eV,source_material_id,source_split,source_index,raw_source,bandgap_column,id_origin,note
megnet_mp2018_6_1,megnet_000057,2.173,,,57,mp.2018.6.1.json,band_gap,generated_from_index,
```

ID 列がある場合:
```csv
dataset_name,structure_id,reference_bandgap_eV,source_material_id,source_split,source_index,raw_source,bandgap_column,id_origin,note
megnet_mp2018_6_1,mp-149,0.000,mp-149,,57,mp.2018.6.1.json,band_gap,existing_id_column,
```

## 7.8 MEGNet 側の失敗時処理
- root schema が想定と違っても止まらず、まず inspection 結果を残す
- `structure` 列名が違う場合は、その実データ schema に従って修正する
- `band_gap` 列名が違う場合は、対応列を特定して使う
- この判断は `notes.md` に必ず書く
- `structure` 復元失敗時は skip し、補欠候補で埋める

---

## 8. `material_summary.csv` の adapter ルール

このファイルは dataset-specific な真実の source ではなく、**既存 DFT workflow への接続用 adapter** として作る。

Codex は必ず以下を行うこと。
1. `<BG_CAL_SCRIPT>` を読む
2. その script が呼ぶ Python / shell / downstream CSV parser があれば追う
3. `material_summary.csv` の header 名、列順、必須列を確認する
4. その期待に合わせて `<POSCAR_CASE_DIR>/material_summary.csv` を作る

ただし以下だけは固定:
- downstream 識別子として使われる列には **POSCAR stem** を入れる
- MatterGen 側でも MEGNet 側でも、その列には `structure_id` を入れる
- その列名が `mp_id` であってもよい
- ここでの `mp_id` は **本物の MP ID に限定しない**

もし parser 調査の結果、「3 列目だけが `mp_id` 扱いで、それ以外は dummy でよい」ことが確認できた場合のみ、その仕様に合わせてよい。  
未確認のまま dummy header を決め打ちしてはいけない。

---

## 9. Smoke test 仕様

full run の前に、**各データセット 2 件ずつ**で smoke test を行う。

### 9.1 smoke test で確認すること
- 元データ読込が通る
- schema inspection が通る
- 2 件選定できる
- 構造復元できる
- POSCAR を書き出せる
- `reference_bandgap.csv` を作れる
- `material_summary.csv` を作れる
- `bash <BG_CAL_SCRIPT>` を投入できる

### 9.2 smoke test の結果として残すもの
各 dataset workspace に以下が存在すること:
- `reference_bandgap.csv`
- `proposed_poscars_bandgap/<subdir>/*.vasp` が 2 件
- `proposed_poscars_bandgap/<subdir>/material_summary.csv`
- `notes.md`（必要なら）
- `schema_inspection.md`（MEGNet は必須）

---

## 10. Full run 仕様

smoke test が安定した後に、各データセット 50 件の full run に進む。

### 10.1 件数
- MatterGen: 50 件
- MEGNet: 50 件

### 10.2 実行要件
- smoke test と同じコードパスを使うこと
- 件数だけ増やすこと
- データ抽出ロジックを smoke test 用と full run 用で分岐させないこと
- 選定の再現性のため random seed = 42 を使うこと

### 10.3 後続工程との接続
full run 完了後、各 dataset workspace には少なくとも以下が存在する想定:
- `reference_bandgap.csv`
- `proposed_poscars_bandgap/<subdir>/*.vasp`
- `proposed_poscars_bandgap/<subdir>/material_summary.csv`

この状態で `<BG_CAL_SCRIPT>` による計算投入を行う。

---

## 11. 実装時のチェックリスト

Codex は実装完了前に、少なくとも以下を自分で確認すること。

### MatterGen
- `train.csv`, `val.csv`, `test.csv` を見つけられるか
- `material_id`, `cif`, `dft_band_gap` が取れるか
- `dft_band_gap` が numeric に変換できるか
- POSCAR 2 件を書けるか
- `reference_bandgap.csv` が正しいか

### MEGNet
- JSON root が list か dict か分かったか
- 最初の 1 record の key 一覧を保存したか
- `structure` と `band_gap` に相当する列を特定したか
- ID 列があるかどうかを確認したか
- ID が無いなら内部 ID 採番を実装したか
- POSCAR 2 件を書けるか
- `reference_bandgap.csv` が正しいか

### 共通
- `structure_id` と POSCAR stem が一致しているか
- `material_summary.csv` が parser と一致しているか
- 想定と違った点を `notes.md` に残したか

---

## 12. 実装方針上の注意

1. MatterGen 側では、**まず raw CSV を直接読む**こと  
   cache dataset は不要

2. MEGNet 側では、**実データ inspection を優先**すること  
   この仕様の key 名は「強い予想」ではあるが、最終的には配布 JSON を見て確定する

3. `reference_bandgap.csv` を dataset truth とし、  
   `material_summary.csv` は workflow adapter と割り切ること

4. 後続集計では、
   - `reference_bandgap.csv`
   - 再計算後の `band_gaps.csv`
   を `structure_id` で join できるようにしておくこと

5. 将来 `alex_mp_20` を追加するときも、  
   同じ interface (`reference_bandgap.csv`, POSCAR, material_summary.csv) を守ること

---

## 13. 最低限の実装成果物

この仕様に基づき、Codex が最低限作るべきもの:
- コードベースの調査結果 `survey.md`
- 実装計画 `plan.md`
- MatterGen 用のデータ準備コード
  - download
  - schema inspection
  - bin サンプリング
  - `reference_bandgap.csv` / `notes.md` / `material_summary.csv` / POSCAR 群 生成
- MEGNet 用のデータ準備コード
  - download
  - schema inspection
  - bin サンプリング
  - `reference_bandgap.csv` / `notes.md` / `schema_inspection.md` / `material_summary.csv` / POSCAR 群 生成
- smoke test 実行に必要な最小 driver
- `reference_bandgap.csv` 作成処理
- POSCAR export 処理
- `material_summary.csv` 生成処理
- 必要なら `notes.md` / `schema_inspection.md` の自動出力

以上。
