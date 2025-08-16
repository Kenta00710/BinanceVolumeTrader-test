#!/usr/bin/env python3
"""Test script for large cache configuration (20-second observation)"""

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

async def run_test():
    """Run bot with large cache configuration"""
    
    # Setup logging
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    
    print("=" * 60)
    print("LARGE CACHE TEST - 20 Second Price Observation")
    print("=" * 60)
    print("\nConfiguration:")
    print("- Cache size: 50,000 entries (25-50 seconds of data)")
    print("- Observation horizons: 1s, 5s, 10s, 20s")
    print("- Memory usage: ~10-20 MB additional")
    print("\nRunning for 60 seconds...")
    print("-" * 60)
    
    # Load configuration
    config_path = "config/config.yaml"
    config_loader = ConfigLoader(config_path)
    config = config_loader.load()
    
    # Create bot
    bot = TradingBot(config)
    
    # Start bot
    await bot.start()
    
    # Monitor for 60 seconds
    start_time = time.time()
    last_stats_time = start_time
    
    while time.time() - start_time < 60:
        await asyncio.sleep(5)
        
        # Print stats every 10 seconds
        if time.time() - last_stats_time >= 10:
            # Get pricing stats
            if hasattr(bot, 'price_measurer'):
                stats = bot.price_measurer.get_stats()
                
                print(f"\n[{int(time.time() - start_time)}s] Cache Statistics:")
                print(f"  Book updates: {stats.get('book_updates', 0)}")
                print(f"  Trade updates: {stats.get('trade_updates', 0)}")
                print(f"  Max cache usage: {stats.get('max_cache_usage', 0)}")
                print(f"  Cache hit rate: {stats.get('hit_rate', 0):.2%}")
                
                # Show cache sizes per symbol
                cache_sizes = stats.get('cache_sizes', {})
                for symbol, sizes in cache_sizes.items():
                    print(f"  {symbol}: book={sizes.get('book', 0)}, trade={sizes.get('trade', 0)}")
                
                # Estimate memory usage
                max_usage = stats.get('max_cache_usage', 0)
                memory_mb = (max_usage * 100) / (1024 * 1024)  # Rough estimate: 100 bytes per entry
                print(f"  Estimated memory: ~{memory_mb:.1f} MB")
            
            last_stats_time = time.time()
    
    # Stop bot
    await bot.stop()
    
    print("\n" + "=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)
    
    # Final statistics
    if hasattr(bot, 'price_measurer'):
        stats = bot.price_measurer.get_stats()
        total_attempts = stats.get('cache_hits', 0) + stats.get('cache_misses', 0)
        
        print("\nFinal Statistics:")
        print(f"  Total book updates: {stats.get('book_updates', 0)}")
        print(f"  Total trade updates: {stats.get('trade_updates', 0)}")
        print(f"  Maximum cache usage: {stats.get('max_cache_usage', 0)}")
        
        if total_attempts > 0:
            print(f"  Cache hit rate: {stats.get('hit_rate', 0):.2%}")
            print(f"  Total measurements: {total_attempts}")
            print(f"  Successful: {stats.get('cache_hits', 0)}")
            print(f"  Failed: {stats.get('cache_misses', 0)}")
        
        # Memory estimate
        max_usage = stats.get('max_cache_usage', 0)
        memory_mb = (max_usage * 100) / (1024 * 1024)
        print(f"\nMemory Usage:")
        print(f"  Estimated: ~{memory_mb:.1f} MB")
        print(f"  Cache can hold: ~{max_usage/1000:.1f} seconds of data")

if __name__ == "__main__":
    print("Starting Large Cache Test...")
    print("This will verify 20-second price observation capability")
    
    try:
        asyncio.run(run_test())
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()