"""Fast asynchronous processor to reduce latency below 100ms"""

import asyncio
import time
from typing import Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor
from ..utils.logger import get_logger

logger = get_logger(__name__)

class FastProcessor:
    """High-performance processor with optimized async handling"""
    
    def __init__(self, trigger_detector, price_measurer, recorder):
        """Initialize fast processor
        
        Args:
            trigger_detector: Trigger detection instance
            price_measurer: Price measurement instance
            recorder: CSV recorder instance
        """
        self.trigger_detector = trigger_detector
        self.price_measurer = price_measurer
        self.recorder = recorder
        
        # Thread pool for blocking operations
        self.executor = ThreadPoolExecutor(max_workers=4)
        
        # Processing queue with priority
        self.process_queue = asyncio.PriorityQueue(maxsize=1000)
        
        # Stats
        self.stats = {
            'total_processed': 0,
            'triggers_detected': 0,
            'avg_latency_ms': 0,
            'max_latency_ms': 0,
            'min_latency_ms': float('inf')
        }
        
        # Latency tracking
        self.latency_samples = []
        self.max_samples = 100
        
        logger.info("Fast processor initialized")
    
    async def process_window(self, window_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process window with minimal latency
        
        Args:
            window_data: Aggregated window data
            
        Returns:
            Trigger data if detected, None otherwise
        """
        start_time = time.time()
        
        try:
            # Step 1: Fast trigger detection (target: <20ms)
            trigger = await self._fast_trigger_check(window_data)
            
            if not trigger:
                self._update_latency(start_time)
                return None
            
            # Step 2: Async price measurement (target: <50ms)
            price_task = asyncio.create_task(
                self._measure_prices_async(trigger)
            )
            
            # Step 3: Prepare record while measuring prices
            record = self._prepare_record(trigger, window_data)
            
            # Step 4: Wait for prices and update record
            prices = await price_task
            record.update(prices)
            
            # Step 5: Non-blocking CSV write
            asyncio.create_task(self._write_record_async(record))
            
            self.stats['triggers_detected'] += 1
            self._update_latency(start_time)
            
            # Log if latency exceeds target
            latency = (time.time() - start_time) * 1000
            if latency > 100:
                logger.warning(f"Processing latency exceeded 100ms: {latency:.1f}ms")
            
            return trigger
            
        except Exception as e:
            logger.error(f"Fast processing error: {e}")
            self._update_latency(start_time)
            return None
        finally:
            self.stats['total_processed'] += 1
    
    async def _fast_trigger_check(self, window_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Optimized trigger detection
        
        Args:
            window_data: Window data to check
            
        Returns:
            Trigger data if detected
        """
        # Run CPU-intensive trigger check in thread pool
        loop = asyncio.get_event_loop()
        trigger = await loop.run_in_executor(
            self.executor,
            self.trigger_detector.check_trigger,
            window_data
        )
        return trigger
    
    async def _measure_prices_async(self, trigger: Dict[str, Any]) -> Dict[str, Any]:
        """Asynchronously measure prices at multiple intervals
        
        Args:
            trigger: Trigger data
            
        Returns:
            Price measurements
        """
        symbol = trigger['symbol']
        trigger_time = trigger['timestamp']
        
        # Create concurrent price measurement tasks
        intervals = [50, 100, 250, 500]
        tasks = []
        
        for interval in intervals:
            task = asyncio.create_task(
                self._get_price_at_interval(symbol, trigger_time, interval)
            )
            tasks.append(task)
        
        # Wait for all measurements
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Build price dict
        prices = {}
        for interval, result in zip(intervals, results):
            if isinstance(result, Exception):
                logger.debug(f"Price measurement failed for {interval}ms: {result}")
                prices[f'price_{interval}ms'] = None
            else:
                prices[f'price_{interval}ms'] = result
        
        return prices
    
    async def _get_price_at_interval(self, symbol: str, trigger_time: int, 
                                    interval_ms: int) -> Optional[float]:
        """Get price at specific interval after trigger
        
        Args:
            symbol: Trading symbol
            trigger_time: Trigger timestamp
            interval_ms: Interval in milliseconds
            
        Returns:
            Price at interval or None
        """
        target_time = trigger_time + interval_ms
        
        # Use optimized price lookup
        price = await self.price_measurer.get_price_at_time_async(
            symbol, target_time
        )
        
        return price
    
    def _prepare_record(self, trigger: Dict[str, Any], 
                       window_data: Dict[str, Any]) -> Dict[str, Any]:
        """Prepare record for CSV output
        
        Args:
            trigger: Trigger data
            window_data: Window data
            
        Returns:
            Record dictionary
        """
        return {
            'timestamp': trigger['timestamp'],
            'symbol': trigger['symbol'],
            'side': trigger['side'],
            'volume': trigger['volume'],
            'buy_volume': window_data.get('buy_volume', 0),
            'sell_volume': window_data.get('sell_volume', 0),
            'count': window_data.get('count', 0),
            'notional_usd': trigger['notional_usd'],
            'vwap': window_data.get('vwap', 0),
            'skew_ratio': trigger['skew_ratio'],
            'trigger_price': trigger['trigger_price']
        }
    
    async def _write_record_async(self, record: Dict[str, Any]):
        """Write record to CSV asynchronously
        
        Args:
            record: Record to write
        """
        try:
            # Use thread pool for file I/O
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                self.executor,
                self.recorder.write_record,
                record
            )
        except Exception as e:
            logger.error(f"Failed to write record: {e}")
    
    def _update_latency(self, start_time: float):
        """Update latency statistics
        
        Args:
            start_time: Processing start time
        """
        latency_ms = (time.time() - start_time) * 1000
        
        # Update samples
        self.latency_samples.append(latency_ms)
        if len(self.latency_samples) > self.max_samples:
            self.latency_samples.pop(0)
        
        # Update stats
        self.stats['avg_latency_ms'] = sum(self.latency_samples) / len(self.latency_samples)
        self.stats['max_latency_ms'] = max(self.stats['max_latency_ms'], latency_ms)
        self.stats['min_latency_ms'] = min(self.stats['min_latency_ms'], latency_ms)
    
    def get_stats(self) -> Dict[str, Any]:
        """Get processor statistics
        
        Returns:
            Statistics dictionary
        """
        return {
            **self.stats,
            'current_queue_size': self.process_queue.qsize() if hasattr(self.process_queue, 'qsize') else 0
        }
    
    async def shutdown(self):
        """Clean shutdown of processor"""
        logger.info("Shutting down fast processor")
        
        # Process remaining items
        while not self.process_queue.empty():
            try:
                await self.process_queue.get()
            except:
                break
        
        # Shutdown executor
        self.executor.shutdown(wait=True)
        
        logger.info("Fast processor shutdown complete",
                   total_processed=self.stats['total_processed'],
                   avg_latency=f"{self.stats['avg_latency_ms']:.1f}ms")