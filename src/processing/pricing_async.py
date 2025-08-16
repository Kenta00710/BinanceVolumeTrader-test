"""Asynchronous price measurement with proper waiting for future prices"""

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
    time: int
    price: Decimal
    bid: Optional[Decimal] = None
    ask: Optional[Decimal] = None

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
    def calculate_return(baseline: Decimal, measured: Decimal) -> float:
        """Calculate percentage return"""
        if baseline == 0:
            return 0.0
        return float(((measured - baseline) / baseline) * 100)


class AsyncPriceMeasurement:
    """Price measurement with proper async waiting for future prices"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize price measurement"""
        self.config = config
        self.horizons_ms = config.get('measurement', {}).get('horizons_ms', [1000, 5000, 10000, 20000])
        
        # Load time offset
        self.time_offset_ms = self._load_time_offset()
        if self.time_offset_ms != 0:
            logger.info(f"Using time offset: {self.time_offset_ms:+d}ms")
        
        # Large cache for extended observation
        self.book_cache: Dict[str, deque] = {}
        self.book_cache_size = 50000
        self.book_cache_time_window_ms = 30000
        
        self.trade_cache: Dict[str, deque] = {}
        self.trade_cache_size = 50000
        
        # Tolerances
        self.align_tolerance_ms = config.get('measurement', {}).get('align_tolerance_ms', 50)
        self.fallback_tolerance_ms = 1000
        
        logger.info("Async price measurement initialized",
                   cache_size=self.book_cache_size,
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
    
    def get_adjusted_time(self) -> int:
        """Get current time adjusted for offset (server time)"""
        return int(time.time() * 1000) + self.time_offset_ms
    
    def update_book(self, book_data: Dict[str, Any]) -> None:
        """Update book ticker cache"""
        if book_data.get('type') != 'bookTicker':
            return
            
        symbol = book_data['symbol']
        
        if symbol not in self.book_cache:
            self.book_cache[symbol] = deque(maxlen=self.book_cache_size)
            
        # Add to cache with server timestamp
        self.book_cache[symbol].append({
            'time': book_data['event_time'],
            'bid': book_data['best_bid'],
            'ask': book_data['best_ask'],
            'price': (book_data['best_bid'] + book_data['best_ask']) / 2
        })
    
    def update_trade(self, trade_data: Dict[str, Any]) -> None:
        """Update trade cache"""
        if trade_data.get('type') != 'aggTrade':
            return
            
        symbol = trade_data['symbol']
        
        if symbol not in self.trade_cache:
            self.trade_cache[symbol] = deque(maxlen=self.trade_cache_size)
            
        self.trade_cache[symbol].append({
            'time': trade_data['trade_time'],
            'price': trade_data['price'],
            'qty': trade_data['quantity'],
            'side': 'SELL' if trade_data['is_buyer_maker'] else 'BUY'
        })
    
    async def measure_price_changes_async(self, symbol: str, baseline_price: Decimal, 
                                         trigger_time: int) -> List[PriceChange]:
        """Measure price changes at horizons with proper async waiting
        
        This is the KEY fix: We create parallel tasks for each horizon
        so they can wait independently without blocking each other
        """
        # Create tasks for all horizons in parallel
        tasks = []
        for horizon_ms in self.horizons_ms:
            task = asyncio.create_task(
                self._measure_single_horizon(symbol, baseline_price, trigger_time, horizon_ms)
            )
            tasks.append(task)
        
        # Wait for all measurements to complete
        changes = await asyncio.gather(*tasks)
        
        return changes
    
    async def _measure_single_horizon(self, symbol: str, baseline_price: Decimal,
                                     trigger_time: int, horizon_ms: int) -> PriceChange:
        """Measure price at a single horizon
        
        This method can wait up to horizon_ms milliseconds for the price
        """
        target_time = trigger_time + horizon_ms
        current_server_time = self.get_adjusted_time()
        
        # If target is in the future, wait for it
        if target_time > current_server_time:
            wait_ms = target_time - current_server_time
            
            # For long horizons, wait in chunks to allow periodic cache checks
            if wait_ms > 1000:
                logger.info(f"Waiting {wait_ms/1000:.1f}s for {horizon_ms}ms horizon measurement")
                
                # Wait in 500ms chunks, checking cache periodically
                while wait_ms > 0:
                    chunk_wait = min(500, wait_ms)
                    await asyncio.sleep(chunk_wait / 1000.0)
                    
                    # Check if price is now available
                    price_point = await self._get_price_from_cache(symbol, target_time)
                    if price_point:
                        return_pct = PriceCalculator.calculate_return(
                            baseline_price, 
                            Decimal(str(price_point['price']))
                        )
                        
                        logger.info(f"Price measured for {horizon_ms}ms: "
                                  f"{price_point['price']:.2f} ({return_pct:+.4f}%)")
                        
                        return PriceChange(
                            horizon_ms=horizon_ms,
                            baseline_price=baseline_price,
                            measured_price=Decimal(str(price_point['price'])),
                            return_pct=return_pct,
                            measured_time=price_point['time']
                        )
                    
                    wait_ms -= chunk_wait
                    current_server_time = self.get_adjusted_time()
                    wait_ms = target_time - current_server_time
            else:
                # Short wait - just sleep once
                await asyncio.sleep(wait_ms / 1000.0)
        
        # Try to get price from cache
        price_point = await self._get_price_from_cache(symbol, target_time)
        
        if price_point:
            return_pct = PriceCalculator.calculate_return(
                baseline_price, 
                Decimal(str(price_point['price']))
            )
            
            logger.info(f"Price measured for {horizon_ms}ms: "
                      f"{price_point['price']:.2f} ({return_pct:+.4f}%)")
            
            return PriceChange(
                horizon_ms=horizon_ms,
                baseline_price=baseline_price,
                measured_price=Decimal(str(price_point['price'])),
                return_pct=return_pct,
                measured_time=price_point['time']
            )
        else:
            cache_size = len(self.book_cache.get(symbol, []))
            logger.warning(f"No price for {horizon_ms}ms horizon after waiting, "
                         f"cache_size={cache_size}, target={target_time}")
            
            return PriceChange(
                horizon_ms=horizon_ms,
                baseline_price=baseline_price,
                measured_price=None,
                return_pct=None,
                measured_time=None
            )
    
    async def _get_price_from_cache(self, symbol: str, target_time: int) -> Optional[Dict]:
        """Get price from cache at target time"""
        # Try book cache first
        if symbol in self.book_cache:
            cache = self.book_cache[symbol]
            
            # Try different tolerance levels
            for tolerance in [self.align_tolerance_ms, 100, 250, 500, self.fallback_tolerance_ms]:
                for entry in cache:
                    if abs(entry['time'] - target_time) <= tolerance:
                        return entry
        
        # Fallback to trade cache
        if symbol in self.trade_cache:
            cache = self.trade_cache[symbol]
            
            for tolerance in [self.align_tolerance_ms, 100, 250, 500, self.fallback_tolerance_ms]:
                for entry in cache:
                    if abs(entry['time'] - target_time) <= tolerance:
                        return entry
        
        return None