# Binance Volume Trader Bot

## 概要

Binance Volume Trader Botは、Binance Futures市場における大口取引の検出と価格変動の追跡を行う自動取引分析ツールです。100ミリ秒の時間窓で取引量の偏り（買い/売りの不均衡）を監視し、設定したしきい値を超えた場合にトリガーを発生させ、その後の価格変動を記録します。

## 主な機能

- **リアルタイム取引監視**: WebSocket経由でBinance Futuresの取引データをリアルタイム受信
- **高速データ処理**: 100ミリ秒単位の時間窓で取引を集計
- **大口取引検出**: 設定可能なしきい値に基づく取引量の偏り検出
- **価格追跡**: トリガー発生後の1, 5, 10, 20, 60, 120秒後の価格を自動測定
- **データ記録**: 検出した取引と価格変動をCSVファイルに記録
- **銘柄別ディレクトリ管理**: 各銘柄のデータを専用ディレクトリに整理
- **メトリクス監視**: Prometheus形式でのメトリクス提供（ポート9108）
- **ヘルスチェック**: システム状態の監視（ポート9109）

## 取引ロジックの詳細

### 1. データ収集とストリーム処理

ボットは2つのWebSocketストリームを並行して監視します：

- **aggTrade（集約取引）ストリーム**: 実際の約定データ（価格、数量、買い/売り方向）
- **bookTicker（板情報）ストリーム**: リアルタイムのベストビッド/アスク価格

### 2. 時間窓集計システム

#### 100ms時間窓の仕組み
```
時刻: 1000ms | 1100ms | 1200ms | 1300ms | 1400ms
窓:   [窓1]  | [窓2]  | [窓3]  | [窓4]  | [窓5]
      ↓      ↓       ↓       ↓       ↓
     集計    集計    集計    集計    集計
```

各100ms時間窓内で以下を計算：
- **買い取引の合計量**（BUY）
- **売り取引の合計量**（SELL）
- **総取引量**（TOTAL）
- **取引回数**（買い/売り別）
- **VWAP**（出来高加重平均価格）

### 3. トリガー検出アルゴリズム

#### 偏り比率（Skew Ratio）の計算
```python
dominant_qty = max(buy_qty, sell_qty)
weak_qty = min(buy_qty, sell_qty)
skew_ratio = dominant_qty / (weak_qty + epsilon)
```

ここで：
- `epsilon = 0.001`：ゼロ除算防止と極端な比率の抑制
- `dominant_side`：買いまたは売りの支配的な側

#### トリガー条件（すべて満たす必要あり）

1. **偏り比率条件**: `skew_ratio >= skew_min_ratio`
   - 例：`skew_min_ratio = 2.5` → 一方が他方の2.5倍以上

2. **最小数量条件**: `total_qty >= min_qty`
   - 例：BTCUSDTで`min_qty = 0.5` → 0.5BTC以上の取引量

3. **最小想定元本条件**: `total_notional_usd >= min_notional_usd`
   - 例：`min_notional_usd = 50000` → 5万ドル以上の取引規模

### 4. 価格測定メカニズム

#### スナップショット方式
トリガー検出時に価格バッファのスナップショットを作成し、測定時の一貫性を保証：

```
トリガー時刻 T:
├─ スナップショット作成
├─ T+1秒: 価格測定（並列実行）
├─ T+5秒: 価格測定（並列実行）
├─ T+10秒: 価格測定（並列実行）
├─ T+20秒: 価格測定（並列実行）
├─ T+60秒: 価格測定（並列実行）
└─ T+120秒: 価格測定（並列実行）
```

#### 動的バッファサイズ
最大測定時間に応じて自動調整：
- バッファサイズ = (max_horizon_ms × 3 + 120000) × 1000 / 1000
- 120秒測定時：480,000エントリ（約8分間のデータ）

### 5. 価格変動率の計算

```python
return_pct = ((measured_price - baseline_price) / baseline_price) * 100
```

- **baseline_price**: トリガー時のVWAP（基準価格）
- **measured_price**: 各時点での測定価格（book_mid）
- **return_pct**: パーセンテージでの価格変動率

### 6. データ出力形式

各トリガーイベントごとに以下のデータを記録：

**基本情報**：
- `timestamp`: トリガー発生時刻
- `symbol`: 取引ペア（例：BTCUSDT）
- `bucket_start/end`: 時間窓の開始/終了時刻

**取引量データ**：
- `buy_qty/sell_qty`: 買い/売り数量
- `total_qty`: 総取引量
- `buy_notional/sell_notional`: 買い/売り想定元本
- `buy_count/sell_count`: 買い/売り取引回数

**偏り指標**：
- `dominant_side`: 支配的な側（BUY/SELL）
- `skew_ratio`: 偏り比率
- `buy_ratio`: 買い比率（buy_qty/total_qty）

**価格データ**：
- `baseline_price`: 基準価格（VWAP）
- `price_1000ms～price_120000ms`: 各時点の測定価格
- `return_1000ms～return_120000ms`: 各時点の価格変動率（%）

### 7. 実際の取引シナリオ例

#### シナリオ1：大口買い検出
```
時刻 10:00:00.000-10:00:00.100:
- 買い: 10 BTC
- 売り: 2 BTC
- skew_ratio: 5.0
- dominant_side: BUY
→ トリガー発生

結果：
- 1秒後: +0.05%（価格上昇）
- 5秒後: +0.12%
- 10秒後: +0.08%
- 20秒後: +0.15%
```

#### シナリオ2：大口売り検出
```
時刻 10:05:00.000-10:05:00.100:
- 買い: 0.5 BTC
- 売り: 5 BTC
- skew_ratio: 10.0
- dominant_side: SELL
→ トリガー発生

結果：
- 1秒後: -0.03%（価格下落）
- 5秒後: -0.08%
- 10秒後: -0.05%
- 20秒後: -0.02%
```

## システム要件

- Python 3.9以上
- Windows/Linux/macOS
- インターネット接続（Binance APIアクセス用）
- 最低2GB RAM
- 1GB以上の空きディスク容量（データ記録用）

## インストール

### 1. リポジトリのクローン
```bash
git clone https://github.com/yourusername/BinanceVolumeTrader-test.git
cd BinanceVolumeTrader-test
```

### 2. Python仮想環境の作成（推奨）
```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/macOS
source venv/bin/activate
```

### 3. 依存パッケージのインストール
```bash
pip install -r requirements.txt
```

## 設定

### 設定ファイルの構成

`config/config.yaml`ファイルで動作パラメータを設定します：

```yaml
# 監視対象シンボル
symbol: "BTCUSDT"

# 時間窓設定
window:
  size_ms: 100  # 集計時間窓（ミリ秒）

# 価格測定タイミング
measurement:
  horizons_ms: [1000, 5000, 10000, 20000, 60000, 120000]  # トリガー後の測定時間（ミリ秒）

# トリガー条件
triggers:
  skew_min_ratio: 2.0     # 買い/売りの偏り比率のしきい値
  min_qty: 100            # 最小取引量（BTC）
  min_notional_usd: 13000000  # 最小想定元本（USD）

# データ保存先
storage:
  output_dir: "./data/records"  # CSVファイルの保存ディレクトリ
```

### 重要な設定項目

#### トリガー条件の調整

- **`skew_min_ratio`**: 買い/売りの偏り比率。2.0は一方が他方の2倍以上を意味
- **`min_qty`**: 最小取引量。BTCUSDTの場合はBTC単位
- **`min_notional_usd`**: 最小想定元本（USD）。取引の金額規模フィルター

#### テスト用設定

頻繁にトリガーを発生させたい場合は`config/config_test.yaml`を使用：

```yaml
triggers:
  skew_min_ratio: 1.5
  min_qty: 0.1           # 低いしきい値（BTCUSDT用）
  min_notional_usd: 10000  # 低いしきい値
```

#### 他の銘柄用設定例

SUIUSDTの場合（`config/config_suiusdt.yaml`）：

```yaml
symbol: "SUIUSDT"

triggers:
  skew_min_ratio: 2.5
  min_qty: 10000         # SUICoinの単位
  min_notional_usd: 5000
```

## 使用方法

### 基本的な起動

```bash
# 通常起動（デフォルト設定）
python run_bot.py

# カスタム設定ファイルを指定
python run_bot.py --config config/config_test.yaml

# または、srcモジュールとして実行
python -m src.main
```

### 停止方法

`Ctrl+C`を押してグレースフルシャットダウン

### 出力データ

#### ディレクトリ構造

データは銘柄別に整理されて保存されます：

```
data/records/
├── BTCUSDT/                  # BTCUSDT専用ディレクトリ
│   ├── BTCUSDT_20250816_182159.csv
│   └── BTCUSDT_20250816_190525.csv
├── SUIUSDT/                  # SUIUSDT専用ディレクトリ
│   ├── SUIUSDT_20250816_184512.csv
│   └── SUIUSDT_20250816_193021.csv
└── [その他の銘柄]/
```

#### CSVファイル構造

- ファイル名: `{SYMBOL}_{YYYYMMDD}_{HHMMSS}.csv`
- 主要カラム:
  - `timestamp`: トリガー発生時刻
  - `symbol`: 取引ペア
  - `buy_qty`, `sell_qty`: 買い/売り取引量
  - `total_qty`: 総取引量
  - `skew_ratio`: 偏り比率
  - `dominant_side`: 支配的な側（BUY/SELL）
  - `baseline_price`: 基準価格（VWAP）
  - `price_1000ms`～`price_120000ms`: 各時点の測定価格
  - `return_1000ms`～`return_120000ms`: 各時点のリターン率（%）

#### データ例

```csv
timestamp,symbol,buy_qty,sell_qty,total_qty,skew_ratio,dominant_side,baseline_price,price_1000ms,return_1000ms,price_5000ms,return_5000ms
2025-08-16T18:20:00,BTCUSDT,0.001,3.552,3.553,3553.0,SELL,117672.60,117671.05,-0.0013,117671.05,-0.0013
2025-08-16T18:14:13,SUIUSDT,1598.4,0.001,1598.4,1598400.0,BUY,3.7597,3.7600,0.0088,3.7605,0.0213
```

## モニタリング

### メトリクス確認

Prometheusメトリクスエンドポイント:
```
http://localhost:9108/metrics
```

提供されるメトリクス:
- 処理イベント数
- トリガー検出数
- WebSocket接続状態
- 処理レイテンシ

### ヘルスチェック

```
http://localhost:9109/health
```

レスポンス例:
```json
{
  "status": "healthy",
  "uptime": 3600,
  "connections": {"BTCUSDT": "connected"},
  "events_per_second": 150
}
```

## トラブルシューティング

### よくある問題と解決方法

#### 1. WebSocket接続エラー
- インターネット接続を確認
- ファイアウォール設定を確認
- Binanceのサービス状態を確認

#### 2. トリガーが発生しない
- しきい値設定を確認（高すぎる可能性）
- テスト設定（`config_test.yaml`）で動作確認
- 市場の取引量を確認

#### 3. メモリ使用量が高い
- `max_queue_size`を減らす
- データローテーション設定を確認

#### 4. 時刻同期エラー
```bash
# 時刻オフセットの確認
python test/check_time_sync.py

# 手動で時刻オフセットを設定
python test/fix_time_offset.py
```

## パフォーマンス最適化

### 推奨設定

本番環境での推奨設定:
- `max_queue_size`: 200000
- `rotation_interval_sec`: 300（5分）
- `cleanup_on_start`: true

### システムリソース

- CPU: 1-2%使用率（通常時）
- メモリ: 200-500MB
- ディスクI/O: 低（CSVファイル書き込み時のみ）

## セキュリティ注意事項

- APIキーは不要（公開WebSocketのみ使用）
- ローカルでのデータ処理のみ
- 外部への自動取引は行わない
- ファイアウォールでポート9108、9109へのアクセスを制限することを推奨

## ライセンス

MIT License

## サポート

問題が発生した場合:
1. ログファイルを確認（コンソール出力）
2. 設定ファイルの妥当性を確認
3. `test/`ディレクトリのテストスクリプトで診断

## 免責事項

このツールは教育および研究目的で提供されています。実際の取引判断に使用する場合は、自己責任で行ってください。市場データの分析結果は投資助言ではありません。