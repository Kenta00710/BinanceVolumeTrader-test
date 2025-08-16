#!/usr/bin/env python3
"""Test optimized bot with improved trigger logic"""

import sys
import os
import time
import asyncio
import signal
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.main import main
from src.config.loader import load_config
from src.utils.logger import get_logger

logger = get_logger(__name__)

# Create output directory
output_dir = Path("data/test_optimized")
output_dir.mkdir(parents=True, exist_ok=True)

async def run_test():
    """Run optimized bot test"""
    
    print("=" * 60)
    print("OPTIMIZED BOT TEST")
    print("=" * 60)
    print("\nConfiguration:")
    print("- Epsilon: 0.001 (prevents extreme ratios)")
    print("- Min qty: 0.5 BTC")
    print("- Min notional: $50,000")
    print("- Skew ratio: 2.0")
    print("- Target latency: <100ms")
    print("\nStarting bot...")
    print("-" * 60)
    
    # Load optimized config
    config_path = "config/config_test_optimized.yaml"
    
    # Run bot for 60 seconds
    start_time = time.time()
    timeout = 60  # Run for 1 minute
    
    try:
        # Run with timeout
        await asyncio.wait_for(
            main(config_path),
            timeout=timeout
        )
    except asyncio.TimeoutError:
        print(f"\nTest completed after {timeout} seconds")
    except KeyboardInterrupt:
        print("\nTest interrupted by user")
    except Exception as e:
        print(f"\nError during test: {e}")
    finally:
        elapsed = time.time() - start_time
        print(f"\nTotal run time: {elapsed:.1f} seconds")
        
        # Check for output files
        csv_files = list(output_dir.glob("*.csv"))
        if csv_files:
            print(f"Generated {len(csv_files)} CSV file(s)")
            for csv_file in csv_files[:3]:  # Show first 3
                print(f"  - {csv_file.name}")
        else:
            print("No CSV files generated (no triggers detected)")

def signal_handler(signum, frame):
    """Handle shutdown signal"""
    print("\nShutdown signal received...")
    sys.exit(0)

if __name__ == "__main__":
    # Set up signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    print("Starting optimized bot test...")
    print("Press Ctrl+C to stop\n")
    
    try:
        asyncio.run(run_test())
    except KeyboardInterrupt:
        print("\nTest stopped by user")
    except Exception as e:
        print(f"\nTest failed: {e}")
        import traceback
        traceback.print_exc()