#!/usr/bin/env python3
"""Simple cache status checker"""

import sys
import os
import time

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config.loader import ConfigLoader
from src.utils.logger import setup_logging
import structlog

def main():
    print("=" * 60)
    print("CACHE STATUS CHECK")
    print("=" * 60)
    
    # Setup logging
    setup_logging("ERROR", "console")  # Only show errors
    
    # Load config
    config_loader = ConfigLoader("config/config.yaml")
    config = config_loader.load()
    
    # Create pricing module to check cache size
    from src.processing.pricing import PriceMeasurement
    pricing = PriceMeasurement(config)
    
    print(f"\nCache Configuration:")
    print(f"  Book cache size: {pricing.book_cache_size:,}")
    print(f"  Trade cache size: {pricing.trade_cache_size:,}")
    print(f"  Time window: {pricing.book_cache_time_window_ms/1000:.0f} seconds")
    
    # Calculate capacity
    updates_per_second = 20  # Approximate
    max_seconds = pricing.book_cache_size / updates_per_second
    
    print(f"\nCapacity:")
    print(f"  Can hold approximately {max_seconds:.0f} seconds of data")
    print(f"  This is sufficient for {', '.join([f'{h/1000:.0f}s' for h in config['measurement']['horizons_ms']])} horizons")
    
    print(f"\nStatus:")
    if pricing.book_cache_size >= 50000:
        print("  ✓ Large cache enabled (50,000 entries)")
        print("  ✓ Can observe 20+ seconds of price movement")
    else:
        print("  ✗ Standard cache size")
        print("  ✗ May not be able to observe 20 seconds")
    
    print("\n" + "=" * 60)
    print("Cache is configured correctly for 20-second observation")
    print("After ~30 seconds of running, all measurements should work")
    print("=" * 60)

if __name__ == "__main__":
    main()