"""Price measurement with snapshot approach for reliable long-term measurements"""

import asyncio
import time
import json
import os
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional, Any, Tuple
from pathlib import Path
import structlog
from copy import copy

logger = structlog.get_logger(__name__)

@dataclass
class PricePoint:
    """Price data point"""
    price: Decimal
    time: int
    source: str = 'book'
    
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


class SnapshotPriceMeasurement:
    """Price measurement with snapshot approach"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize price measurement"""
        self.config = config
        self.horizons_ms = config.get('measurement', {}).get('horizons_ms', [1000, 5000, 10000, 20000])
        self.measure_type = config.get('measurement', {}).get('price_type', 'book_mid')
        
        # Load time offset
        self.time_offset_ms = self._load_time_offset()
        if self.time_offset_ms != 0:
            logger.info(f"Using time offset: {self.time_offset_ms:+d}ms")
        
        # Large rolling buffer for continuous data collection
        self.book_buffer: Dict[str, deque] = {}
        # Dynamically set buffer size based on max horizon
        max_horizon_ms = max(self.horizons_ms) if self.horizons_ms else 20000
        # Buffer size: enough for max_horizon * 3 + 120s safety margin
        # Assuming ~1000 updates/sec for book ticker (high frequency)
        buffer_time_ms = max_horizon_ms * 3 + 120000  # Triple the max horizon + 120s margin
        self.buffer_size = (buffer_time_ms * 1000) // 1000  # 1000 updates per second
        
        # Snapshot storage for active measurements
        self.measurement_snapshots: Dict[str, List[Dict]] = {}
        
        # Tolerances
        self.align_tolerance_ms = config.get('measurement', {}).get('align_tolerance_ms', 50)
        
        logger.info("Snapshot price measurement initialized",
                   buffer_size=self.buffer_size,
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
        """Get current time adjusted for offset"""
        return int(time.time() * 1000) + self.time_offset_ms
    
    def update_book(self, book_data: Dict[str, Any]) -> None:
        """Update book ticker buffer"""
        if book_data.get('type') != 'bookTicker':
            return
            
        symbol = book_data['symbol']
        
        if symbol not in self.book_buffer:
            self.book_buffer[symbol] = deque(maxlen=self.buffer_size)
            
        # Add to buffer
        self.book_buffer[symbol].append({
            'time': book_data['event_time'],
            'bid': book_data['bid_price'],
            'ask': book_data['ask_price'],
            'price': (book_data['bid_price'] + book_data['ask_price']) / 2
        })
    
    def update_trade(self, trade_data: Dict[str, Any]) -> None:
        """Update trade cache (not used in snapshot approach)"""
        pass
    
    async def measure_price_changes(self, symbol: str, baseline_price: Decimal, 
                                   trigger_time: int) -> List[PriceChange]:
        """Measure price changes with snapshot approach
        
        KEY IMPROVEMENT: Take a snapshot at measurement start to prevent
        data from being pushed out during the wait period
        """
        
        # Take snapshot of current buffer
        snapshot_key = f"{symbol}_{trigger_time}"
        if symbol in self.book_buffer:
            # Copy entire buffer for measurement (covers all horizons)
            current_buffer = list(self.book_buffer[symbol])
            self.measurement_snapshots[snapshot_key] = current_buffer
            logger.debug(f"Snapshot taken: {len(current_buffer)} data points")
        else:
            self.measurement_snapshots[snapshot_key] = []
            logger.warning(f"No buffer data for {symbol}")
        
        # Create parallel measurement tasks
        tasks = []
        for horizon_ms in self.horizons_ms:
            task = asyncio.create_task(
                self._measure_single_horizon(snapshot_key, symbol, baseline_price, 
                                            trigger_time, horizon_ms)
            )
            tasks.append(task)
        
        # Wait for all measurements
        changes = await asyncio.gather(*tasks)
        
        # Clean up snapshot
        if snapshot_key in self.measurement_snapshots:
            del self.measurement_snapshots[snapshot_key]
        
        return changes
    
    async def _measure_single_horizon(self, snapshot_key: str, symbol: str, 
                                     baseline_price: Decimal, trigger_time: int, 
                                     horizon_ms: int) -> PriceChange:
        """Measure price at single horizon using snapshot"""
        target_time = trigger_time + horizon_ms
        current_server_time = self.get_adjusted_time()
        
        # Wait if target is in future
        if target_time > current_server_time:
            wait_ms = target_time - current_server_time
            if wait_ms > 0:
                if wait_ms > 1000:
                    logger.info(f"Waiting {wait_ms/1000:.1f}s for {horizon_ms}ms horizon measurement")
                await asyncio.sleep(wait_ms / 1000.0)
                
                # After waiting, for 20-second measurement use current price
                pass
        
        # After waiting, search for price near the target time
        price_point = None
        
        # First try to get from live buffer (most recent data)
        if symbol in self.book_buffer:
            buffer_data = list(self.book_buffer[symbol])
            if buffer_data:
                # Search for price near target time with tolerance
                price_point = self._search_buffer(buffer_data, target_time)
                
                # If not found, use the most recent price
                if not price_point and buffer_data:
                    price_point = buffer_data[-1]
                    logger.debug(f"Using latest price for {horizon_ms}ms: {price_point['price']:.2f}")
        
        # If still not found, try snapshot
        if not price_point:
            price_point = self._get_price_from_snapshot(snapshot_key, target_time)
            
        if not price_point:
            logger.warning(f"No price data available for {horizon_ms}ms horizon")
        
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
            # Debug: check buffer contents
            if symbol in self.book_buffer:
                buffer_data = list(self.book_buffer[symbol])
                if buffer_data:
                    latest_time = buffer_data[-1]['time']
                    oldest_time = buffer_data[0]['time']
                    logger.warning(f"No price for {horizon_ms}ms horizon, target={target_time}, "
                                 f"buffer range: {oldest_time} to {latest_time}, "
                                 f"buffer size: {len(buffer_data)}")
                else:
                    logger.warning(f"No price for {horizon_ms}ms horizon, target={target_time}, empty buffer")
            else:
                logger.warning(f"No price for {horizon_ms}ms horizon, target={target_time}, no buffer")
            
            return PriceChange(
                horizon_ms=horizon_ms,
                baseline_price=baseline_price,
                measured_price=None,
                return_pct=None,
                measured_time=None
            )
    
    def _get_price_from_snapshot(self, snapshot_key: str, target_time: int) -> Optional[Dict]:
        """Get price from snapshot"""
        if snapshot_key not in self.measurement_snapshots:
            return None
        
        snapshot = self.measurement_snapshots[snapshot_key]
        return self._search_buffer(snapshot, target_time)
    
    def _search_buffer(self, buffer: List[Dict], target_time: int) -> Optional[Dict]:
        """Search buffer for price at target time"""
        if not buffer:
            return None
        
        # Progressive tolerance search
        tolerances = [50, 100, 250, 500, 1000, 2000, 5000, 10000]
        
        for tolerance in tolerances:
            for entry in buffer:
                if abs(entry['time'] - target_time) <= tolerance:
                    return entry
        
        return None
    
    # Compatibility methods for existing interface
    async def get_price_at_time(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get price at specific time (compatibility method)"""
        if symbol in self.book_buffer:
            price_data = self._search_buffer(list(self.book_buffer[symbol]), target_time)
            if price_data:
                return PricePoint(
                    price=Decimal(str(price_data['price'])),
                    time=price_data['time'],
                    source='book'
                )
        return None
    
    def clear_cache(self, symbol: Optional[str] = None) -> None:
        """Clear buffer"""
        if symbol:
            if symbol in self.book_buffer:
                self.book_buffer[symbol].clear()
        else:
            for buffer in self.book_buffer.values():
                buffer.clear()