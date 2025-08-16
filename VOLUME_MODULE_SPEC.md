# Volume Processing Module Specification
# 出来高処理モジュール仕様書

## 1. エグゼクティブサマリー

### 1.1 目的
Binance Futures市場における大口取引検出システムの中核となる出来高処理ロジックを、独立したモジュールとして切り出し、再利用可能なコンポーネントとして提供する。

### 1.2 検証済みの優位性
- 100ms時間窓での高速集計により、瞬間的な大口取引を捕捉
- 買い/売りの偏り比率（Skew Ratio）による方向性の検出
- 出来高の絶対値（USD換算）による市場インパクトの評価
- 実取引での有効性を確認

### 1.3 主要な特徴
- **リアルタイム処理**: ミリ秒単位での低遅延処理
- **高精度**: Decimal型による正確な数値計算
- **拡張性**: 複数銘柄・複数時間枠への対応
- **独立性**: 外部依存を最小限に抑えたモジュール設計

## 2. アーキテクチャ設計

### 2.1 モジュール構成

```
volume_processor/
├── __init__.py
├── core/
│   ├── __init__.py
│   ├── aggregator.py       # 時間窓集計エンジン
│   ├── calculator.py       # 出来高計算ロジック
│   └── detector.py         # トリガー検出エンジン
├── models/
│   ├── __init__.py
│   ├── trade.py           # 取引データモデル
│   ├── window.py          # 時間窓データモデル
│   └── trigger.py         # トリガーイベントモデル
├── config/
│   ├── __init__.py
│   └── settings.py        # 設定管理
└── utils/
    ├── __init__.py
    ├── time_utils.py      # 時刻処理ユーティリティ
    └── math_utils.py      # 数値計算ユーティリティ
```

### 2.2 データフロー

```mermaid
graph LR
    A[WebSocket Stream] --> B[Trade Parser]
    B --> C[Time Window Aggregator]
    C --> D[Volume Calculator]
    D --> E[Skew Detector]
    E --> F[Trigger Generator]
    F --> G[Event Output]
```

## 3. コアコンポーネント仕様

### 3.1 Time Window Aggregator（時間窓集計器）

#### インターフェース
```python
class TimeWindowAggregator:
    def __init__(self, window_size_ms: int = 100, late_allow_ms: int = 50):
        """
        Args:
            window_size_ms: 時間窓のサイズ（ミリ秒）
            late_allow_ms: 遅延イベントの許容時間（ミリ秒）
        """
        
    def add_trade(self, trade: Trade) -> Optional[WindowData]:
        """
        取引データを追加し、窓が完了した場合はWindowDataを返す
        
        Args:
            trade: 取引データ
            
        Returns:
            WindowData: 完了した時間窓のデータ（完了していない場合はNone）
        """
        
    def force_flush(self) -> Optional[WindowData]:
        """現在の窓を強制的に完了させる"""
```

#### 内部実装詳細
- **バケット管理**: 100ms単位でバケットを作成
- **遅延処理**: late_allow_ms内の遅延イベントを許容
- **メモリ効率**: 完了したバケットは即座に削除

### 3.2 Volume Calculator（出来高計算器）

#### インターフェース
```python
class VolumeCalculator:
    @staticmethod
    def calculate_metrics(window_data: WindowData) -> VolumeMetrics:
        """
        時間窓データから出来高メトリクスを計算
        
        Returns:
            VolumeMetrics: 計算されたメトリクス
        """
        
    @staticmethod
    def calculate_notional_volume(trades: List[Trade]) -> Decimal:
        """想定出来高（USD）を計算"""
```

#### 計算ロジック
```python
# 買い/売り出来高の集計
buy_volume = sum(trade.qty for trade in trades if trade.is_buyer_maker)
sell_volume = sum(trade.qty for trade in trades if not trade.is_buyer_maker)
total_volume = buy_volume + sell_volume

# 想定出来高計算（USD）
notional_volume_usd = sum(trade.price * trade.qty for trade in trades)
```

### 3.3 Skew Detector（偏り検出器）

#### インターフェース
```python
class SkewDetector:
    def __init__(self, epsilon: float = 0.001):
        """
        Args:
            epsilon: ゼロ除算防止と極端な比率抑制のための小さな値
        """
        
    def calculate_skew_ratio(self, buy_qty: Decimal, sell_qty: Decimal) -> SkewResult:
        """
        偏り比率を計算
        
        Returns:
            SkewResult: 偏り比率と支配的な側
        """
        
    def detect_trigger(self, metrics: VolumeMetrics, config: TriggerConfig) -> Optional[TriggerEvent]:
        """
        トリガー条件を評価
        
        Returns:
            TriggerEvent: トリガーイベント（条件を満たさない場合はNone）
        """
```

#### 偏り比率計算アルゴリズム
```python
def calculate_skew_ratio(buy_qty: Decimal, sell_qty: Decimal, epsilon: float = 0.001) -> tuple:
    """
    偏り比率を計算
    
    Returns:
        (skew_ratio, dominant_side, dominant_qty, weak_qty)
    """
    dominant_qty = max(buy_qty, sell_qty)
    weak_qty = min(buy_qty, sell_qty)
    
    # epsilonを追加してゼロ除算を防ぎ、極端な比率を抑制
    skew_ratio = dominant_qty / (weak_qty + Decimal(str(epsilon)))
    
    dominant_side = "BUY" if buy_qty > sell_qty else "SELL"
    
    return skew_ratio, dominant_side, dominant_qty, weak_qty
```

### 3.4 Trigger Generator（トリガー生成器）

#### トリガー条件
```python
class TriggerConfig:
    skew_min_ratio: float = 2.5      # 最小偏り比率
    min_qty: float = 0.5              # 最小取引量
    min_volume_usd: float = 50000    # 最小出来高（USD）
    
def evaluate_trigger(metrics: VolumeMetrics, config: TriggerConfig) -> bool:
    """
    すべての条件を満たす場合にTrueを返す
    """
    return (
        metrics.skew_ratio >= config.skew_min_ratio and
        metrics.total_qty >= config.min_qty and
        metrics.volume_usd >= config.min_volume_usd
    )
```

## 4. データモデル定義

### 4.1 Trade Model
```python
@dataclass
class Trade:
    symbol: str
    event_time: int          # Unix timestamp (milliseconds)
    price: Decimal
    qty: Decimal
    is_buyer_maker: bool
    trade_id: Optional[int] = None
    
    @property
    def volume_usd(self) -> Decimal:
        """出来高（USD）を計算"""
        return self.price * self.qty
```

### 4.2 Window Data Model
```python
@dataclass
class WindowData:
    symbol: str
    bucket_start: int        # 窓の開始時刻（ミリ秒）
    bucket_end: int          # 窓の終了時刻（ミリ秒）
    trades: List[Trade]
    
    # 集計データ
    buy_qty: Decimal
    sell_qty: Decimal
    total_qty: Decimal
    buy_count: int
    sell_count: int
    total_count: int
    
    # 価格データ
    price_min: Decimal
    price_max: Decimal
    price_first: Decimal
    price_last: Decimal
    
    # 想定出来高（USD）
    buy_volume_usd: Decimal
    sell_volume_usd: Decimal
    total_volume_usd: Decimal
```

### 4.3 Trigger Event Model
```python
@dataclass
class TriggerEvent:
    # 基本情報
    symbol: str
    trigger_time: int
    window_data: WindowData
    
    # 偏り指標
    skew_ratio: float
    dominant_side: str       # "BUY" or "SELL"
    dominant_qty: Decimal
    weak_qty: Decimal
    
    # 閾値チェック結果
    total_qty: Decimal
    total_volume_usd: Decimal
    
    # メタデータ
    config_used: TriggerConfig
    processing_latency_ms: int
```

## 5. 使用例

### 5.1 基本的な使用方法
```python
from volume_processor import VolumeProcessor, TriggerConfig

# プロセッサーの初期化
config = TriggerConfig(
    skew_min_ratio=2.5,
    min_qty=0.5,
    min_volume_usd=50000
)

processor = VolumeProcessor(
    window_size_ms=100,
    config=config
)

# コールバック関数の登録
def on_trigger(event: TriggerEvent):
    print(f"Trigger detected: {event.symbol} "
          f"Side: {event.dominant_side} "
          f"Ratio: {event.skew_ratio:.2f}")

processor.on_trigger = on_trigger

# 取引データの処理
async def process_trade_stream():
    async for trade_data in websocket_stream:
        trade = Trade(
            symbol=trade_data['s'],
            event_time=trade_data['E'],
            price=Decimal(trade_data['p']),
            qty=Decimal(trade_data['q']),
            is_buyer_maker=trade_data['m']
        )
        processor.process_trade(trade)
```

### 5.2 複数銘柄の処理
```python
# 銘柄ごとのプロセッサー
processors = {}

for symbol in ['BTCUSDT', 'ETHUSDT', 'SUIUSDT']:
    processors[symbol] = VolumeProcessor(
        window_size_ms=100,
        config=TriggerConfig(
            skew_min_ratio=2.5,
            min_qty=get_min_qty_for_symbol(symbol),
            min_volume_usd=50000
        )
    )

# ルーティング
async def route_trade(trade_data):
    symbol = trade_data['s']
    if symbol in processors:
        processors[symbol].process_trade(parse_trade(trade_data))
```

### 5.3 カスタムトリガー条件
```python
class CustomTriggerConfig(TriggerConfig):
    """カスタムトリガー条件"""
    
    def evaluate(self, metrics: VolumeMetrics) -> bool:
        # 基本条件
        if not super().evaluate(metrics):
            return False
            
        # カスタム条件：買い偏りの場合のみ
        if metrics.dominant_side != "BUY":
            return False
            
        # カスタム条件：大口出来高のみ（例：100万USD以上）
        if metrics.volume_usd < Decimal("1000000"):
            return False
            
        return True
```

## 6. パフォーマンス仕様

### 6.1 処理性能要件
- **レイテンシー**: < 1ms per trade
- **スループット**: > 10,000 trades/second
- **メモリ使用量**: < 100MB per symbol
- **CPU使用率**: < 5% on single core

### 6.2 最適化技術
- **事前計算**: 頻繁に使用する値は事前計算
- **メモリプール**: オブジェクトの再利用
- **非同期処理**: I/O待機時間の最小化
- **バッチ処理**: 複数取引の一括処理

## 7. テスト仕様

### 7.1 単体テスト
```python
def test_skew_ratio_calculation():
    """偏り比率計算のテスト"""
    detector = SkewDetector(epsilon=0.001)
    
    # ケース1: 買い優勢
    result = detector.calculate_skew_ratio(
        buy_qty=Decimal("10"),
        sell_qty=Decimal("2")
    )
    assert result.skew_ratio == pytest.approx(5.0, rel=0.01)
    assert result.dominant_side == "BUY"
    
    # ケース2: 売り優勢
    result = detector.calculate_skew_ratio(
        buy_qty=Decimal("1"),
        sell_qty=Decimal("10")
    )
    assert result.skew_ratio == pytest.approx(10.0, rel=0.01)
    assert result.dominant_side == "SELL"
    
    # ケース3: ゼロ除算防止
    result = detector.calculate_skew_ratio(
        buy_qty=Decimal("10"),
        sell_qty=Decimal("0")
    )
    assert result.skew_ratio == pytest.approx(10000.0, rel=0.01)
```

### 7.2 統合テスト
```python
async def test_end_to_end_trigger_detection():
    """エンドツーエンドのトリガー検出テスト"""
    processor = VolumeProcessor(
        window_size_ms=100,
        config=TriggerConfig(
            skew_min_ratio=2.0,
            min_qty=1.0,
            min_volume_usd=10000
        )
    )
    
    triggers = []
    processor.on_trigger = lambda e: triggers.append(e)
    
    # テストデータの投入
    test_trades = generate_test_trades_with_skew(
        symbol="BTCUSDT",
        buy_qty=10,
        sell_qty=2,
        price=50000
    )
    
    for trade in test_trades:
        processor.process_trade(trade)
    
    # トリガー検証
    assert len(triggers) == 1
    assert triggers[0].dominant_side == "BUY"
    assert triggers[0].skew_ratio >= 2.0
```

## 8. 統合ガイド

### 8.1 既存システムへの統合
```python
# 既存のWebSocketハンドラーに統合
class BinanceWebSocketHandler:
    def __init__(self):
        self.volume_processor = VolumeProcessor(
            window_size_ms=100,
            config=load_config()
        )
        self.volume_processor.on_trigger = self.handle_trigger
        
    async def on_trade_message(self, msg):
        trade = self.parse_trade(msg)
        self.volume_processor.process_trade(trade)
        
    def handle_trigger(self, event: TriggerEvent):
        # 既存のトリガー処理ロジック
        self.record_trigger(event)
        self.measure_price_changes(event)
```

### 8.2 設定管理
```yaml
# volume_processor_config.yaml
processor:
  window_size_ms: 100
  late_allow_ms: 50
  
triggers:
  default:
    skew_min_ratio: 2.5
    min_qty: 0.5
    min_volume_usd: 50000
    
  symbols:
    BTCUSDT:
      min_qty: 0.5
    ETHUSDT:
      min_qty: 10
    SUIUSDT:
      min_qty: 10000
```

## 9. エラーハンドリング

### 9.1 エラー種別と対処
```python
class VolumeProcessorError(Exception):
    """基底例外クラス"""
    pass

class InvalidTradeDataError(VolumeProcessorError):
    """無効な取引データ"""
    pass

class WindowOverflowError(VolumeProcessorError):
    """時間窓のオーバーフロー"""
    pass

# エラーハンドリング例
try:
    processor.process_trade(trade)
except InvalidTradeDataError as e:
    logger.error(f"Invalid trade data: {e}")
    metrics.invalid_trades.inc()
except WindowOverflowError as e:
    logger.warning(f"Window overflow, forcing flush: {e}")
    processor.force_flush()
```

## 10. メトリクスとモニタリング

### 10.1 公開メトリクス
```python
class VolumeProcessorMetrics:
    # 処理統計
    trades_processed: Counter
    windows_completed: Counter
    triggers_detected: Counter
    
    # パフォーマンス
    processing_latency: Histogram
    window_fill_ratio: Gauge
    
    # エラー
    invalid_trades: Counter
    missed_windows: Counter
```

### 10.2 Prometheusエクスポート
```python
# Prometheus metrics
volume_trades_total = Counter(
    'volume_trades_total',
    'Total number of trades processed',
    ['symbol']
)

volume_triggers_total = Counter(
    'volume_triggers_total',
    'Total number of triggers detected',
    ['symbol', 'side']
)

volume_processing_seconds = Histogram(
    'volume_processing_seconds',
    'Trade processing time in seconds',
    ['symbol']
)
```

## 11. 今後の拡張可能性

### 11.1 計画中の機能
- **マルチ時間枠サポート**: 100ms, 500ms, 1s の同時処理
- **適応的閾値**: 市場状況に応じた動的な閾値調整
- **機械学習統合**: トリガー後の価格予測モデル
- **分散処理**: 複数ノードでの並列処理

### 11.2 プラグインアーキテクチャ
```python
class VolumeProcessorPlugin:
    """プラグインインターフェース"""
    
    def on_window_complete(self, window_data: WindowData):
        """時間窓完了時のフック"""
        pass
        
    def on_trigger(self, event: TriggerEvent):
        """トリガー検出時のフック"""
        pass
        
    def filter_trade(self, trade: Trade) -> bool:
        """取引フィルタリング"""
        return True

# プラグイン例：大口取引のみ処理
class LargeTradePlugin(VolumeProcessorPlugin):
    def filter_trade(self, trade: Trade) -> bool:
        return trade.qty >= Decimal("0.1")  # 0.1 BTC以上
```

## 12. ライセンスと配布

### 12.1 推奨ライセンス
- MIT License（商用利用可能）
- Apache License 2.0（特許条項付き）

### 12.2 パッケージ構成
```
volume-processor/
├── setup.py
├── requirements.txt
├── LICENSE
├── README.md
├── volume_processor/
│   └── [source files]
├── tests/
│   └── [test files]
└── examples/
    └── [example scripts]
```

### 12.3 インストール方法
```bash
# PyPIからインストール
pip install volume-processor

# ソースからインストール
git clone https://github.com/yourname/volume-processor
cd volume-processor
pip install -e .
```

## 13. まとめ

本モジュールは、Binance Futures市場での大口取引検出において実証された手法を、再利用可能な形でパッケージ化したものです。100ms時間窓での高速処理と、買い/売りの偏り検出により、市場の瞬間的な需給バランスの変化を捉えることができます。実取引botへの組み込みを前提とし、偏り検出に特化した設計となっています。

### 主な利点
- ✅ **実証済みの有効性**: 実際の市場データで検証済み
- ✅ **高速処理**: ミリ秒単位のリアルタイム処理
- ✅ **拡張性**: 複数銘柄・カスタムロジックに対応
- ✅ **独立性**: 最小限の外部依存

### 推奨される使用ケース
- アルゴリズムトレーディングシステム
- 市場監視ダッシュボード
- リスク管理システム
- 取引分析ツール

---

**Document Version**: 1.0.0  
**Last Updated**: 2025-08-16  
**Author**: Claude AI Assistant  
**Status**: Complete Specification