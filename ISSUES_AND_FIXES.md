# 発見された問題と修正案

## 問題点一覧

### 1. 価格測定の完全な欠落 ⚠️ **最重要**
**症状**：
- 50ms, 100ms, 250ms後の価格データがすべて空欄
- 500ms後も大部分が欠落

**原因**：
1. `align_tolerance_ms`が5msと厳しすぎる（pricing.py）
2. bookTickerキャッシュサイズが100件と少ない
3. フォールバック機能がない
4. bookTickerストリームの処理優先度が低い可能性

**修正案**：
```python
# pricing.py の修正
self.align_tolerance_ms = 50  # 5ms → 50ms
self.book_cache_size = 1000  # 100 → 1000
# フォールバック機能を追加（最新の既知価格を使用）
```

### 2. 異常な偏り比率値 ⚠️ **重要**
**症状**：
- skew_ratio: 42,084,000,000,000など異常値
- 片側のみの取引時に発生

**原因**（trigger.py 152-154行）：
```python
epsilon = 1e-12  # 小さすぎる
min_side = max(epsilon, min(buy_qty, sell_qty))
```

**修正案**：
```python
# より合理的な値に修正
epsilon = 0.001  # 1e-12 → 0.001
# または比率に上限を設定
ratio = min(max_side / min_side, 10000)  # 上限10,000
```

### 3. 処理遅延が恒常的に高い（500ms以上）⚠️ **重要**
**症状**：
- すべてのトリガーで500ms以上の遅延
- 目標50ms以下を大幅に超過

**原因**：
1. 価格測定の待機時間（最大500ms）
2. 同期的な処理が多い
3. ログ出力のオーバーヘッド

**修正案**：
- 価格測定を非同期化
- ログレベルの最適化
- 不要な処理の削減

### 4. トリガー頻度が低すぎる
**症状**：
- 5分間で2-6件程度のトリガーのみ

**原因**：
- min_qty: 15 BTC（約180万ドル）は高すぎる
- min_notional_usd: 250万ドルも高すぎる

**修正案**：
```yaml
triggers:
  min_qty: 1.0  # 1 BTC（約12万ドル）
  min_notional_usd: 100000  # 10万ドル
  skew_min_ratio: 2.0  # 2.5 → 2.0
```

### 5. bookTickerストリームの処理問題
**症状**：
- bookTickerデータがキャッシュに蓄積されていない可能性

**確認事項**：
1. bookTickerとaggTradeが別クライアントで動作
2. メッセージキューでの競合
3. bookTickerの更新頻度が高すぎてキャッシュが溢れる

## 総合的な修正ファイル

### 修正版 trigger.py
```python
def _check_skew_condition(self, window: WindowData) -> Optional[SkewResult]:
    """偏り条件の判定（修正版）"""
    buy_qty = float(window.q_buy)
    sell_qty = float(window.q_sell)
    
    # より合理的なepsilon値
    epsilon = 0.001  # 1e-12 → 0.001
    max_side = max(buy_qty, sell_qty)
    min_side = max(epsilon, min(buy_qty, sell_qty))
    
    if max_side < epsilon:  # Both zero
        return None
        
    # 比率に上限を設定
    ratio = min(max_side / min_side, 10000.0)
    
    if ratio < self.skew_min_ratio:
        return None
        
    # 優勢側の判定
    dominant_side = "BUY" if buy_qty > sell_qty else "SELL"
    
    # 買い比率
    total_qty = buy_qty + sell_qty
    buy_ratio = buy_qty / total_qty if total_qty > 0 else 0
    
    return SkewResult(
        ratio=ratio,
        dominant_side=dominant_side,
        buy_ratio=buy_ratio
    )
```

### 最適化された設定ファイル（config_optimized.yaml）
```yaml
general:
  environment: "production"
  log_level: "INFO"  # DEBUGは避ける（パフォーマンスに影響）
  timezone: "UTC"

symbol: "BTCUSDT"

window:
  size_ms: 100
  late_allow_ms: 50

measurement:
  horizons_ms: [50, 100, 250, 500]
  align_tolerance_ms: 50  # 5 → 50ms
  price_type: "book_mid"
  baseline_method: "vwap"
  # 新規追加設定
  cache_size: 1000  # bookTickerキャッシュサイズ
  fallback_enabled: true  # フォールバック有効化
  max_wait_ms: 100  # 最大待機時間

triggers:
  skew_min_ratio: 2.0
  min_qty: 1.0  # 15 → 1 BTC
  min_notional_usd: 100000  # 250万 → 10万ドル

websocket:
  url: "wss://fstream.binance.com/stream"
  heartbeat_interval_sec: 10
  ping_timeout_sec: 30
  close_timeout_sec: 10
  max_queue_size: 500000  # 20万 → 50万（増量）
  # 優先度設定（新規）
  priority_streams:
    - "bookTicker"  # bookTickerを優先処理

storage:
  output_dir: "./data/records"
  format: "csv"
  buffer_size: 100  # バッファリング（新規）
  flush_interval_sec: 1  # フラッシュ間隔

monitoring:
  metrics_http_port: 9108
  health_check_port: 9109
  alerts:
    max_processing_latency_ms: 100  # 50 → 100ms（現実的な値）
    min_events_per_sec: 10
    max_queue_utilization: 0.9  # 0.8 → 0.9
```

## 実装優先順位

1. **最優先**：価格測定の修正（pricing_fixed.py の適用）
2. **高優先**：偏り比率の修正（trigger.py の epsilon値変更）
3. **中優先**：設定値の最適化（config_optimized.yaml）
4. **低優先**：パフォーマンス最適化

## テスト手順

```bash
# 1. バックアップ作成
cp -r src src_backup
cp -r config config_backup

# 2. 修正ファイルの適用
cp src/processing/pricing_fixed.py src/processing/pricing.py

# 3. 設定ファイルの更新
cp config/config_optimized.yaml config/config.yaml

# 4. 短時間テスト（5分）
python test/test_single_symbol.py

# 5. ログ確認
tail -f data/records/BTCUSDT_*.csv

# 6. 価格データが記録されているか確認
python -c "
import pandas as pd
import glob
for f in glob.glob('data/records/BTCUSDT_*.csv'):
    df = pd.read_csv(f)
    filled = df[['price_50ms', 'price_100ms', 'price_250ms', 'price_500ms']].notna().sum()
    print(f'{f}: {filled.to_dict()}')
"
```

## 期待される改善

1. **価格測定成功率**: 0% → 80%以上
2. **トリガー頻度**: 2-6件/5分 → 20-50件/5分
3. **処理遅延**: 500ms → 100ms以下
4. **偏り比率**: 正常な範囲（2-1000）に収まる

これらの修正により、システムの信頼性と有用性が大幅に向上するはずです。