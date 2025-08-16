"""Price calculation and measurement module (Fixed version)"""

import time
import asyncio
from typing import Dict, Any, Optional, List
from decimal import Decimal
from dataclasses import dataclass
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
        """Calculate volume-weighted average price
        
        Args:
            trades: List of trade data
            
        Returns:
            VWAP or None
        """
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
        """Calculate percentage return
        
        Args:
            baseline: Baseline price
            current: Current price
            
        Returns:
            Return percentage
        """
        if baseline == 0:
            return 0.0
            
        return float((current - baseline) / baseline * Decimal('100'))


class PriceMeasurement:
    """Measures prices at specific times"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize price measurement
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.measure_type = config.get('measurement', {}).get('price_type', 'book_mid')
        # FIXED: Increased tolerance from 5ms to 50ms for better data capture
        self.align_tolerance_ms = config.get('measurement', {}).get('align_tolerance_ms', 50)
        self.horizons_ms = config.get('measurement', {}).get('horizons_ms', [50, 100, 250, 500])
        
        # FIXED: Increased cache size from 100 to 1000 for better data retention
        self.book_cache: Dict[str, List[Dict[str, Any]]] = {}
        self.book_cache_size = 1000  # Increased from 100
        self.book_cache_max_age_ms = 5000  # Keep data for 5 seconds
        
        # Price cache for trade data
        self.trade_cache: Dict[str, List[Dict[str, Any]]] = {}
        self.trade_cache_size = 2000  # Increased from 1000
        
    def update_book(self, book_data: Dict[str, Any]) -> None:
        """Update book ticker cache
        
        Args:
            book_data: Book ticker data
        """
        if book_data.get('type') != 'bookTicker':
            return
            
        symbol = book_data['symbol']
        
        if symbol not in self.book_cache:
            self.book_cache[symbol] = []
            
        # Add to cache
        self.book_cache[symbol].append({
            'time': book_data['event_time'],
            'bid': book_data['bid_price'],
            'ask': book_data['ask_price'],
            'bid_qty': book_data['bid_qty'],
            'ask_qty': book_data['ask_qty']
        })
        
        # FIXED: Clean up old data AND trim cache
        current_time = int(time.time() * 1000)
        self.book_cache[symbol] = [
            book for book in self.book_cache[symbol]
            if current_time - book['time'] <= self.book_cache_max_age_ms
        ]
        
        # Trim cache if still too large
        if len(self.book_cache[symbol]) > self.book_cache_size:
            self.book_cache[symbol] = self.book_cache[symbol][-self.book_cache_size:]
            
    def update_trade(self, trade_data: Dict[str, Any]) -> None:
        """Update trade cache
        
        Args:
            trade_data: Trade data
        """
        if trade_data.get('type') != 'aggTrade':
            return
            
        symbol = trade_data['symbol']
        
        if symbol not in self.trade_cache:
            self.trade_cache[symbol] = []
            
        # Add to cache
        self.trade_cache[symbol].append({
            'time': trade_data['trade_time'],
            'price': trade_data['price'],
            'qty': trade_data['quantity'],
            'side': 'SELL' if trade_data['is_buyer_maker'] else 'BUY'
        })
        
        # Trim cache
        if len(self.trade_cache[symbol]) > self.trade_cache_size:
            self.trade_cache[symbol] = self.trade_cache[symbol][-self.trade_cache_size:]
            
    async def get_price_at_time(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get price at specific time
        
        Args:
            symbol: Trading symbol
            target_time: Target time in milliseconds
            
        Returns:
            PricePoint or None
        """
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
        """Get book mid price
        
        Args:
            symbol: Trading symbol
            target_time: Target time
            
        Returns:
            PricePoint or None
        """
        book = self._find_closest_book(symbol, target_time)
        if not book:
            # FIXED: Fallback to last known book if no close match
            book = self._find_last_book(symbol, target_time)
            if not book:
                return None
            
        mid_price = (book['bid'] + book['ask']) / Decimal('2')
        
        return PricePoint(
            price=mid_price,
            time=book['time'],
            source='book'
        )
        
    def _get_book_ask_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get book ask price
        
        Args:
            symbol: Trading symbol
            target_time: Target time
            
        Returns:
            PricePoint or None
        """
        book = self._find_closest_book(symbol, target_time)
        if not book:
            book = self._find_last_book(symbol, target_time)
            if not book:
                return None
            
        return PricePoint(
            price=book['ask'],
            time=book['time'],
            source='book'
        )
        
    def _get_book_bid_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get book bid price
        
        Args:
            symbol: Trading symbol
            target_time: Target time
            
        Returns:
            PricePoint or None
        """
        book = self._find_closest_book(symbol, target_time)
        if not book:
            book = self._find_last_book(symbol, target_time)
            if not book:
                return None
            
        return PricePoint(
            price=book['bid'],
            time=book['time'],
            source='book'
        )
        
    def _get_last_trade_price(self, symbol: str, target_time: int) -> Optional[PricePoint]:
        """Get last trade price
        
        Args:
            symbol: Trading symbol
            target_time: Target time
            
        Returns:
            PricePoint or None
        """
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
            target_time: Target time
            
        Returns:
            Book data or None
        """
        if symbol not in self.book_cache or not self.book_cache[symbol]:
            return None
            
        best_book = None
        best_diff = float('inf')
        
        for book in self.book_cache[symbol]:
            diff = abs(book['time'] - target_time)
            
            # FIXED: Use align_tolerance_ms (now 50ms) for better matching
            if diff <= self.align_tolerance_ms and diff < best_diff:
                best_diff = diff
                best_book = book
                
        return best_book
        
    def _find_last_book(self, symbol: str, target_time: int) -> Optional[Dict[str, Any]]:
        """Find last book ticker before target time (fallback)
        
        Args:
            symbol: Trading symbol
            target_time: Target time
            
        Returns:
            Book data or None
        """
        if symbol not in self.book_cache or not self.book_cache[symbol]:
            return None
            
        # Find last book before target time (up to 1 second old)
        last_book = None
        max_age_ms = 1000  # Allow data up to 1 second old
        
        for book in reversed(self.book_cache[symbol]):
            if book['time'] <= target_time:
                age = target_time - book['time']
                if age <= max_age_ms:
                    last_book = book
                    break
                    
        return last_book
        
    def _find_last_trade(self, symbol: str, target_time: int) -> Optional[Dict[str, Any]]:
        """Find last trade before target time
        
        Args:
            symbol: Trading symbol
            target_time: Target time
            
        Returns:
            Trade data or None
        """
        if symbol not in self.trade_cache or not self.trade_cache[symbol]:
            return None
            
        # Find last trade before or at target time
        last_trade = None
        
        for trade in reversed(self.trade_cache[symbol]):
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
            trigger_time: Trigger time
            
        Returns:
            List of price changes
        """
        changes = []
        
        for horizon_ms in self.horizons_ms:
            target_time = trigger_time + horizon_ms
            
            # Wait if target time is in future
            current_time = int(time.time() * 1000)
            if target_time > current_time:
                wait_ms = target_time - current_time
                # FIXED: Limit wait time to prevent excessive delays
                if wait_ms > 0 and wait_ms < 1000:  # Max 1 second wait
                    await asyncio.sleep(wait_ms / 1000.0)
                    
            # Get price at target time
            price_point = await self.get_price_at_time(symbol, target_time)
            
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
                
                logger.debug("Price measured",
                           symbol=symbol,
                           horizon_ms=horizon_ms,
                           price=float(price_point.price),
                           return_pct=return_pct)
            else:
                change = PriceChange(
                    horizon_ms=horizon_ms,
                    baseline_price=baseline_price,
                    measured_price=None,
                    return_pct=None,
                    measured_time=None
                )
                
                logger.debug("Price measurement failed",
                           symbol=symbol,
                           horizon_ms=horizon_ms,
                           target_time=target_time,
                           cache_size=len(self.book_cache.get(symbol, [])))
                
            changes.append(change)
            
        return changes
        
    def clear_cache(self, symbol: Optional[str] = None) -> None:
        """Clear price cache
        
        Args:
            symbol: Symbol to clear, or None for all
        """
        if symbol:
            if symbol in self.book_cache:
                self.book_cache[symbol].clear()
            if symbol in self.trade_cache:
                self.trade_cache[symbol].clear()
        else:
            self.book_cache.clear()
            self.trade_cache.clear()