"""Trigger detection module"""

from typing import Dict, Any, Optional, List
from decimal import Decimal
from dataclasses import dataclass
import structlog
from .aggregator import WindowData

logger = structlog.get_logger(__name__)


@dataclass
class SkewResult:
    """Skew analysis result"""
    ratio: float
    dominant_side: str
    buy_ratio: float


@dataclass
class TriggerEvent:
    """Trigger event data"""
    symbol: str
    bucket: int
    trigger_time: int
    baseline_price: Decimal
    dominant_side: str
    skew_ratio: float
    total_qty: Decimal
    total_notional: Decimal
    buy_qty: Decimal
    sell_qty: Decimal
    window_data: WindowData


class TriggerDetector:
    """Detects trigger conditions"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize trigger detector
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.triggers = config.get('triggers', {})
        self.skew_min_ratio = self.triggers.get('skew_min_ratio', 2.5)
        self.volume_conditions = self.triggers.get('volume_conditions', {})
        self.window_ms = config.get('window', {}).get('size_ms', 100)
        self.stats = {
            'triggers_detected': 0,
            'windows_checked': 0,
            'volume_passed': 0,
            'skew_passed': 0
        }
        
    def check_trigger(self, window: WindowData) -> Optional[TriggerEvent]:
        """Check if window meets trigger conditions
        
        Args:
            window: Window data
            
        Returns:
            TriggerEvent if triggered, None otherwise
        """
        self.stats['windows_checked'] += 1
        
        # Check volume condition
        if not self._check_volume_condition(window):
            return None
            
        self.stats['volume_passed'] += 1
        
        # Check skew condition
        skew_result = self._check_skew_condition(window)
        if not skew_result:
            return None
            
        self.stats['skew_passed'] += 1
        self.stats['triggers_detected'] += 1
        
        # Calculate baseline price
        baseline_price = self._calculate_baseline_price(window)
        
        # Create trigger event
        trigger = TriggerEvent(
            symbol=window.symbol,
            bucket=window.bucket,
            trigger_time=window.bucket + self.window_ms,
            baseline_price=baseline_price,
            dominant_side=skew_result.dominant_side,
            skew_ratio=skew_result.ratio,
            total_qty=window.q_buy + window.q_sell,
            total_notional=window.notional_buy + window.notional_sell,
            buy_qty=window.q_buy,
            sell_qty=window.q_sell,
            window_data=window
        )
        
        logger.info("Trigger detected",
                   symbol=window.symbol,
                   bucket=window.bucket,
                   dominant_side=skew_result.dominant_side,
                   skew_ratio=skew_result.ratio,
                   total_qty=float(trigger.total_qty))
        
        return trigger
    
    def _check_volume_condition(self, window: WindowData) -> bool:
        """Check volume condition
        
        Args:
            window: Window data
            
        Returns:
            True if volume condition met
        """
        # Get conditions for symbol
        conditions = self._get_symbol_conditions(window.symbol)
        
        if not conditions:
            return False
            
        min_qty = conditions.get('min_qty', 0)
        min_notional = conditions.get('min_notional_usd', 0)
        
        # Check quantity condition
        total_qty = window.q_buy + window.q_sell
        if min_qty > 0 and total_qty >= Decimal(str(min_qty)):
            return True
            
        # Check notional condition
        total_notional = window.notional_buy + window.notional_sell
        if min_notional > 0 and total_notional >= Decimal(str(min_notional)):
            return True
            
        return False
    
    def _check_skew_condition(self, window: WindowData) -> Optional[SkewResult]:
        """Check skew condition
        
        Args:
            window: Window data
            
        Returns:
            SkewResult if skew condition met, None otherwise
        """
        buy_qty = float(window.q_buy)
        sell_qty = float(window.q_sell)
        
        # Zero check - using appropriate epsilon to avoid division issues
        epsilon = 0.001  # Reasonable minimum volume threshold (0.001 BTC)
        max_side = max(buy_qty, sell_qty)
        min_side = min(buy_qty, sell_qty)
        
        # Both sides must have meaningful volume
        if max_side < epsilon:  # Both effectively zero
            return None
        
        # If one side is zero or very small, use epsilon for ratio calculation
        if min_side < epsilon:
            min_side = epsilon
            
        # Calculate ratio - no artificial cap, let real values show
        ratio = max_side / min_side
        
        if ratio < self.skew_min_ratio:
            return None
            
        # Determine dominant side
        dominant_side = "BUY" if buy_qty > sell_qty else "SELL"
        
        # Calculate buy ratio
        total_qty = buy_qty + sell_qty
        buy_ratio = buy_qty / total_qty if total_qty > 0 else 0
        
        return SkewResult(
            ratio=ratio,
            dominant_side=dominant_side,
            buy_ratio=buy_ratio
        )
    
    def _calculate_baseline_price(self, window: WindowData) -> Decimal:
        """Calculate baseline price
        
        Args:
            window: Window data
            
        Returns:
            Baseline price
        """
        method = self.config.get('measurement', {}).get('baseline_method', 'vwap')
        
        if method == 'vwap':
            if window.price_vwap:
                return window.price_vwap
            # Fallback to last price
            return window.price_last or Decimal('0')
            
        elif method == 'last':
            return window.price_last or Decimal('0')
            
        elif method == 'mid':
            if window.price_min and window.price_max:
                return (window.price_min + window.price_max) / Decimal('2')
            return window.price_last or Decimal('0')
            
        elif method == 'first':
            return window.price_first or window.price_last or Decimal('0')
            
        else:
            logger.warning("Unknown baseline method, using VWAP", method=method)
            return window.price_vwap or window.price_last or Decimal('0')
    
    def _get_symbol_conditions(self, symbol: str) -> Dict[str, Any]:
        """Get volume conditions for symbol
        
        Args:
            symbol: Trading symbol
            
        Returns:
            Volume conditions dictionary
        """
        # Single symbol configuration - use triggers directly
        return {
            'min_qty': self.triggers.get('min_qty', 0),
            'min_notional_usd': self.triggers.get('min_notional_usd', 0)
        }
    
    def get_stats(self) -> Dict[str, Any]:
        """Get detector statistics
        
        Returns:
            Statistics dictionary
        """
        return self.stats.copy()
    
    def reset_stats(self) -> None:
        """Reset statistics"""
        self.stats = {
            'triggers_detected': 0,
            'windows_checked': 0,
            'volume_passed': 0,
            'skew_passed': 0
        }