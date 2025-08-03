
# 使い方
1. `./proposed_poscars`のディレクトリに各提案材料とその化学系のposcarファイル、並びに`material_summary.csv`をいれる
2. `bash setup_workspaces_and_submit_jobs.sh`を行う。そのとき、anaconda環境はbaseであること
    - このスクリプトを実行すると`./template_ws/`にある実行ファイルがコピーされ、自動的に全部の提案材料のConvex hull計算に必要な計算が行われる
