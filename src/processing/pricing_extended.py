"""Extended price calculator with 20-second observation capability"""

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
    """Price data point with timestamp"""
    timestamp: int
    symbol: str
    price: float
    source: str  # 'book' or 'trade'

@dataclass
class PriceMeasurement:
    """Price measurement result"""
    timestamp: int
    symbol: str
    horizon_ms: int
    price: Optional[float]
    return_pct: Optional[float]
    found: bool
    cache_size: int

class ExtendedPriceCalculator:
    """Extended price calculator with hybrid caching strategy"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize with hybrid caching
        
        Strategy:
        - Recent data (0-5 seconds): Full resolution (every tick)
        - Medium term (5-10 seconds): Sampled every 100ms
        - Long term (10-30 seconds): Sampled every 500ms
        """
        self.config = config['measurement']
        self.horizons_ms = self.config.get('horizons_ms', [1000, 5000, 10000, 20000])
        
        # Hybrid cache configuration
        self.recent_cache_size = 10000  # ~5 seconds of full data
        self.medium_cache_size = 100    # 5-10 seconds sampled
        self.long_cache_size = 60       # 10-30 seconds sampled
        
        # Cache storage
        self.recent_cache = {}  # symbol -> deque of PricePoint
        self.medium_cache = {}  # symbol -> deque of PricePoint (100ms samples)
        self.long_cache = {}    # symbol -> deque of PricePoint (500ms samples)
        
        # Sampling tracking
        self.last_medium_sample = {}  # symbol -> timestamp
        self.last_long_sample = {}    # symbol -> timestamp
        
        # Time offset for synchronization
        self.time_offset_ms = self._load_time_offset()
        
        # Stats
        self.stats = {
            'total_cached': 0,
            'recent_hits': 0,
            'medium_hits': 0,
            'long_hits': 0,
            'cache_misses': 0
        }
        
        logger.info("Extended price calculator initialized",
                   recent_size=self.recent_cache_size,
                   medium_size=self.medium_cache_size,
                   long_size=self.long_cache_size,
                   horizons=self.horizons_ms)
    
    def _load_time_offset(self) -> int:
        """Load time offset from file if exists"""
        offset_file = Path("config/time_offset.json")
        if offset_file.exists():
            try:
                with open(offset_file, 'r') as f:
                    data = json.load(f)
                    offset = data.get('offset_ms', 0)
                    logger.info(f"Loaded time offset: {offset:+d}ms")
                    return offset
            except Exception as e:
                logger.warning(f"Failed to load time offset: {e}")
        return 0
    
    def update_book_price(self, symbol: str, bid: float, ask: float, timestamp: int):
        """Update book-based price with hybrid caching"""
        mid_price = (bid + ask) / 2
        price_point = PricePoint(
            timestamp=timestamp,
            symbol=symbol,
            price=mid_price,
            source='book'
        )
        
        # Always add to recent cache (full resolution)
        if symbol not in self.recent_cache:
            self.recent_cache[symbol] = deque(maxlen=self.recent_cache_size)
        self.recent_cache[symbol].append(price_point)
        
        # Sample for medium cache (every 100ms)
        if symbol not in self.last_medium_sample:
            self.last_medium_sample[symbol] = 0
        
        if timestamp - self.last_medium_sample[symbol] >= 100:
            if symbol not in self.medium_cache:
                self.medium_cache[symbol] = deque(maxlen=self.medium_cache_size)
            self.medium_cache[symbol].append(price_point)
            self.last_medium_sample[symbol] = timestamp
        
        # Sample for long cache (every 500ms)
        if symbol not in self.last_long_sample:
            self.last_long_sample[symbol] = 0
            
        if timestamp - self.last_long_sample[symbol] >= 500:
            if symbol not in self.long_cache:
                self.long_cache[symbol] = deque(maxlen=self.long_cache_size)
            self.long_cache[symbol].append(price_point)
            self.last_long_sample[symbol] = timestamp
        
        self.stats['total_cached'] += 1
    
    def update_trade_price(self, symbol: str, price: float, timestamp: int):
        """Update trade-based price with hybrid caching"""
        price_point = PricePoint(
            timestamp=timestamp,
            symbol=symbol,
            price=price,
            source='trade'
        )
        
        # Same hybrid caching strategy
        if symbol not in self.recent_cache:
            self.recent_cache[symbol] = deque(maxlen=self.recent_cache_size)
        self.recent_cache[symbol].append(price_point)
        
        # Sample for medium and long caches
        if symbol not in self.last_medium_sample:
            self.last_medium_sample[symbol] = 0
        if symbol not in self.last_long_sample:
            self.last_long_sample[symbol] = 0
            
        if timestamp - self.last_medium_sample[symbol] >= 100:
            if symbol not in self.medium_cache:
                self.medium_cache[symbol] = deque(maxlen=self.medium_cache_size)
            self.medium_cache[symbol].append(price_point)
            self.last_medium_sample[symbol] = timestamp
            
        if timestamp - self.last_long_sample[symbol] >= 500:
            if symbol not in self.long_cache:
                self.long_cache[symbol] = deque(maxlen=self.long_cache_size)
            self.long_cache[symbol].append(price_point)
            self.last_long_sample[symbol] = timestamp
    
    async def measure_forward_prices(self, symbol: str, trigger_time: int, 
                                    baseline_price: float) -> List[PriceMeasurement]:
        """Measure prices at configured horizons using hybrid cache"""
        measurements = []
        
        for horizon_ms in self.horizons_ms:
            measurement = await self._measure_at_horizon(
                symbol, trigger_time, horizon_ms, baseline_price
            )
            measurements.append(measurement)
            
            # Log based on horizon
            if measurement.found:
                logger.info(f"Price measured for {horizon_ms}ms: "
                          f"{measurement.price:.2f} "
                          f"({measurement.return_pct:+.4f}%)")
            else:
                logger.warning(f"No price for {horizon_ms}ms horizon",
                             cache_sizes=self._get_cache_sizes(symbol),
                             target=trigger_time + horizon_ms)
        
        return measurements
    
    async def _measure_at_horizon(self, symbol: str, trigger_time: int,
                                 horizon_ms: int, baseline_price: float) -> PriceMeasurement:
        """Measure price at specific horizon using appropriate cache"""
        target_time = trigger_time + horizon_ms
        current_time = int(time.time() * 1000) + self.time_offset_ms
        
        # Determine which cache to use based on horizon
        if horizon_ms <= 5000:
            # Use recent cache for short horizons
            cache = self.recent_cache.get(symbol, deque())
            cache_type = 'recent'
            tolerance_ms = 50
        elif horizon_ms <= 10000:
            # Use medium cache for medium horizons
            cache = self.medium_cache.get(symbol, deque())
            cache_type = 'medium'
            tolerance_ms = 200  # Relaxed tolerance for sampled data
        else:
            # Use long cache for long horizons
            cache = self.long_cache.get(symbol, deque())
            cache_type = 'long'
            tolerance_ms = 500  # More relaxed for long-term data
        
        # Search for price in appropriate cache
        price = self._search_cache(cache, target_time, tolerance_ms)
        
        if price is not None:
            self.stats[f'{cache_type}_hits'] += 1
            return_pct = ((price - baseline_price) / baseline_price) * 100
            return PriceMeasurement(
                timestamp=target_time,
                symbol=symbol,
                horizon_ms=horizon_ms,
                price=price,
                return_pct=return_pct,
                found=True,
                cache_size=len(cache)
            )
        
        # If future time and within reasonable wait
        if target_time > current_time and (target_time - current_time) < 1000:
            await asyncio.sleep((target_time - current_time) / 1000.0)
            # Try again after wait
            price = self._search_cache(cache, target_time, tolerance_ms)
            if price is not None:
                return_pct = ((price - baseline_price) / baseline_price) * 100
                return PriceMeasurement(
                    timestamp=target_time,
                    symbol=symbol,
                    horizon_ms=horizon_ms,
                    price=price,
                    return_pct=return_pct,
                    found=True,
                    cache_size=len(cache)
                )
        
        self.stats['cache_misses'] += 1
        return PriceMeasurement(
            timestamp=target_time,
            symbol=symbol,
            horizon_ms=horizon_ms,
            price=None,
            return_pct=None,
            found=False,
            cache_size=len(cache)
        )
    
    def _search_cache(self, cache: deque, target_time: int, 
                     tolerance_ms: int) -> Optional[float]:
        """Search cache for price near target time"""
        if not cache:
            return None
        
        # Binary search for efficiency
        best_price = None
        best_diff = float('inf')
        
        for price_point in cache:
            time_diff = abs(price_point.timestamp - target_time)
            if time_diff <= tolerance_ms and time_diff < best_diff:
                best_price = price_point.price
                best_diff = time_diff
                
        return best_price
    
    def _get_cache_sizes(self, symbol: str) -> Dict[str, int]:
        """Get current cache sizes for symbol"""
        return {
            'recent': len(self.recent_cache.get(symbol, [])),
            'medium': len(self.medium_cache.get(symbol, [])),
            'long': len(self.long_cache.get(symbol, []))
        }
    
    def get_stats(self) -> Dict[str, Any]:
        """Get calculator statistics"""
        total_hits = (self.stats['recent_hits'] + 
                     self.stats['medium_hits'] + 
                     self.stats['long_hits'])
        
        hit_rate = 0
        if total_hits + self.stats['cache_misses'] > 0:
            hit_rate = total_hits / (total_hits + self.stats['cache_misses'])
        
        return {
            **self.stats,
            'total_hits': total_hits,
            'hit_rate': hit_rate,
            'cache_sizes': {
                symbol: self._get_cache_sizes(symbol)
                for symbol in self.recent_cache.keys()
            }
        }
    
    def cleanup_old_data(self):
        """Periodic cleanup of old data"""
        current_time = int(time.time() * 1000)
        cutoff_recent = current_time - 5000   # 5 seconds
        cutoff_medium = current_time - 10000  # 10 seconds
        cutoff_long = current_time - 30000    # 30 seconds
        
        # Clean recent cache
        for symbol, cache in self.recent_cache.items():
            while cache and cache[0].timestamp < cutoff_recent:
                cache.popleft()
        
        # Clean medium cache
        for symbol, cache in self.medium_cache.items():
            while cache and cache[0].timestamp < cutoff_medium:
                cache.popleft()
        
        # Clean long cache
        for symbol, cache in self.long_cache.items():
            while cache and cache[0].timestamp < cutoff_long:
                cache.popleft()