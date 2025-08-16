# Binance aggTrade 100ms集約スコア→先行価格変動記録Bot 詳細技術仕様書

**最終更新**: 2025-08-14 (Asia/Tokyo)  
**バージョン**: v1.0  
**対象環境**: Python 3.9+, asyncio, WebSocket

---

## 0. 目的と概要

### 0.1 システム目的
Binance USDⓈ-M Futures の **Aggregate Trade Streams** を用いて、極短期（100ms）の出来高偏りが直後の価格変動に与える影響を定量化するデータ収集システム。

### 0.2 核心ロジック
1. **100ms窓での集約**: 各銘柄の `@aggTrade` ストリームを100ms間隔で集約
2. **トリガー判定**: 出来高総量 + 売買偏りの2条件を同時満足した瞬間を検出
3. **先行価格記録**: トリガー時点から指定時間後（50ms, 100ms, 250ms等）の価格変動を記録
4. **データ蓄積**: CSV形式でタイムスタンプ付きデータを継続保存

### 0.3 想定用途
- 高頻度取引戦略の基礎データ収集
- 出来高偏りベースの価格予測モデル構築
- マーケットマイクロストラクチャー分析
- アルゴリズム取引の閾値最適化

---

## 1. 技術アーキテクチャ

### 1.1 システム構成図
```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│ Binance API     │    │ Main Bot        │    │ File Storage    │
│ WebSocket       │───▶│ Processing      │───▶│ CSV Records     │
│ @aggTrade       │    │ Engine          │    │ Rotation        │
│ @bookTicker     │    │                 │    │                 │
└─────────────────┘    └─────────────────┘    └─────────────────┘
                                │
                                ▼
                       ┌─────────────────┐
                       │ Metrics Server  │
                       │ HTTP :9108      │
                       └─────────────────┘
```

### 1.2 主要コンポーネント
- **WebSocket Manager**: Binance API接続・再接続・ハートビート管理
- **Window Aggregator**: 100ms時間窓でのデータ集約
- **Trigger Detector**: 条件判定とトリガー成立検出
- **Price Tracker**: 基準価格算出と先行価格測定
- **Data Recorder**: CSV形式でのデータ永続化
- **Metrics Server**: システム監視用HTTP API

---

## 2. データ定義と用語

### 2.1 時刻表現
```python
# すべての時刻はUNIX timestamp (milliseconds) で統一
T: int          # Trade time (Binance aggTrade.T)
E: int          # Event time (Binance aggTrade.E)  
bucket: int     # Window bucket = floor(T / 100) * 100
t0: int         # Trigger成立時刻 = bucket + 100
tH: int         # 先行測定時刻 = t0 + H (H ∈ horizons_ms)
```

### 2.2 価格・出来高定義
```python
# aggTradeイベントの構造
{
    "e": "aggTrade",     # Event type
    "E": 1692889350123,  # Event time (ms)
    "s": "BTCUSDT",      # Symbol
    "a": 12345,          # Aggregate trade ID
    "p": "26123.45",     # Price (string)
    "q": "0.123",        # Quantity (string)
    "f": 100,            # First trade ID
    "l": 200,            # Last trade ID
    "T": 1692889350120,  # Trade time (ms)
    "m": false           # Is market maker (buyer=false, seller=true)
}

# 集約データ構造
class WindowData:
    bucket: int                    # Window start time
    symbol: str                   # Trading pair
    
    # 買いテイカー集計 (m=false)
    q_buy: Decimal                # 買い数量合計
    n_buy: int                    # 買い約定件数
    notional_buy: Decimal         # 買いクオート額合計 (Σp*q)
    
    # 売りテイカー集計 (m=true)  
    q_sell: Decimal               # 売り数量合計
    n_sell: int                   # 売り約定件数
    notional_sell: Decimal        # 売りクオート額合計
    
    # 価格統計
    price_min: Decimal            # 窓内最低価格
    price_max: Decimal            # 窓内最高価格
    price_first: Decimal          # 窓内初回価格
    price_last: Decimal           # 窓内最終価格
    price_vwap: Decimal           # 出来高加重平均価格
```

### 2.3 トリガー条件
```python
class TriggerConditions:
    # 条件A: 総量条件 (どちらか一方を満たせば良い)
    min_qty: Decimal              # 最小数量閾値 (ベース通貨)
    min_notional_usd: Decimal     # 最小金額閾値 (USD換算)
    
    # 条件B: 偏り条件
    skew_min_ratio: float         # 最小偏り比率 (優勢側/劣勢側)
    
    # 判定式
    def is_triggered(self, window: WindowData) -> bool:
        # 条件A
        total_qty = window.q_buy + window.q_sell
        total_notional = window.notional_buy + window.notional_sell
        volume_ok = (total_qty >= self.min_qty or 
                    total_notional >= self.min_notional_usd)
        
        # 条件B  
        max_side = max(window.q_buy, window.q_sell)
        min_side = max(Decimal('1e-12'), min(window.q_buy, window.q_sell))
        skew_ratio = float(max_side / min_side)
        skew_ok = skew_ratio >= self.skew_min_ratio
        
        return volume_ok and skew_ok
```

---

## 3. WebSocket接続仕様

### 3.1 ストリーム構成
```python
# 必須ストリーム: aggTrade
REQUIRED_STREAMS = [
    "btcusdt@aggTrade",
    "ethusdt@aggTrade", 
    "solusdt@aggTrade"
]

# 任意ストリーム: bookTicker (価格測定用)
OPTIONAL_STREAMS = [
    "btcusdt@bookTicker",
    "ethusdt@bookTicker",
    "solusdt@bookTicker"
]

# WebSocket URL
WS_URL = "wss://fstream.binance.com/stream"
```

### 3.2 接続パラメータ
```python
class WSConfig:
    url: str = "wss://fstream.binance.com/stream"
    heartbeat_interval: int = 10    # pong送信間隔(秒)
    ping_timeout: int = 30          # ping応答タイムアウト(秒)
    close_timeout: int = 10         # クローズタイムアウト(秒)
    max_queue_size: int = 200000    # 受信キュー最大サイズ
    
    # 再接続設定
    reconnect_backoff_ms: list[int] = [500, 1000, 2000, 5000, 10000]
    max_reconnect_attempts: int = -1  # -1=無限再試行
```

### 3.3 エラーハンドリング
```python
# 再接続トリガー条件
RECONNECT_CONDITIONS = [
    "ConnectionClosed",
    "ConnectionResetError", 
    "TimeoutError",
    "WebSocketException",
    "JSONDecodeError"
]

# エラー時の動作
class ErrorHandler:
    def on_connection_error(self, error: Exception) -> None:
        # 1. 現在の未処理データをフラッシュ
        # 2. バックオフ待機
        # 3. 再接続試行
        # 4. 接続成功まで無限リトライ
        pass
        
    def on_parse_error(self, raw_data: str, error: Exception) -> None:
        # 1. エラーログ記録
        # 2. 問題データをスキップして処理継続
        pass
```

---

## 4. 時間窓管理

### 4.1 タンブリング窓の実装
```python
class WindowManager:
    WINDOW_MS: int = 100           # 窓サイズ(ms)
    LATE_ALLOW_MS: int = 50        # 遅延許容時間(ms)
    
    def get_bucket(self, trade_time_ms: int) -> int:
        """取引時刻から窓バケットを算出"""
        return (trade_time_ms // self.WINDOW_MS) * self.WINDOW_MS
    
    def is_window_complete(self, bucket: int, current_time_ms: int) -> bool:
        """窓のクローズタイミング判定"""
        window_end = bucket + self.WINDOW_MS
        grace_end = window_end + self.LATE_ALLOW_MS
        return current_time_ms >= grace_end
    
    def should_process_late_event(self, event_bucket: int, current_bucket: int) -> bool:
        """遅延イベントの処理可否判定"""
        bucket_diff = current_bucket - event_bucket
        return bucket_diff <= (self.LATE_ALLOW_MS // self.WINDOW_MS + 1)
```

### 4.2 時刻同期とドリフト対策
```python
class TimeSync:
    def __init__(self):
        self.server_time_offset: int = 0  # サーバー時刻オフセット(ms)
        self.last_sync_time: int = 0      # 最終同期時刻
        self.sync_interval: int = 300000  # 同期間隔(5分)
    
    async def sync_server_time(self) -> None:
        """Binanceサーバー時刻との同期"""
        # GET /fapi/v1/time でサーバー時刻取得
        # ローカル時刻との差分を記録
        pass
    
    def get_adjusted_time(self) -> int:
        """オフセット調整済み現在時刻"""
        local_time = int(time.time() * 1000)
        return local_time + self.server_time_offset
```

---

## 5. トリガー検出ロジック

### 5.1 条件判定の詳細実装
```python
class TriggerDetector:
    def __init__(self, config: dict):
        self.conditions = self._load_conditions(config)
    
    def check_trigger(self, window: WindowData) -> Optional[TriggerEvent]:
        """トリガー条件の総合判定"""
        
        # 条件A: 総量チェック
        if not self._check_volume_condition(window):
            return None
            
        # 条件B: 偏りチェック  
        skew_result = self._check_skew_condition(window)
        if not skew_result:
            return None
            
        # トリガー成立
        trigger = TriggerEvent(
            symbol=window.symbol,
            bucket=window.bucket,
            trigger_time=window.bucket + self.WINDOW_MS,
            baseline_price=self._calculate_baseline_price(window),
            dominant_side=skew_result.dominant_side,
            skew_ratio=skew_result.ratio,
            total_qty=window.q_buy + window.q_sell,
            total_notional=window.notional_buy + window.notional_sell,
            buy_qty=window.q_buy,
            sell_qty=window.q_sell,
            window_data=window
        )
        
        return trigger
    
    def _check_volume_condition(self, window: WindowData) -> bool:
        """総量条件の判定"""
        conditions = self.conditions[window.symbol]
        
        # 数量ベース判定
        total_qty = window.q_buy + window.q_sell
        if conditions.min_qty > 0 and total_qty >= conditions.min_qty:
            return True
            
        # 金額ベース判定    
        total_notional = window.notional_buy + window.notional_sell
        if conditions.min_notional_usd > 0 and total_notional >= conditions.min_notional_usd:
            return True
            
        return False
    
    def _check_skew_condition(self, window: WindowData) -> Optional[SkewResult]:
        """偏り条件の判定"""
        buy_qty = float(window.q_buy)
        sell_qty = float(window.q_sell)
        
        # 0除算回避
        epsilon = 1e-12
        max_side = max(buy_qty, sell_qty)
        min_side = max(epsilon, min(buy_qty, sell_qty))
        
        if max_side < epsilon:  # 両方ゼロ
            return None
            
        ratio = max_side / min_side
        
        if ratio < self.conditions[window.symbol].skew_min_ratio:
            return None
            
        # 優勢側の判定
        dominant_side = "BUY" if buy_qty > sell_qty else "SELL"
        
        return SkewResult(
            ratio=ratio,
            dominant_side=dominant_side,
            buy_ratio=buy_qty / (buy_qty + sell_qty) if (buy_qty + sell_qty) > 0 else 0
        )
```

### 5.2 基準価格算出
```python
class PriceCalculator:
    def calculate_baseline_price(self, window: WindowData, method: str = "vwap") -> Decimal:
        """基準価格の算出"""
        if method == "vwap":
            total_notional = window.notional_buy + window.notional_sell
            total_qty = window.q_buy + window.q_sell
            if total_qty > 0:
                return total_notional / total_qty
            return window.price_last
            
        elif method == "last":
            return window.price_last
            
        elif method == "mid":
            return (window.price_min + window.price_max) / Decimal('2')
            
        elif method == "twap":
            # 単純時間加重平均（実装要検討）
            return window.price_last
            
        else:
            raise ValueError(f"Unknown price method: {method}")
```

---

## 6. 先行価格測定

### 6.1 価格取得方式
```python
class PriceMeasurement:
    def __init__(self, config: dict):
        self.measure_type = config.get('measure_price_type', 'book_mid')
        self.align_tolerance_ms = config.get('align_tol_ms', 5)
        
    async def get_price_at_time(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """指定時刻での価格取得"""
        
        if self.measure_type == "book_mid":
            return await self._get_book_mid_price(symbol, target_time)
        elif self.measure_type == "book_ask":
            return await self._get_book_ask_price(symbol, target_time)  
        elif self.measure_type == "book_bid":
            return await self._get_book_bid_price(symbol, target_time)
        elif self.measure_type == "last_trade":
            return await self._get_last_trade_price(symbol, target_time)
        else:
            raise ValueError(f"Unknown measure type: {self.measure_type}")
    
    async def _get_book_mid_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """bookTickerストリームからmid価格を取得"""
        # target_time ± align_tolerance_ms の範囲で最も近いbookTickerデータを使用
        # bid/askの中間値を算出
        pass
        
    async def _get_last_trade_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """aggTradeストリームから最終取引価格を取得"""
        # target_time以前で最も近いaggTradeの価格を使用
        pass
```

### 6.2 時刻アライメント
```python
class TimeAlignment:
    def __init__(self, tolerance_ms: int = 5):
        self.tolerance_ms = tolerance_ms
    
    def find_closest_event(self, target_time: int, events: list[dict]) -> Optional[dict]:
        """目標時刻に最も近いイベントを検索"""
        best_event = None
        best_diff = float('inf')
        
        for event in events:
            event_time = event.get('T') or event.get('E')
            if event_time is None:
                continue
                
            diff = abs(event_time - target_time)
            if diff <= self.tolerance_ms and diff < best_diff:
                best_diff = diff
                best_event = event
        
        return best_event
    
    def is_within_tolerance(self, actual_time: int, target_time: int) -> bool:
        """許容時間内かの判定"""
        return abs(actual_time - target_time) <= self.tolerance_ms
```

---

## 7. データ記録仕様

### 7.1 CSV出力フォーマット
```python
# ファイル名形式
FILENAME_FORMAT = "{symbol}_{start_time}_{end_time}.csv"
# 例: BTCUSDT_20250814_120000_20250814_125000.csv

# CSVヘッダー
CSV_HEADERS = [
    # 基本情報
    "timestamp",           # トリガー成立時刻 (ISO 8601)
    "symbol",              # 銘柄
    "bucket_start",        # 窓開始時刻 (UNIX ms)
    "bucket_end",          # 窓終了時刻 (UNIX ms)
    
    # 出来高データ
    "buy_qty",             # 買い数量
    "sell_qty",            # 売り数量  
    "total_qty",           # 総数量
    "buy_notional",        # 買いクオート額
    "sell_notional",       # 売りクオート額
    "total_notional",      # 総クオート額
    "buy_count",           # 買い約定件数
    "sell_count",          # 売り約定件数
    
    # 偏り指標
    "dominant_side",       # 優勢側 (BUY/SELL)
    "skew_ratio",          # 偏り比率
    "buy_ratio",           # 買い比率 (0-1)
    
    # 価格データ
    "baseline_price",      # 基準価格
    "price_min",           # 窓内最低価格
    "price_max",           # 窓内最高価格
    "price_first",         # 窓内初回価格
    "price_last",          # 窓内最終価格
    
    # 先行価格変動 (各ホライゾンについて)
    "price_50ms",          # 50ms後価格
    "return_50ms",         # 50ms後リターン (%)
    "price_100ms",         # 100ms後価格  
    "return_100ms",        # 100ms後リターン (%)
    "price_250ms",         # 250ms後価格
    "return_250ms",        # 250ms後リターン (%)
    
    # メタデータ
    "measure_type",        # 価格測定方式
    "baseline_method",     # 基準価格算出方式
    "latency_ms",          # 処理遅延時間
]
```

### 7.2 ファイルローテーション
```python
class FileRotator:
    def __init__(self, config: dict):
        self.interval_sec = config.get('file_roll_interval_sec', 300)  # 5分
        self.output_dir = Path(config.get('out_dir', './data/records'))
        self.max_files_per_symbol = config.get('max_files_per_symbol', 288)  # 24時間分
        
    def should_rotate(self, current_file_start: int, current_time: int) -> bool:
        """ローテーション要否判定"""
        elapsed_sec = (current_time - current_file_start) / 1000
        return elapsed_sec >= self.interval_sec
    
    def get_filename(self, symbol: str, start_time: int, end_time: int) -> str:
        """ファイル名生成"""
        start_str = datetime.fromtimestamp(start_time/1000, tz=timezone.utc).strftime('%Y%m%d_%H%M%S')
        end_str = datetime.fromtimestamp(end_time/1000, tz=timezone.utc).strftime('%Y%m%d_%H%M%S')
        return f"{symbol}_{start_str}_{end_str}.csv"
        
    def cleanup_old_files(self, symbol: str) -> None:
        """古いファイルのクリーンアップ"""
        pattern = f"{symbol}_*.csv"
        files = sorted(self.output_dir.glob(pattern))
        
        if len(files) > self.max_files_per_symbol:
            for old_file in files[:-self.max_files_per_symbol]:
                old_file.unlink()
```

---

## 8. 設定仕様

### 8.1 完全設定例
```yaml
# config.yaml
general:
  environment: "production"          # production/staging/development
  log_level: "INFO"                 # DEBUG/INFO/WARNING/ERROR
  timezone: "Asia/Tokyo"            # タイムゾーン

# 対象銘柄設定
symbols:
  enabled: ["BTCUSDT", "ETHUSDT", "SOLUSDT", "ADAUSDT", "DOTUSDT"]
  # 無効化する場合は disabled リストに追加
  disabled: []

# 時間窓設定  
window:
  size_ms: 100                      # 窓サイズ(ms)
  late_allow_ms: 50                 # 遅延許容時間(ms)
  
# 先行測定設定
measurement:
  horizons_ms: [50, 100, 250, 500]  # 測定ホライゾン(ms)
  align_tolerance_ms: 5             # 時刻アライメント許容誤差(ms)
  price_type: "book_mid"            # book_mid/book_ask/book_bid/last_trade
  baseline_method: "vwap"           # vwap/last/mid/twap

# トリガー条件設定
triggers:
  # 偏り条件
  skew_min_ratio: 2.5               # 最小偏り比率
  
  # 総量条件 (銘柄別)
  volume_conditions:
    BTCUSDT:
      min_qty: 500                  # 最小数量(BTC)
      min_notional_usd: 0           # 最小金額(USD) - 0なら無効
    ETHUSDT:
      min_qty: 5000                 # 最小数量(ETH) 
      min_notional_usd: 0
    SOLUSDT:
      min_qty: 100000               # 最小数量(SOL)
      min_notional_usd: 0
    ADAUSDT:
      min_qty: 1000000              # 最小数量(ADA)
      min_notional_usd: 0
    DOTUSDT:
      min_qty: 50000                # 最小数量(DOT)
      min_notional_usd: 0
    # デフォルト設定
    default:
      min_qty: 0
      min_notional_usd: 10000       # $10,000

# WebSocket設定
websocket:
  url: "wss://fstream.binance.com/stream"
  heartbeat_interval_sec: 10        # ハートビート間隔
  ping_timeout_sec: 30              # ping応答タイムアウト
  close_timeout_sec: 10             # クローズタイムアウト
  max_queue_size: 200000            # 受信キュー最大サイズ
  
  # 再接続設定
  reconnect:
    backoff_ms: [500, 1000, 2000, 5000, 10000]  # バックオフ間隔
    max_attempts: -1                # 最大試行回数 (-1=無制限)
    
# 時刻同期設定
time_sync:
  sync_interval_sec: 300            # サーバー時刻同期間隔(5分)
  api_url: "https://fapi.binance.com"
  
# ストレージ設定
storage:
  output_dir: "./data/records"      # 出力ディレクトリ
  format: "csv"                     # 出力形式 (csv/parquet)
  compression: null                 # 圧縮形式 (null/gzip/bz2)
  
  # ファイルローテーション
  rotation:
    interval_sec: 300               # ローテーション間隔(5分)
    max_files_per_symbol: 288       # 銘柄毎最大ファイル数(24時間分)
    cleanup_on_start: true          # 起動時の古いファイル削除
    
# 監視・メトリクス設定
monitoring:
  metrics_http_port: 9108           # Prometheusメトリクス用HTTPポート
  health_check_port: 9109           # ヘルスチェック用HTTPポート
  
  # アラート閾値
  alerts:
    max_processing_latency_ms: 50   # 処理遅延アラート閾値
    min_events_per_sec: 10          # 最小イベント受信レート
    max_queue_utilization: 0.8      # キュー使用率アラート閾値

# バックアップ設定 (オプション)
backup:
  enabled: false                    # バックアップ有効/無効
  s3_bucket: "trading-data-backup"  # S3バケット名
  upload_interval_sec: 3600         # アップロード間隔(1時間)
  retention_days: 30                # 保持期間
```

### 8.2 設定検証
```python
class ConfigValidator:
    def validate(self, config: dict) -> None:
        """設定値の妥当性検証"""
        
        # 必須項目チェック
        self._check_required_fields(config)
        
        # 数値範囲チェック
        self._check_numeric_ranges(config)
        
        # 銘柄設定チェック
        self._check_symbol_config(config)
        
        # ディレクトリ存在チェック
        self._check_directories(config)
        
    def _check_required_fields(self, config: dict) -> None:
        required_paths = [
            "symbols.enabled",
            "window.size_ms", 
            "triggers.skew_min_ratio",
            "websocket.url",
            "storage.output_dir"
        ]
        
        for path in required_paths:
            if not self._get_nested_value(config, path.split('.')):
                raise ValueError(f"Required config field missing: {path}")
    
    def _check_numeric_ranges(self, config: dict) -> None:
        # 数値範囲の検証
        checks = [
            ("window.size_ms", 10, 10000),
            ("triggers.skew_min_ratio", 1.1, 100.0),
            ("websocket.heartbeat_interval_sec", 1, 300),
        ]
        
        for path, min_val, max_val in checks:
            value = self._get_nested_value(config, path.split('.'))
            if value is not None and not (min_val <= value <= max_val):
                raise ValueError(f"Config value out of range: {path}={value} (expected {min_val}-{max_val})")
```

---

## 9. メトリクス・監視

### 9.1 Prometheusメトリクス
```python
from prometheus_client import Counter, Histogram, Gauge, start_http_server

class Metrics:
    def __init__(self):
        # カウンター
        self.events_received = Counter('bot_events_received_total', 
                                     'Total events received', ['symbol', 'event_type'])
        self.triggers_detected = Counter('bot_triggers_detected_total',
                                       'Total triggers detected', ['symbol', 'side'])
        self.processing_errors = Counter('bot_processing_errors_total',
                                       'Total processing errors', ['symbol', 'error_type'])
        
        # ヒストグラム  
        self.processing_latency = Histogram('bot_processing_latency_seconds',
                                          'Processing latency', ['symbol'])
        self.window_size = Histogram('bot_window_size_quantity',
                                   'Window quantities', ['symbol'])
        
        # ゲージ
        self.queue_size = Gauge('bot_queue_size', 'Current queue size', ['queue_type'])
        self.connection_status = Gauge('bot_connection_status', 'Connection status', ['symbol'])
        self.last_trigger_time = Gauge('bot_last_trigger_timestamp',
                                     'Last trigger timestamp', ['symbol'])
```

### 9.2 ヘルスチェックAPI
```python
class HealthCheck:
    def __init__(self, app_state: AppState):
        self.app_state = app_state
        
    async def health_handler(self, request) -> web.Response:
        """ヘルスチェックエンドポイント"""
        health_data = {
            "status": "healthy",
            "timestamp": datetime.utcnow().isoformat(),
            "version": "1.0.0",
            "uptime_seconds": self.app_state.get_uptime(),
            "connections": {
                symbol: {
                    "connected": self.app_state.is_connected(symbol),
                    "last_event": self.app_state.get_last_event_time(symbol),
                    "events_per_sec": self.app_state.get_event_rate(symbol)
                }
                for symbol in self.app_state.symbols
            },
            "processing": {
                "queue_size": self.app_state.get_queue_size(),
                "avg_latency_ms": self.app_state.get_avg_latency(),
                "triggers_last_hour": self.app_state.get_trigger_count(3600)
            }
        }
        
        # 異常状態チェック
        if not self._is_healthy():
            health_data["status"] = "unhealthy"
            return web.Response(text=json.dumps(health_data), 
                              status=503, 
                              content_type='application/json')
        
        return web.Response(text=json.dumps(health_data), 
                          content_type='application/json')
    
    def _is_healthy(self) -> bool:
        """システム健全性の判定"""
        # 1. WebSocket接続状態確認
        disconnected_symbols = [s for s in self.app_state.symbols 
                               if not self.app_state.is_connected(s)]
        if len(disconnected_symbols) > len(self.app_state.symbols) * 0.5:
            return False
            
        # 2. 処理遅延確認
        if self.app_state.get_avg_latency() > 100:  # 100ms超過
            return False
            
        # 3. キュー溢れ確認
        if self.app_state.get_queue_utilization() > 0.9:
            return False
            
        return True
```

---

## 10. エラーハンドリング・ログ仕様

### 10.1 ログ出力形式
```python
import structlog

# 構造化ログ設定
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer()
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

# ログレベル別出力例
logger = structlog.get_logger()

# DEBUG: デバッグ情報
logger.debug("Window aggregation completed", 
            symbol="BTCUSDT", 
            bucket=1692889350000,
            buy_qty=123.45,
            sell_qty=67.89)

# INFO: 一般情報  
logger.info("Trigger detected",
           symbol="BTCUSDT",
           trigger_time=1692889350100,
           dominant_side="BUY",
           skew_ratio=3.2)

# WARNING: 警告
logger.warning("High processing latency detected",
              latency_ms=85,
              queue_size=150000,
              threshold_ms=50)

# ERROR: エラー
logger.error("WebSocket connection failed",
            symbol="ETHUSDT", 
            error_type="ConnectionResetError",
            retry_count=3,
            exc_info=True)
```

### 10.2 例外クラス階層
```python
class BotException(Exception):
    """ベース例外クラス"""
    pass

class ConnectionException(BotException):
    """接続関連例外"""
    pass

class ProcessingException(BotException):
    """処理関連例外"""
    pass

class ConfigurationException(BotException):
    """設定関連例外"""
    pass

class DataValidationException(BotException):
    """データ検証例外"""
    pass

# 具体的な例外
class WebSocketConnectionError(ConnectionException):
    """WebSocket接続エラー"""
    def __init__(self, symbol: str, reason: str):
        self.symbol = symbol
        self.reason = reason
        super().__init__(f"WebSocket connection failed for {symbol}: {reason}")

class InvalidTradeDataError(DataValidationException):
    """無効な取引データエラー"""
    def __init__(self, symbol: str, data: dict, reason: str):
        self.symbol = symbol
        self.data = data
        self.reason = reason
        super().__init__(f"Invalid trade data for {symbol}: {reason}")
```

---

## 11. パフォーマンス要件

### 11.1 処理性能目標
```python
# パフォーマンス目標値
PERFORMANCE_TARGETS = {
    "max_processing_latency_ms": 50,      # 最大処理遅延
    "max_memory_usage_mb": 512,           # 最大メモリ使用量
    "min_throughput_events_sec": 10000,   # 最小スループット
    "max_cpu_usage_percent": 80,          # 最大CPU使用率
    "max_disk_io_mb_sec": 100,            # 最大ディスクI/O
}

# リソース監視
class ResourceMonitor:
    def __init__(self):
        self.process = psutil.Process()
        
    def get_current_metrics(self) -> dict:
        return {
            "memory_mb": self.process.memory_info().rss / 1024 / 1024,
            "cpu_percent": self.process.cpu_percent(),
            "open_files": len(self.process.open_files()),
            "threads": self.process.num_threads(),
        }
```

### 11.2 最適化ポイント
```python
# 1. メモリ効率化
class MemoryOptimizer:
    def __init__(self):
        self.object_pool = {}  # オブジェクトプール
        
    def get_window_data(self, symbol: str) -> WindowData:
        """WindowDataオブジェクトの再利用"""
        if symbol not in self.object_pool:
            self.object_pool[symbol] = WindowData()
        return self.object_pool[symbol].reset()

# 2. CPU効率化  
class CPUOptimizer:
    @staticmethod
    def fast_decimal_multiply(a: str, b: str) -> Decimal:
        """高速なDecimal演算"""
        # 可能な場合はfloat演算で近似計算
        try:
            float_result = float(a) * float(b)
            if abs(float_result) < 1e10:  # 精度が保てる範囲
                return Decimal(str(float_result))
        except (ValueError, OverflowError):
            pass
        return Decimal(a) * Decimal(b)

# 3. I/O効率化
class IOOptimizer:
    def __init__(self, buffer_size: int = 1000):
        self.write_buffer = []
        self.buffer_size = buffer_size
        
    async def buffered_write(self, record: dict) -> None:
        """バッファリング書き込み"""
        self.write_buffer.append(record)
        if len(self.write_buffer) >= self.buffer_size:
            await self.flush_buffer()
```

---

## 12. テスト仕様

### 12.1 単体テスト
```python
import pytest
from unittest.mock import Mock, AsyncMock

class TestWindowAggregator:
    def test_bucket_calculation(self):
        """窓バケット計算のテスト"""
        aggregator = WindowAggregator()
        
        # 境界値テスト
        assert aggregator.get_bucket(100) == 100
        assert aggregator.get_bucket(199) == 100  
        assert aggregator.get_bucket(200) == 200
        
    def test_window_aggregation(self):
        """窓内集約のテスト"""
        aggregator = WindowAggregator()
        
        # サンプルデータ作成
        trades = [
            {"T": 100, "p": "50000", "q": "1.0", "m": False},  # 買い
            {"T": 150, "p": "50100", "q": "2.0", "m": True},   # 売り
        ]
        
        window = aggregator.aggregate_window(trades)
        
        assert window.q_buy == Decimal("1.0")
        assert window.q_sell == Decimal("2.0") 
        assert window.price_vwap == Decimal("50066.666666666666666666666667")

class TestTriggerDetector:
    def test_volume_condition(self):
        """総量条件のテスト"""
        config = {"triggers": {"volume_conditions": {"BTCUSDT": {"min_qty": 100}}}}
        detector = TriggerDetector(config)
        
        # 条件満たすケース
        window = Mock()
        window.symbol = "BTCUSDT"
        window.q_buy = Decimal("60")
        window.q_sell = Decimal("50") 
        
        assert detector._check_volume_condition(window) == True
        
        # 条件満たさないケース
        window.q_buy = Decimal("30")
        window.q_sell = Decimal("40")
        
        assert detector._check_volume_condition(window) == False
```

### 12.2 統合テスト
```python
class TestIntegration:
    @pytest.mark.asyncio
    async def test_end_to_end_flow(self):
        """エンドツーエンドフローのテスト"""
        # 1. 設定読み込み
        config = load_test_config()
        
        # 2. システム初期化
        bot = TradingBot(config)
        await bot.initialize()
        
        # 3. モックWebSocketデータ投入
        mock_trades = generate_mock_trades()
        
        # 4. データ処理実行
        results = []
        async for result in bot.process_trades(mock_trades):
            results.append(result)
            
        # 5. 結果検証
        assert len(results) > 0
        assert all(r.symbol == "BTCUSDT" for r in results)
        
        # 6. ファイル出力確認
        output_files = list(Path(config["storage"]["output_dir"]).glob("*.csv"))
        assert len(output_files) > 0
```

### 12.3 負荷テスト
```python
class TestPerformance:
    @pytest.mark.performance
    async def test_high_throughput(self):
        """高スループットテスト"""
        # 10,000 events/sec での負荷テスト
        config = load_performance_config()
        bot = TradingBot(config)
        
        start_time = time.time()
        event_count = 100000
        
        mock_events = generate_high_frequency_events(event_count)
        
        async for _ in bot.process_events(mock_events):
            pass
            
        end_time = time.time()
        duration = end_time - start_time
        throughput = event_count / duration
        
        assert throughput >= 10000  # 10K events/sec以上
        assert bot.get_max_latency() <= 0.050  # 50ms以下
```

---

## 13. デプロイメント仕様

### 13.1 Docker設定
```dockerfile
# Dockerfile
FROM python:3.11-slim

WORKDIR /app

# システム依存関係
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Python依存関係
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# アプリケーションコード
COPY src/ ./src/
COPY config/ ./config/

# 実行ユーザー作成
RUN useradd -m -s /bin/bash botuser && \
    chown -R botuser:botuser /app

USER botuser

# ヘルスチェック
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:9109/health || exit 1

# エントリーポイント
ENTRYPOINT ["python", "-m", "src.main"]
```

```yaml
# docker-compose.yml
version: '3.8'

services:
  trading-bot:
    build: .
    volumes:
      - ./data:/app/data
      - ./config:/app/config
      - ./logs:/app/logs
    ports:
      - "9108:9108"  # Metrics
      - "9109:9109"  # Health check
    environment:
      - CONFIG_PATH=/app/config/production.yaml
      - LOG_LEVEL=INFO
    restart: unless-stopped
    
    # リソース制限
    deploy:
      resources:
        limits:
          memory: 1G
          cpus: '0.5'
        reservations:
          memory: 512M
          cpus: '0.25'
    
  # モニタリング (オプション)
  prometheus:
    image: prom/prometheus:latest
    ports:
      - "9090:9090"
    volumes:
      - ./monitoring/prometheus.yml:/etc/prometheus/prometheus.yml
    command:
      - '--config.file=/etc/prometheus/prometheus.yml'
      - '--storage.tsdb.path=/prometheus'
```

### 13.2 systemd設定
```ini
# /etc/systemd/system/trading-bot.service
[Unit]
Description=Binance Trading Bot
After=network.target
Wants=network.target

[Service]
Type=simple
User=botuser
Group=botuser
WorkingDirectory=/opt/trading-bot
Environment=CONFIG_PATH=/opt/trading-bot/config/production.yaml
Environment=PYTHONPATH=/opt/trading-bot
ExecStart=/opt/trading-bot/venv/bin/python -m src.main
Restart=always
RestartSec=10
KillSignal=SIGTERM
TimeoutStopSec=30

# ログ設定
StandardOutput=journal
StandardError=journal
SyslogIdentifier=trading-bot

# セキュリティ設定
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/trading-bot/data /opt/trading-bot/logs

[Install]
WantedBy=multi-user.target
```

---

## 14. 運用・保守

### 14.1 日常監視項目
```python
# 監視チェックリスト
MONITORING_CHECKLIST = {
    "connection_status": {
        "check": "全銘柄のWebSocket接続が正常か",
        "frequency": "1分",
        "alert_threshold": "1銘柄でも切断"
    },
    "processing_latency": {
        "check": "処理遅延が閾値以下か", 
        "frequency": "1分",
        "alert_threshold": "平均50ms超過"
    },
    "trigger_rate": {
        "check": "トリガー検出レートが正常範囲か",
        "frequency": "5分", 
        "alert_threshold": "1時間で0件 or 1000件超過"
    },
    "file_output": {
        "check": "CSVファイルが正常に出力されているか",
        "frequency": "5分",
        "alert_threshold": "5分間出力なし"
    },
    "disk_space": {
        "check": "ディスク使用量",
        "frequency": "10分",
        "alert_threshold": "使用率90%超過"
    }
}
```

### 14.2 障害対応手順
```python
# 障害対応フローチャート
INCIDENT_RESPONSE = {
    "connection_failure": {
        "detection": "WebSocket切断アラート",
        "immediate_action": [
            "1. 自動再接続の確認",
            "2. Binance API status確認", 
            "3. ネットワーク接続確認"
        ],
        "escalation": "5分以内に復旧しない場合は手動再起動"
    },
    "high_latency": {
        "detection": "処理遅延アラート", 
        "immediate_action": [
            "1. CPU/メモリ使用量確認",
            "2. キューサイズ確認",
            "3. ディスクI/O確認"
        ],
        "escalation": "リソース不足の場合はスケールアップ"
    },
    "data_corruption": {
        "detection": "データ検証エラー",
        "immediate_action": [
            "1. 該当時間帯のデータ隔離",
            "2. バックアップからの復元検討", 
            "3. 原因調査開始"
        ],
        "escalation": "データロス量に応じて再処理実行"
    }
}
```

---

## 15. 付録

### 15.1 依存ライブラリ
```txt
# requirements.txt
asyncio>=3.4.3
websockets>=11.0.3
aiohttp>=3.8.5
pyyaml>=6.0.1
structlog>=23.1.0
prometheus-client>=0.17.1
psutil>=5.9.5
pandas>=2.0.3
numpy>=1.24.3
click>=8.1.6
python-dateutil>=2.8.2
pytz>=2023.3

# 開発・テスト用
pytest>=7.4.0
pytest-asyncio>=0.21.1
pytest-cov>=4.1.0
black>=23.7.0
flake8>=6.0.0
mypy>=1.5.1
```

### 15.2 ディレクトリ構造
```
trading-bot/
├── src/
│   ├── __init__.py
│   ├── main.py                 # メインエントリーポイント
│   ├── config/
│   │   ├── __init__.py
│   │   ├── loader.py           # 設定読み込み
│   │   └── validator.py        # 設定検証
│   ├── websocket/
│   │   ├── __init__.py
│   │   ├── client.py           # WebSocketクライアント
│   │   ├── manager.py          # 接続管理
│   │   └── handlers.py         # イベントハンドラ
│   ├── processing/
│   │   ├── __init__.py
│   │   ├── aggregator.py       # 窓集約
│   │   ├── trigger.py          # トリガー検出
│   │   ├── pricing.py          # 価格計算
│   │   └── recorder.py         # データ記録
│   ├── monitoring/
│   │   ├── __init__.py
│   │   ├── metrics.py          # Prometheusメトリクス
│   │   ├── health.py           # ヘルスチェック
│   │   └── alerts.py           # アラート管理
│   └── utils/
│       ├── __init__.py
│       ├── time_utils.py       # 時刻ユーティリティ
│       ├── math_utils.py       # 数値計算ユーティリティ
│       └── file_utils.py       # ファイルユーティリティ
├── config/
│   ├── development.yaml        # 開発環境設定
│   ├── staging.yaml            # ステージング環境設定
│   └── production.yaml         # 本番環境設定
├── tests/
│   ├── unit/                   # 単体テスト
│   ├── integration/            # 統合テスト
│   └── performance/            # 負荷テスト
├── data/
│   ├── records/                # データ出力ディレクトリ
│   └── backup/                 # バックアップディレクトリ
├── logs/                       # ログディレクトリ
├── monitoring/
│   ├── prometheus.yml          # Prometheus設定
│   └── grafana/                # Grafanaダッシュボード
├── docker/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── docker-compose.prod.yml
├── scripts/
│   ├── deploy.sh               # デプロイスクリプト
│   ├── backup.sh               # バックアップスクリプト
│   └── health_check.sh         # ヘルスチェックスクリプト
├── requirements.txt            # Python依存関係
├── requirements-dev.txt        # 開発用依存関係  
├── README.md                   # プロジェクト説明
└── VERSION                     # バージョン情報
```

### 15.3 サンプル実行コマンド
```bash
# 開発環境での実行
python -m src.main --config config/development.yaml --log-level DEBUG

# 本番環境での実行  
python -m src.main --config config/production.yaml

# 特定銘柄のみで実行
python -m src.main --config config/production.yaml --symbols BTCUSDT,ETHUSDT

# ドライランモード (ファイル出力なし)
python -m src.main --config config/development.yaml --dry-run

# バックテストモード (過去データ再処理)
python -m src.main --config config/backtest.yaml --start-time 2025-08-01T00:00:00Z --end-time 2025-08-01T23:59:59Z
```

---

**以上が詳細技術仕様書です。この仕様書に基づいてPython実装を進めることで、高精度かつ高性能なリアルタイム出来高分析システムが構築できます。**