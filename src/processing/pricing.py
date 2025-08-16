"""Price calculation and measurement module with time offset compensation"""

import time
import asyncio
import json
import os
from typing import Dict, Any, Optional, List
from decimal import Decimal
from dataclasses import dataclass
from collections import deque
from pathlib import Path
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class PricePoint:
    """Price point data"""
    price: Decimal
    time: int
    source: str  # 'book' or 'trade'


@dataclass
class PriceChange:
    """Price change data"""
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
    def calculate_return(baseline: Decimal, current: Decimal) -> float:
        """Calculate percentage return"""
        if baseline == 0:
            return 0.0
            
        return float((current - baseline) / baseline * Decimal('100'))


class PriceMeasurement:
    """Measures prices at specific times with time offset compensation"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize price measurement
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.measure_type = config.get('measurement', {}).get('price_type', 'book_mid')
        self.align_tolerance_ms = config.get('measurement', {}).get('align_tolerance_ms', 50)
        self.horizons_ms = config.get('measurement', {}).get('horizons_ms', [50, 100, 250, 500])
        
        # Load time offset if exists
        self.time_offset_ms = self._load_time_offset()
        if self.time_offset_ms != 0:
            logger.info(f"Using time offset: {self.time_offset_ms:+d}ms")
        
        # Enhanced cache with deque for efficiency - EXPANDED for 20+ seconds
        self.book_cache: Dict[str, deque] = {}
        self.book_cache_size = 200000  # Very large cache to ensure 20+ seconds of data
        self.book_cache_time_window_ms = 30000  # Keep 30 seconds of data
        
        # Price cache for trade data - EXPANDED
        self.trade_cache: Dict[str, deque] = {}
        self.trade_cache_size = 50000  # Same large size for trades
        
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
        
        # Fallback: hardcoded offset for your Windows PC
        # Based on measurements, your PC is ~600ms behind Binance
        return 600  # Hardcoded offset
    
    def get_adjusted_time(self) -> int:
        """Get current time adjusted for offset"""
        local_time = int(time.time() * 1000)
        return local_time + self.time_offset_ms
    
    def update_book(self, book_data: Dict[str, Any]) -> None:
        """Update book ticker cache"""
        if book_data.get('type') != 'bookTicker':
            return
            
        symbol = book_data['symbol']
        
        if symbol not in self.book_cache:
            self.book_cache[symbol] = deque(maxlen=self.book_cache_size)
            
        # Add to cache with server timestamp (already in server time)
        self.book_cache[symbol].append({
            'time': book_data['event_time'],  # This is server time
            'bid': book_data['bid_price'],
            'ask': book_data['ask_price'],
            'bid_qty': book_data['bid_qty'],
            'ask_qty': book_data['ask_qty']
        })
        
        # Clean up old data periodically (every 1000 updates to reduce overhead)
        if len(self.book_cache[symbol]) % 1000 == 0:
            self._cleanup_old_cache(symbol)
            
    def update_trade(self, trade_data: Dict[str, Any]) -> None:
        """Update trade cache"""
        if trade_data.get('type') != 'aggTrade':
            return
            
        symbol = trade_data['symbol']
        
        if symbol not in self.trade_cache:
            self.trade_cache[symbol] = deque(maxlen=self.trade_cache_size)
            
        # Add to cache with server timestamp
        self.trade_cache[symbol].append({
            'time': trade_data['trade_time'],  # This is server time
            'price': trade_data['price'],
            'qty': trade_data['quantity'],
            'side': 'SELL' if trade_data['is_buyer_maker'] else 'BUY'
        })
        
    def _cleanup_old_cache(self, symbol: str) -> None:
        """Remove old entries from cache"""
        if symbol not in self.book_cache or not self.book_cache[symbol]:
            return
        
        # Use server time for comparison
        current_server_time = self.get_adjusted_time()
        cutoff_time = current_server_time - self.book_cache_time_window_ms
        
        # Remove old entries from left side of deque
        while self.book_cache[symbol] and self.book_cache[symbol][0]['time'] < cutoff_time:
            self.book_cache[symbol].popleft()
            
    async def get_price_at_time(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get price at specific time (target_time is in server time)"""
        if self.measure_type == 'book_mid':
            return self._get_book_mid_price(symbol, target_time)
        elif self.measure_type == 'book_ask':
            return self._get_book_ask_price(symbol, target_time)
        elif self.measure_type == 'book_bid':
            return self._get_book_bid_price(symbol, target_time)
        elif self.measure_type == 'last_trade':
            return self._get_last_trade_price(symbol, target_time)
        else:
            logger.warning("Unknown measure type", type=self.measure_type)
            return None
            
    def _get_book_mid_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get book mid price"""
        book = self._find_closest_book(symbol, target_time)
        if not book:
            return None
            
        mid_price = (book['bid'] + book['ask']) / Decimal('2')
        
        return PricePoint(
            price=mid_price,
            time=book['time'],
            source='book'
        )
        
    def _get_book_ask_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get book ask price"""
        book = self._find_closest_book(symbol, target_time)
        if not book:
            return None
            
        return PricePoint(
            price=book['ask'],
            time=book['time'],
            source='book'
        )
        
    def _get_book_bid_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get book bid price"""
        book = self._find_closest_book(symbol, target_time)
        if not book:
            return None
            
        return PricePoint(
            price=book['bid'],
            time=book['time'],
            source='book'
        )
        
    def _get_last_trade_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get last trade price"""
        trade = self._find_last_trade(symbol, target_time)
        if not trade:
            return None
            
        return PricePoint(
            price=trade['price'],
            time=trade['time'],
            source='trade'
        )
        
    def _find_closest_book(self, symbol: str, target_time: int) -> Optional[Dict[str, Any]]:
        """Find closest book ticker to target time
        
        Args:
            symbol: Trading symbol
            target_time: Target time (in server time)
            
        Returns:
            Book data or None
        """
        if symbol not in self.book_cache or not self.book_cache[symbol]:
            logger.debug(f"No cache for {symbol}")
            return None
        
        # Convert deque to list for searching
        cache_list = list(self.book_cache[symbol])
        
        if not cache_list:
            return None
        
        # Binary search for closest time
        best_book = None
        best_diff = float('inf')
        
        # Progressive tolerance search - try increasingly relaxed tolerances
        tolerances = [50, 100, 250, 500, 1000, 2000, 5000]
        
        for tolerance in tolerances:
            for book in cache_list:
                diff = abs(book['time'] - target_time)
                
                if diff <= tolerance and diff < best_diff:
                    best_diff = diff
                    best_book = book
            
            if best_book:
                logger.debug(f"Found book at diff={best_diff}ms for target={target_time} with tolerance={tolerance}ms")
                break
        
        if not best_book:
            # Final fallback: get the closest book regardless of tolerance
            for book in cache_list:
                diff = abs(book['time'] - target_time)
                if diff < best_diff:
                    best_diff = diff
                    best_book = book
            
            if best_book and best_diff <= 10000:  # Accept up to 10 seconds difference
                logger.debug(f"Using closest book with diff={best_diff}ms for target={target_time}")
            else:
                logger.debug(f"No acceptable book found for target={target_time}, best_diff={best_diff}ms, cache size={len(cache_list)}")
                best_book = None
        
        return best_book
        
    def _find_last_trade(self, symbol: str, target_time: int) -> Optional[Dict[str, Any]]:
        """Find last trade before target time"""
        if symbol not in self.trade_cache or not self.trade_cache[symbol]:
            return None
            
        # Find last trade before or at target time
        last_trade = None
        
        for trade in reversed(list(self.trade_cache[symbol])):
            if trade['time'] <= target_time:
                last_trade = trade
                break
                
        return last_trade
        
    async def measure_price_changes(self, symbol: str, baseline_price: Decimal, 
                                   trigger_time: int) -> List[PriceChange]:
        """Measure price changes at horizons
        
        Args:
            symbol: Trading symbol
            baseline_price: Baseline price
            trigger_time: Trigger time (in server time)
            
        Returns:
            List of price changes
        """
        # Create parallel tasks for each horizon
        tasks = []
        for horizon_ms in self.horizons_ms:
            task = asyncio.create_task(
                self._measure_single_horizon(symbol, baseline_price, trigger_time, horizon_ms)
            )
            tasks.append(task)
        
        # Wait for all measurements to complete in parallel
        changes = await asyncio.gather(*tasks)
        return changes
    
    async def _measure_single_horizon(self, symbol: str, baseline_price: Decimal,
                                     trigger_time: int, horizon_ms: int) -> PriceChange:
        """Measure price at a single horizon"""
        target_time = trigger_time + horizon_ms
        current_server_time = self.get_adjusted_time()
        
        # Check if we need to wait or can retrieve from cache
        if target_time > current_server_time:
            # Future price - need to wait
            wait_ms = target_time - current_server_time
            if wait_ms > 0:
                # Log wait time for longer horizons
                if wait_ms > 1000:
                    logger.info(f"Waiting {wait_ms/1000:.1f}s for {horizon_ms}ms horizon measurement")
                
                # Wait for the target time (up to the horizon time)
                await asyncio.sleep(wait_ms / 1000.0)
                
        # Try to get price (either from cache or after waiting)
        price_point = await self.get_price_at_time(symbol, target_time)
        
        # Log cache status for debugging
        if not price_point and horizon_ms >= 5000:
            cache_size = len(self.book_cache.get(symbol, []))
            if cache_size > 0:
                cache_list = list(self.book_cache[symbol])
                latest_time = cache_list[-1]['time'] if cache_list else 0
                oldest_time = cache_list[0]['time'] if cache_list else 0
                logger.debug(f"Cache debug for {horizon_ms}ms: target={target_time}, "
                           f"cache_range={oldest_time}-{latest_time}, cache_size={cache_size}")
        
        if price_point:
            return_pct = PriceCalculator.calculate_return(
                baseline_price, 
                price_point.price
            )
            
            change = PriceChange(
                horizon_ms=horizon_ms,
                baseline_price=baseline_price,
                measured_price=price_point.price,
                return_pct=return_pct,
                measured_time=price_point.time
            )
            
            logger.info(f"Price measured for {horizon_ms}ms: {price_point.price} ({return_pct:+.4f}%)")
        else:
            change = PriceChange(
                horizon_ms=horizon_ms,
                baseline_price=baseline_price,
                measured_price=None,
                return_pct=None,
                measured_time=None
            )
            
            # Debug information
            cache_size = len(self.book_cache.get(symbol, []))
            logger.warning(f"No price for {horizon_ms}ms horizon, cache_size={cache_size}, target={target_time}")
        
        return change
        
    def clear_cache(self, symbol: Optional[str] = None) -> None:
        """Clear price cache"""
        if symbol:
            if symbol in self.book_cache:
                self.book_cache[symbol].clear()
            if symbol in self.trade_cache:
                self.trade_cache[symbol].clear()
        else:
            self.book_cache.clear()
            self.trade_cache.clear()