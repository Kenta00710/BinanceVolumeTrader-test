#!/usr/bin/env python3
"""Analyze cache behavior and data rate"""

import sys
import os
import time
import asyncio
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.main import TradingBot
from src.config.loader import ConfigLoader
from src.utils.logger import setup_logging
import structlog

async def monitor_cache():
    """Monitor cache growth and data rate"""
    
    # Setup logging
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    
    print("=" * 60)
    print("CACHE ANALYSIS")
    print("=" * 60)
    
    # Load configuration
    config_loader = ConfigLoader("config/config.yaml")
    config = config_loader.load()
    
    # Create bot
    bot = TradingBot(config)
    
    # Start bot
    await bot.start()
    
    print("\nMonitoring cache for 60 seconds...")
    print("Time | Cache Size | Updates/sec | Est. Coverage")
    print("-" * 60)
    
    start_time = time.time()
    last_check = start_time
    last_size = 0
    
    for i in range(60):
        await asyncio.sleep(1)
        
        # Get cache size
        if hasattr(bot, 'price_measurer') and 'BTCUSDT' in bot.price_measurer.book_cache:
            cache_size = len(bot.price_measurer.book_cache['BTCUSDT'])
            
            # Calculate rate
            elapsed = time.time() - last_check
            size_diff = cache_size - last_size
            rate = size_diff / elapsed if elapsed > 0 else 0
            
            # Estimate coverage
            if rate > 0:
                coverage_seconds = cache_size / rate
            else:
                coverage_seconds = 0
            
            print(f"{i:3d}s | {cache_size:10d} | {rate:11.1f} | {coverage_seconds:6.1f}s")
            
            last_check = time.time()
            last_size = cache_size
            
            # Check if we're hitting maxlen
            if cache_size >= 49000:
                print("\n⚠️ WARNING: Cache is near or at maximum capacity!")
                print(f"   Cache size: {cache_size} / {bot.price_measurer.book_cache_size}")
    
    # Final analysis
    print("\n" + "=" * 60)
    print("ANALYSIS RESULTS")
    print("=" * 60)
    
    if hasattr(bot, 'price_measurer') and 'BTCUSDT' in bot.price_measurer.book_cache:
        final_size = len(bot.price_measurer.book_cache['BTCUSDT'])
        max_size = bot.price_measurer.book_cache_size
        
        print(f"Final cache size: {final_size} / {max_size}")
        print(f"Cache utilization: {(final_size/max_size)*100:.1f}%")
        
        # Check actual data
        cache_list = list(bot.price_measurer.book_cache['BTCUSDT'])
        if cache_list:
            oldest = cache_list[0]['time']
            newest = cache_list[-1]['time']
            time_span = (newest - oldest) / 1000.0  # Convert to seconds
            
            print(f"Time span in cache: {time_span:.1f} seconds")
            print(f"Data density: {final_size/time_span:.1f} updates/sec")
            
            if time_span < 20:
                print("\n❌ Cache does not contain 20 seconds of data!")
                print(f"   Current coverage: {time_span:.1f}s")
                print(f"   Needed: 20.0s")
                print(f"   Shortfall: {20-time_span:.1f}s")
            else:
                print("\n✅ Cache contains sufficient data for 20-second observation")
    
    # Stop bot
    await bot.stop()

if __name__ == "__main__":
    print("Starting cache analysis...")
    
    try:
        asyncio.run(monitor_cache())
    except KeyboardInterrupt:
        print("\n\nAnalysis interrupted")
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()