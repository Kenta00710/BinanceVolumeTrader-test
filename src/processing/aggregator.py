"""Window aggregation module"""

import time
from typing import Dict, Any, List, Optional
from decimal import Decimal
from dataclasses import dataclass, field
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class WindowData:
    """Data for a single time window"""
    bucket: int
    symbol: str
    
    # Buy side (taker buy, m=false)
    q_buy: Decimal = Decimal('0')
    n_buy: int = 0
    notional_buy: Decimal = Decimal('0')
    
    # Sell side (taker sell, m=true)
    q_sell: Decimal = Decimal('0')
    n_sell: int = 0
    notional_sell: Decimal = Decimal('0')
    
    # Price statistics
    price_min: Optional[Decimal] = None
    price_max: Optional[Decimal] = None
    price_first: Optional[Decimal] = None
    price_last: Optional[Decimal] = None
    price_vwap: Optional[Decimal] = None
    
    # Metadata
    first_trade_time: Optional[int] = None
    last_trade_time: Optional[int] = None
    trades: List[Dict] = field(default_factory=list)
    
    def reset(self) -> 'WindowData':
        """Reset window data for reuse"""
        self.q_buy = Decimal('0')
        self.n_buy = 0
        self.notional_buy = Decimal('0')
        self.q_sell = Decimal('0')
        self.n_sell = 0
        self.notional_sell = Decimal('0')
        self.price_min = None
        self.price_max = None
        self.price_first = None
        self.price_last = None
        self.price_vwap = None
        self.first_trade_time = None
        self.last_trade_time = None
        self.trades.clear()
        return self


class WindowAggregator:
    """Aggregates trades into time windows"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize aggregator
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.window_ms = config.get('window', {}).get('size_ms', 100)
        self.late_allow_ms = config.get('window', {}).get('late_allow_ms', 50)
        self.windows: Dict[str, Dict[int, WindowData]] = {}
        self.completed_windows: List[WindowData] = []
        self.stats = {
            'windows_created': 0,
            'windows_completed': 0,
            'trades_processed': 0,
            'late_trades': 0
        }
        
    def get_bucket(self, trade_time_ms: int) -> int:
        """Get window bucket for trade time
        
        Args:
            trade_time_ms: Trade time in milliseconds
            
        Returns:
            Window bucket start time
        """
        return (trade_time_ms // self.window_ms) * self.window_ms
    
    def is_window_complete(self, bucket: int, current_time_ms: int) -> bool:
        """Check if window is complete
        
        Args:
            bucket: Window bucket start time
            current_time_ms: Current time in milliseconds
            
        Returns:
            True if window is complete
        """
        window_end = bucket + self.window_ms
        grace_end = window_end + self.late_allow_ms
        return current_time_ms >= grace_end
    
    def should_process_late_event(self, event_bucket: int, current_bucket: int) -> bool:
        """Check if late event should be processed
        
        Args:
            event_bucket: Event window bucket
            current_bucket: Current window bucket
            
        Returns:
            True if event should be processed
        """
        bucket_diff = current_bucket - event_bucket
        max_late_buckets = self.late_allow_ms // self.window_ms + 1
        return bucket_diff <= max_late_buckets
    
    def process_trade(self, trade: Dict[str, Any]) -> Optional[WindowData]:
        """Process a trade message
        
        Args:
            trade: Trade data
            
        Returns:
            Completed window if any
        """
        if trade.get('type') != 'aggTrade':
            return None
            
        symbol = trade['symbol']
        trade_time = trade['trade_time']
        price = trade['price']
        quantity = trade['quantity']
        is_buyer_maker = trade['is_buyer_maker']
        
        # Get bucket
        bucket = self.get_bucket(trade_time)
        current_time = int(time.time() * 1000)
        current_bucket = self.get_bucket(current_time)
        
        # Check if trade is too late
        if not self.should_process_late_event(bucket, current_bucket):
            logger.debug("Trade too late, skipping",
                        symbol=symbol,
                        bucket=bucket,
                        current_bucket=current_bucket)
            self.stats['late_trades'] += 1
            return None
            
        # Initialize symbol windows if needed
        if symbol not in self.windows:
            self.windows[symbol] = {}
            
        # Get or create window
        if bucket not in self.windows[symbol]:
            self.windows[symbol][bucket] = WindowData(
                bucket=bucket,
                symbol=symbol
            )
            self.stats['windows_created'] += 1
            
        window = self.windows[symbol][bucket]
        
        # Update window data
        notional = price * quantity
        
        if is_buyer_maker:  # Sell (taker sell)
            window.q_sell += quantity
            window.n_sell += 1
            window.notional_sell += notional
        else:  # Buy (taker buy)
            window.q_buy += quantity
            window.n_buy += 1
            window.notional_buy += notional
            
        # Update price statistics
        if window.price_first is None:
            window.price_first = price
            window.first_trade_time = trade_time
            
        window.price_last = price
        window.last_trade_time = trade_time
        
        if window.price_min is None or price < window.price_min:
            window.price_min = price
            
        if window.price_max is None or price > window.price_max:
            window.price_max = price
            
        # Store trade for detailed analysis if needed
        if len(window.trades) < 1000:  # Limit stored trades
            window.trades.append({
                'time': trade_time,
                'price': price,
                'qty': quantity,
                'side': 'SELL' if is_buyer_maker else 'BUY'
            })
            
        self.stats['trades_processed'] += 1
        
        # Check for completed windows
        completed = self.check_completed_windows(symbol, current_time)
        
        return completed[0] if completed else None
    
    def check_completed_windows(self, symbol: str, current_time_ms: int) -> List[WindowData]:
        """Check for completed windows
        
        Args:
            symbol: Trading symbol
            current_time_ms: Current time in milliseconds
            
        Returns:
            List of completed windows
        """
        completed = []
        
        if symbol not in self.windows:
            return completed
            
        buckets_to_remove = []
        
        for bucket, window in self.windows[symbol].items():
            if self.is_window_complete(bucket, current_time_ms):
                # Calculate VWAP
                total_qty = window.q_buy + window.q_sell
                total_notional = window.notional_buy + window.notional_sell
                
                if total_qty > 0:
                    window.price_vwap = total_notional / total_qty
                elif window.price_last is not None:
                    window.price_vwap = window.price_last
                    
                completed.append(window)
                buckets_to_remove.append(bucket)
                self.stats['windows_completed'] += 1
                
                logger.debug("Window completed",
                           symbol=symbol,
                           bucket=bucket,
                           buy_qty=float(window.q_buy),
                           sell_qty=float(window.q_sell))
                
        # Remove completed windows
        for bucket in buckets_to_remove:
            del self.windows[symbol][bucket]
            
        return completed
    
    def flush_all_windows(self) -> List[WindowData]:
        """Flush all pending windows
        
        Returns:
            List of all pending windows
        """
        all_windows = []
        
        for symbol, symbol_windows in self.windows.items():
            for bucket, window in symbol_windows.items():
                # Calculate VWAP
                total_qty = window.q_buy + window.q_sell
                total_notional = window.notional_buy + window.notional_sell
                
                if total_qty > 0:
                    window.price_vwap = total_notional / total_qty
                elif window.price_last is not None:
                    window.price_vwap = window.price_last
                    
                all_windows.append(window)
                
        self.windows.clear()
        return all_windows
    
    def get_stats(self) -> Dict[str, Any]:
        """Get aggregator statistics
        
        Returns:
            Statistics dictionary
        """
        return {
            **self.stats,
            'pending_windows': sum(len(w) for w in self.windows.values()),
            'symbols_tracked': list(self.windows.keys())
        }
        
    def reset_stats(self) -> None:
        """Reset statistics"""
        self.stats = {
            'windows_created': 0,
            'windows_completed': 0,
            'trades_processed': 0,
            'late_trades': 0
        }