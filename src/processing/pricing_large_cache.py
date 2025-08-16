"""Price measurement with large cache for 20-second observation"""

import asyncio
import time
import json
import os
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional, Any
from pathlib import Path
import structlog

logger = structlog.get_logger(__name__)

@dataclass
class PricePoint:
    """Price data point"""
    timestamp: int
    price: float
    bid: Optional[float] = None
    ask: Optional[float] = None
    
@dataclass
class PriceChange:
    """Price change measurement"""
    horizon_ms: int
    baseline_price: Decimal
    measured_price: Optional[Decimal]
    return_pct: Optional[float]
    measured_time: Optional[int]


class PriceCalculator:
    """Calculates various price metrics"""
    
    @staticmethod
    def calculate_vwap(trades: List[Dict[str, Any]]) -> Optional[Decimal]:
        """Calculate volume-weighted average price"""
        if not trades:
            return None
            
        total_notional = Decimal('0')
        total_quantity = Decimal('0')
        
        for trade in trades:
            price = trade.get('price', Decimal('0'))
            qty = trade.get('qty', Decimal('0'))
            
            total_notional += price * qty
            total_quantity += qty
            
        if total_quantity > 0:
            return total_notional / total_quantity
            
        return None
    
    @staticmethod
    def calculate_returns(baseline: Decimal, measured: Decimal) -> float:
        """Calculate percentage return"""
        if baseline == 0:
            return 0.0
        return float(((measured - baseline) / baseline) * 100)


class PriceMeasurement:
    """Handles price measurement with large cache for extended observation"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize with configuration
        
        Cache size calculation:
        - Binance sends ~10-20 book updates per second
        - For 20 seconds: 20 * 20 = 400 updates minimum
        - With buffer: 30 seconds * 50 updates/sec = 1500 ideal
        - Actual: 50000 for safety (can hold ~25-50 seconds of data)
        """
        self.config = config
        self.horizons_ms = config.get('measurement', {}).get('horizons_ms', [1000, 5000, 10000, 20000])
        
        # Load time offset if exists
        self.time_offset_ms = self._load_time_offset()
        if self.time_offset_ms != 0:
            logger.info(f"Using time offset: {self.time_offset_ms:+d}ms")
        
        # LARGE cache for extended observation
        self.book_cache: Dict[str, deque] = {}
        self.book_cache_size = 50000  # Can hold 25-50 seconds of book data
        self.book_cache_time_window_ms = 30000  # Keep 30 seconds of data
        
        # Price cache for trade data
        self.trade_cache: Dict[str, deque] = {}
        self.trade_cache_size = 50000  # Same large size for trades
        
        # Tolerance settings for price matching
        self.align_tolerance_ms = config.get('measurement', {}).get('align_tolerance_ms', 50)
        self.fallback_tolerance_ms = 1000  # Fallback to 1 second if needed
        
        # Statistics
        self.stats = {
            'book_updates': 0,
            'trade_updates': 0,
            'cache_hits': 0,
            'cache_misses': 0,
            'max_cache_usage': 0
        }
        
        logger.info("Price measurement initialized with LARGE cache",
                   cache_size=self.book_cache_size,
                   time_window_ms=self.book_cache_time_window_ms,
                   horizons=self.horizons_ms)
        
    def _load_time_offset(self) -> int:
        """Load time offset from configuration file"""
        offset_file = Path("config/time_offset.json")
        
        if offset_file.exists():
            try:
                with open(offset_file, 'r') as f:
                    data = json.load(f)
                    offset = data.get('time_offset_ms', 0)
                    logger.info(f"Loaded time offset from file: {offset:+d}ms")
                    return offset
            except Exception as e:
                logger.warning(f"Could not load time offset: {e}")
        
        return 0
        
    def update_book(self, data: Dict[str, Any]) -> None:
        """Update book ticker cache with new data"""
        symbol = data['symbol']
        timestamp = data['event_time']
        
        # Create cache if doesn't exist
        if symbol not in self.book_cache:
            self.book_cache[symbol] = deque(maxlen=self.book_cache_size)
        
        # Add price point
        price_point = PricePoint(
            timestamp=timestamp,
            price=(data['best_bid'] + data['best_ask']) / 2,
            bid=data['best_bid'],
            ask=data['best_ask']
        )
        
        self.book_cache[symbol].append(price_point)
        self.stats['book_updates'] += 1
        
        # Update max cache usage
        cache_usage = len(self.book_cache[symbol])
        if cache_usage > self.stats['max_cache_usage']:
            self.stats['max_cache_usage'] = cache_usage
            
        # Cleanup old data periodically (every 1000 updates)
        if self.stats['book_updates'] % 1000 == 0:
            self._cleanup_old_data(symbol)
    
    def update_trade(self, data: Dict[str, Any]) -> None:
        """Update trade cache with new data"""
        symbol = data['symbol']
        timestamp = data['trade_time']
        
        # Create cache if doesn't exist
        if symbol not in self.trade_cache:
            self.trade_cache[symbol] = deque(maxlen=self.trade_cache_size)
        
        # Add price point
        price_point = PricePoint(
            timestamp=timestamp,
            price=data['price']
        )
        
        self.trade_cache[symbol].append(price_point)
        self.stats['trade_updates'] += 1
    
    def _cleanup_old_data(self, symbol: str) -> None:
        """Remove data older than time window"""
        current_time = int(time.time() * 1000)
        cutoff_time = current_time - self.book_cache_time_window_ms
        
        # Clean book cache
        if symbol in self.book_cache:
            cache = self.book_cache[symbol]
            # Remove old entries from the left
            while cache and cache[0].timestamp < cutoff_time:
                cache.popleft()
        
        # Clean trade cache
        if symbol in self.trade_cache:
            cache = self.trade_cache[symbol]
            while cache and cache[0].timestamp < cutoff_time:
                cache.popleft()
    
    async def measure_forward_prices(self, symbol: str, trigger_time: int,
                                    baseline_price: float) -> List[PriceChange]:
        """Measure prices at configured horizons"""
        measurements = []
        
        for horizon_ms in self.horizons_ms:
            target_time = trigger_time + horizon_ms
            
            # Try to get price from cache
            price = await self._get_price_at_time(symbol, target_time)
            
            if price is not None:
                return_pct = PriceCalculator.calculate_returns(
                    Decimal(str(baseline_price)),
                    Decimal(str(price))
                )
                self.stats['cache_hits'] += 1
                
                measurement = PriceChange(
                    horizon_ms=horizon_ms,
                    baseline_price=Decimal(str(baseline_price)),
                    measured_price=Decimal(str(price)),
                    return_pct=return_pct,
                    measured_time=target_time
                )
                
                logger.info(f"Price measured for {horizon_ms}ms: "
                          f"{price:.2f} ({return_pct:+.4f}%)")
            else:
                self.stats['cache_misses'] += 1
                
                measurement = PriceChange(
                    horizon_ms=horizon_ms,
                    baseline_price=Decimal(str(baseline_price)),
                    measured_price=None,
                    return_pct=None,
                    measured_time=None
                )
                
                # Log with cache info for debugging
                cache_size = len(self.book_cache.get(symbol, []))
                logger.warning(f"No price for {horizon_ms}ms horizon, "
                             f"cache_size={cache_size}, target={target_time}")
            
            measurements.append(measurement)
        
        return measurements
    
    async def _get_price_at_time(self, symbol: str, target_time: int) -> Optional[float]:
        """Get price at specific time from cache"""
        current_time = int(time.time() * 1000) + self.time_offset_ms
        
        # If target time is in the future and reasonably close, wait
        if target_time > current_time:
            wait_ms = target_time - current_time
            if wait_ms <= 1000:  # Wait up to 1 second
                await asyncio.sleep(wait_ms / 1000.0)
        
        # Search in book cache
        if symbol in self.book_cache:
            cache = self.book_cache[symbol]
            
            # Try different tolerance levels
            for tolerance in [self.align_tolerance_ms, 100, 250, 500, self.fallback_tolerance_ms]:
                price = self._search_cache(cache, target_time, tolerance)
                if price is not None:
                    return price
        
        # Fallback to trade cache if book cache fails
        if symbol in self.trade_cache:
            cache = self.trade_cache[symbol]
            for tolerance in [self.align_tolerance_ms, 100, 250, 500, self.fallback_tolerance_ms]:
                price = self._search_cache(cache, target_time, tolerance)
                if price is not None:
                    return price
        
        return None
    
    def _search_cache(self, cache: deque, target_time: int, tolerance_ms: int) -> Optional[float]:
        """Binary search for price in cache"""
        if not cache:
            return None
        
        # Find the closest price point within tolerance
        best_price = None
        best_diff = float('inf')
        
        # Use binary search for efficiency with large cache
        left, right = 0, len(cache) - 1
        
        while left <= right:
            mid = (left + right) // 2
            point = cache[mid]
            
            if point.timestamp < target_time - tolerance_ms:
                left = mid + 1
            elif point.timestamp > target_time + tolerance_ms:
                right = mid - 1
            else:
                # Found within tolerance, check if it's the best
                diff = abs(point.timestamp - target_time)
                if diff < best_diff:
                    best_diff = diff
                    best_price = point.price
                
                # Check neighbors for even better match
                for offset in [-1, 1]:
                    idx = mid + offset
                    if 0 <= idx < len(cache):
                        neighbor = cache[idx]
                        neighbor_diff = abs(neighbor.timestamp - target_time)
                        if neighbor_diff <= tolerance_ms and neighbor_diff < best_diff:
                            best_diff = neighbor_diff
                            best_price = neighbor.price
                
                break
        
        return best_price
    
    def get_stats(self) -> Dict[str, Any]:
        """Get measurement statistics"""
        hit_rate = 0
        total_attempts = self.stats['cache_hits'] + self.stats['cache_misses']
        if total_attempts > 0:
            hit_rate = self.stats['cache_hits'] / total_attempts
        
        return {
            **self.stats,
            'hit_rate': hit_rate,
            'cache_sizes': {
                symbol: {
                    'book': len(self.book_cache.get(symbol, [])),
                    'trade': len(self.trade_cache.get(symbol, []))
                }
                for symbol in set(list(self.book_cache.keys()) + list(self.trade_cache.keys()))
            }
        }