"""Optimized trade data aggregator for improved latency"""

import time
import asyncio
from typing import Dict, Any, Optional, Set
from collections import defaultdict, deque
from dataclasses import dataclass, field
from ..utils.logger import get_logger

logger = get_logger(__name__)

@dataclass
class WindowData:
    """Window aggregation data with optimizations"""
    symbol: str
    bucket: int
    count: int = 0
    volume: float = 0.0
    buy_volume: float = 0.0
    sell_volume: float = 0.0
    buy_count: int = 0
    sell_count: int = 0
    notional_value: float = 0.0
    prices: list = field(default_factory=list)
    open_price: float = 0.0
    close_price: float = 0.0
    high_price: float = 0.0
    low_price: float = 0.0
    vwap: float = 0.0
    
    def add_trade(self, price: float, quantity: float, is_buyer_maker: bool):
        """Add trade to window - optimized version"""
        self.count += 1
        self.volume += quantity
        
        if is_buyer_maker:
            self.sell_volume += quantity
            self.sell_count += 1
        else:
            self.buy_volume += quantity
            self.buy_count += 1
            
        notional = price * quantity
        self.notional_value += notional
        
        # Price tracking - optimized
        if self.count == 1:
            self.open_price = price
            self.high_price = price
            self.low_price = price
        else:
            self.high_price = max(self.high_price, price)
            self.low_price = min(self.low_price, price)
            
        self.close_price = price
        
        # Keep only recent prices for VWAP calculation
        if len(self.prices) < 100:  # Limit price history
            self.prices.append((price, quantity))
    
    def finalize(self):
        """Finalize window calculations - optimized"""
        if self.volume > 0:
            self.vwap = self.notional_value / self.volume
        else:
            self.vwap = self.close_price if self.close_price > 0 else 0
            
        # Clear price history to save memory
        self.prices.clear()

class OptimizedAggregator:
    """Optimized aggregator with reduced latency"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize optimized aggregator"""
        self.window_ms = config['processing']['aggregation']['window_ms']
        self.late_allow_ms = config['processing']['aggregation']['late_allow_ms']
        
        # Pre-allocated data structures
        self.windows = {}
        self.completed_queue = deque(maxlen=100)
        
        # Stats tracking
        self.stats = defaultdict(int)
        
        # Optimization: pre-calculate constants
        self.bucket_divisor = self.window_ms
        self.max_late_buckets = self.late_allow_ms // self.window_ms + 1
        
        logger.info("Optimized aggregator initialized",
                   window_ms=self.window_ms,
                   late_allow_ms=self.late_allow_ms)
    
    def get_bucket(self, timestamp_ms: int) -> int:
        """Get bucket timestamp - optimized with integer division"""
        return (timestamp_ms // self.bucket_divisor) * self.bucket_divisor
    
    def process_trade(self, trade: Dict[str, Any]) -> Optional[WindowData]:
        """Process trade with minimal latency"""
        # Fast path: skip non-aggTrade
        if trade.get('type') != 'aggTrade':
            return None
        
        # Extract fields once
        symbol = trade['symbol']
        trade_time = trade['trade_time']
        price = trade['price']
        quantity = trade['quantity']
        is_buyer_maker = trade['is_buyer_maker']
        
        # Fast bucket calculation
        bucket = self.get_bucket(trade_time)
        current_time = int(time.time() * 1000)
        current_bucket = self.get_bucket(current_time)
        
        # Fast late check
        bucket_diff = current_bucket - bucket
        if bucket_diff > self.max_late_buckets:
            self.stats['late_trades'] += 1
            return None
        
        # Get or create window
        window_key = f"{symbol}:{bucket}"
        if window_key not in self.windows:
            self.windows[window_key] = WindowData(
                symbol=symbol,
                bucket=bucket
            )
        
        window = self.windows[window_key]
        window.add_trade(price, quantity, is_buyer_maker)
        
        # Check for completion - optimized
        if self._should_complete_window(bucket, current_time):
            return self._complete_window(window_key)
        
        return None
    
    def _should_complete_window(self, bucket: int, current_time: int) -> bool:
        """Fast window completion check"""
        window_end = bucket + self.window_ms
        grace_end = window_end + self.late_allow_ms
        return current_time >= grace_end
    
    def _complete_window(self, window_key: str) -> WindowData:
        """Complete and return window"""
        window = self.windows.pop(window_key)
        window.finalize()
        
        # Track completed window
        self.completed_queue.append(window)
        self.stats['completed_windows'] += 1
        
        logger.debug("Window completed",
                    symbol=window.symbol,
                    bucket=window.bucket,
                    volume=window.volume)
        
        return window
    
    def cleanup_old_windows(self):
        """Periodic cleanup of old windows - optimized"""
        current_time = int(time.time() * 1000)
        current_bucket = self.get_bucket(current_time)
        
        # Batch removal for efficiency
        keys_to_remove = []
        for window_key in self.windows:
            _, bucket_str = window_key.split(':')
            bucket = int(bucket_str)
            
            if current_bucket - bucket > self.max_late_buckets + 1:
                keys_to_remove.append(window_key)
        
        # Remove in batch
        for key in keys_to_remove:
            window = self.windows.pop(key)
            window.finalize()
            self.stats['expired_windows'] += 1
        
        if keys_to_remove:
            logger.debug(f"Cleaned up {len(keys_to_remove)} expired windows")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get aggregator statistics"""
        return {
            'active_windows': len(self.windows),
            'completed_windows': self.stats['completed_windows'],
            'expired_windows': self.stats['expired_windows'],
            'late_trades': self.stats['late_trades'],
            'recent_completions': len(self.completed_queue)
        }