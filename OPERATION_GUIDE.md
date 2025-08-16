# 運用ガイド - Binance Volume Trader Bot

## クイックスタート

### 1. 初回セットアップ
```bash
# 依存関係インストール
pip install -r requirements.txt

# 設定確認
python -c "from src.config import ConfigLoader; ConfigLoader('config/config.yaml').load()"
```

### 2. テスト実行（推奨）
```bash
# 低閾値でのテスト（5分間）
python test_single_symbol.py
```

### 3. 本番実行
```bash
# 通常起動
python run.py

# バックグラウンド実行（Windows）
start /B python run.py > logs/bot_%date%.log 2>&1

# バックグラウンド実行（Linux/Mac）
nohup python run.py > logs/bot_$(date +%Y%m%d).log 2>&1 &
```

## 推奨設定値

### 低ボラティリティ市場（通常時）
```yaml
triggers:
  skew_min_ratio: 3.0      # 厳しめの偏り条件
  min_qty: 50               # 高めの数量閾値
  min_notional_usd: 5000000 # 5百万ドル
```

### 高ボラティリティ市場（重要イベント時）
```yaml
triggers:
  skew_min_ratio: 2.0      # 緩めの偏り条件
  min_qty: 100              # より高い数量閾値
  min_notional_usd: 10000000 # 1千万ドル
```

### テスト用設定
```yaml
triggers:
  skew_min_ratio: 1.5      # 非常に緩い条件
  min_qty: 0.1              # 最小限の数量
  min_notional_usd: 0       # 金額条件無効
```

## 監視すべき指標

### リアルタイム監視

1. **処理遅延**
   - 正常: < 50ms
   - 警告: 50-100ms
   - 危険: > 100ms

2. **トリガー頻度**
   - 正常: 10-100回/時間
   - 異常: < 1回/時間 または > 1000回/時間

3. **接続状態**
   ```bash
   # ヘルスチェック
   curl http://localhost:9109/health | jq .
   ```

4. **ディスク使用量**
   ```bash
   # データディレクトリサイズ確認
   du -sh data/records/
   ```

## データ分析例

### Pythonでの分析
```python
import pandas as pd
import matplotlib.pyplot as plt

# データ読み込み
df = pd.read_csv('data/records/BTCUSDT_20250814_164604.csv')

# 基本統計
print(f"トリガー数: {len(df)}")
print(f"平均偏り比率: {df['skew_ratio'].mean():.2f}")
print(f"買い優勢率: {(df['dominant_side'] == 'BUY').mean():.2%}")

# 偏りと価格変動の相関
df['return_100ms'].dropna().corr(df['skew_ratio'])

# 時間帯別分析
df['hour'] = pd.to_datetime(df['timestamp']).dt.hour
hourly_stats = df.groupby('hour').agg({
    'skew_ratio': 'mean',
    'return_100ms': 'mean',
    'total_qty': 'sum'
})

# 可視化
fig, axes = plt.subplots(2, 2, figsize=(12, 8))

# 偏り分布
axes[0, 0].hist(df['skew_ratio'], bins=50)
axes[0, 0].set_title('Skew Ratio Distribution')

# リターン分布
axes[0, 1].hist(df['return_100ms'].dropna(), bins=50)
axes[0, 1].set_title('100ms Return Distribution')

# 偏り vs リターン
axes[1, 0].scatter(df['skew_ratio'], df['return_100ms'])
axes[1, 0].set_title('Skew vs Return')

# 時系列
axes[1, 1].plot(pd.to_datetime(df['timestamp']), df['total_qty'])
axes[1, 1].set_title('Volume Over Time')

plt.tight_layout()
plt.show()
```

### SQLでの分析（CSVをインポート後）
```sql
-- 優勢側別の統計
SELECT 
    dominant_side,
    COUNT(*) as trigger_count,
    AVG(skew_ratio) as avg_skew,
    AVG(return_100ms) as avg_return_100ms,
    SUM(total_qty) as total_volume
FROM triggers
GROUP BY dominant_side;

-- 高偏り時のパフォーマンス
SELECT 
    CASE 
        WHEN skew_ratio < 3 THEN 'Low'
        WHEN skew_ratio < 10 THEN 'Medium'
        ELSE 'High'
    END as skew_level,
    COUNT(*) as count,
    AVG(return_100ms) as avg_return
FROM triggers
WHERE return_100ms IS NOT NULL
GROUP BY skew_level;

-- 時間帯別分析
SELECT 
    EXTRACT(HOUR FROM timestamp) as hour,
    COUNT(*) as triggers,
    AVG(total_qty) as avg_volume,
    AVG(ABS(return_100ms)) as avg_volatility
FROM triggers
GROUP BY hour
ORDER BY hour;
```

## トラブル対応

### 緊急停止
```bash
# プロセス確認
ps aux | grep "python.*run.py"

# 停止（Linux/Mac）
pkill -f "python.*run.py"

# 停止（Windows）
taskkill /F /IM python.exe
```

### ログ確認
```bash
# 最新のエラーを確認
grep ERROR logs/bot_*.log | tail -20

# WebSocket接続状態を確認
grep "WebSocket" logs/bot_*.log | tail -10

# トリガー履歴を確認
grep "Trigger detected" logs/bot_*.log | tail -10
```

### データ復旧
```bash
# バックアップ作成
tar -czf backup_$(date +%Y%m%d).tar.gz data/records/

# 破損ファイルの確認
python -c "
import pandas as pd
import glob
for file in glob.glob('data/records/*.csv'):
    try:
        df = pd.read_csv(file)
        print(f'OK: {file} ({len(df)} rows)')
    except Exception as e:
        print(f'ERROR: {file} - {e}')
"
```

## パフォーマンスチューニング

### CPU使用率が高い場合
1. ログレベルをINFOに設定
2. 不要なデバッグ出力を無効化
3. Prometheusメトリクスの更新頻度を下げる

### メモリ使用量が多い場合
1. max_queue_sizeを小さくする（例: 100000）
2. ファイルローテーション間隔を短くする
3. 古いデータファイルを定期的に削除

### ディスクI/Oが高い場合
1. CSVの代わりにParquet形式を使用（要実装）
2. RAMディスクを使用
3. SSDへの移行

## セキュリティ

### 推奨事項
1. 専用ユーザーで実行
2. ファイアウォールで不要なポートをブロック
3. ログファイルの定期的な削除
4. 設定ファイルの権限を制限

```bash
# ファイル権限設定
chmod 600 config/config.yaml
chmod 755 run.py
chmod 700 data/
```

## 定期メンテナンス

### 日次タスク
- ログファイルのローテーション
- ディスク使用量の確認
- エラーログの確認

### 週次タスク
- データのバックアップ
- パフォーマンス統計の確認
- 設定値の見直し

### 月次タスク
- システムアップデート
- 依存関係の更新
- 古いデータのアーカイブ

## よくある質問（FAQ）

**Q: トリガーが全く発生しない**
A: 閾値が高すぎる可能性があります。min_qtyを1.0、skew_min_ratioを2.0に下げてテストしてください。

**Q: トリガーが多すぎる**
A: 閾値を上げてください。min_qtyを50以上、skew_min_ratioを3.0以上に設定することを推奨します。

**Q: 価格データ（price_XXms）が空欄**
A: bookTickerストリームが正常に動作していない可能性があります。ログを確認してください。

**Q: offset_msが大きい**
A: システム時刻がずれています。NTPサービスを有効にしてください。

**Q: CSVファイルが大きすぎる**
A: rotation.interval_secを短く（例: 60）、max_files_per_symbolを小さく（例: 100）設定してください。

---

最終更新: 2025年8月14日