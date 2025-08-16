#!/usr/bin/env python
"""Test script to diagnose price measurement issues"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import time
from decimal import Decimal
from src.processing.pricing import PriceMeasurement
from src.utils import setup_logging
import structlog

async def test_price_measurement():
    """Test price measurement functionality"""
    
    setup_logging("DEBUG", "console")
    logger = structlog.get_logger(__name__)
    
    # Create test configuration
    config = {
        'measurement': {
            'price_type': 'book_mid',
            'align_tolerance_ms': 50,  # Increased tolerance
            'horizons_ms': [50, 100, 250, 500]
        }
    }
    
    # Initialize price measurement
    price_measure = PriceMeasurement(config)
    
    logger.info("Starting price measurement test")
    
    # Simulate book ticker updates
    current_time = int(time.time() * 1000)
    
    for i in range(100):  # Add 100 book ticker entries
        book_data = {
            'type': 'bookTicker',
            'symbol': 'BTCUSDT',
            'event_time': current_time + (i * 10),  # Every 10ms
            'bid_price': Decimal('117600') + Decimal(str(i * 0.1)),
            'ask_price': Decimal('117601') + Decimal(str(i * 0.1)),
            'bid_qty': Decimal('1.0'),
            'ask_qty': Decimal('1.0')
        }
        price_measure.update_book(book_data)
    
    logger.info(f"Added {len(price_measure.book_cache.get('BTCUSDT', []))} book entries")
    
    # Test price retrieval at different times
    test_times = [
        current_time + 250,  # Should find exact match
        current_time + 255,  # Should find within tolerance
        current_time + 500,  # Should find exact match
        current_time + 1000, # Should find exact match
        current_time + 2000, # May not find (too far)
    ]
    
    for test_time in test_times:
        price_point = await price_measure.get_price_at_time('BTCUSDT', test_time)
        if price_point:
            logger.info(f"Price at {test_time}: {price_point.price}, source: {price_point.source}")
        else:
            logger.warning(f"No price found for time {test_time}")
    
    # Test price change measurement
    baseline_price = Decimal('117600')
    trigger_time = current_time + 500
    
    logger.info("Testing price change measurement...")
    changes = await price_measure.measure_price_changes('BTCUSDT', baseline_price, trigger_time)
    
    for change in changes:
        if change.measured_price:
            logger.info(f"Horizon {change.horizon_ms}ms: price={change.measured_price}, return={change.return_pct:.4f}%")
        else:
            logger.warning(f"Horizon {change.horizon_ms}ms: No price data")
    
    # Summary
    successful = sum(1 for c in changes if c.measured_price is not None)
    total = len(changes)
    logger.info(f"\nSummary: {successful}/{total} price measurements successful")
    
    # Check cache status
    cache_size = len(price_measure.book_cache.get('BTCUSDT', []))
    logger.info(f"Final cache size: {cache_size} entries")
    
    if cache_size > 0:
        cache = price_measure.book_cache['BTCUSDT']
        oldest = cache[0]['time']
        newest = cache[-1]['time']
        logger.info(f"Cache time range: {newest - oldest}ms")

if __name__ == '__main__':
    asyncio.run(test_price_measurement())