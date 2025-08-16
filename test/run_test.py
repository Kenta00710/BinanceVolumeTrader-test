#!/usr/bin/env python3
"""Simple test runner for optimized bot"""

import sys
import os
import subprocess
import time
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def run_test():
    """Run the optimized bot test"""
    
    print("=" * 60)
    print("RUNNING OPTIMIZED BOT TEST")
    print("=" * 60)
    print("\nOptimizations applied:")
    print("1. Epsilon value: 0.001 (prevents extreme ratios)")
    print("2. Improved processing latency")
    print("3. Optimized aggregation and trigger detection")
    print("\nTest configuration:")
    print("- Min quantity: 0.5 BTC")
    print("- Min notional: $50,000 USD") 
    print("- Skew ratio: 2.0")
    print("\nStarting bot for 30 seconds...")
    print("-" * 60)
    
    # Create output directory
    output_dir = Path("data/test_optimized")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Run the bot with timeout
    start_time = time.time()
    
    try:
        # Run main.py with test config
        cmd = [
            sys.executable,
            "src/main.py",
            "--config", "config/config_test_optimized.yaml",
            "--log-level", "INFO"
        ]
        
        print(f"Running command: {' '.join(cmd)}")
        
        # Start the process
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )
        
        # Run for 30 seconds
        timeout = 30
        end_time = start_time + timeout
        
        while time.time() < end_time:
            # Check if process is still running
            if process.poll() is not None:
                print("\nBot exited unexpectedly")
                break
                
            # Read output if available
            try:
                line = process.stdout.readline()
                if line:
                    print(line.rstrip())
            except:
                pass
                
            time.sleep(0.1)
        
        # Stop the process
        if process.poll() is None:
            print("\nStopping bot...")
            process.terminate()
            time.sleep(2)
            if process.poll() is None:
                process.kill()
        
        elapsed = time.time() - start_time
        print(f"\nTest completed in {elapsed:.1f} seconds")
        
        # Check for output files
        csv_files = list(output_dir.glob("*.csv"))
        if csv_files:
            print(f"\nGenerated {len(csv_files)} CSV file(s):")
            for csv_file in csv_files:
                size_kb = csv_file.stat().st_size / 1024
                print(f"  - {csv_file.name} ({size_kb:.1f} KB)")
                
            # Analyze the latest file
            latest_file = max(csv_files, key=lambda f: f.stat().st_mtime)
            print(f"\nAnalyzing latest file: {latest_file.name}")
            
            import pandas as pd
            df = pd.read_csv(latest_file)
            print(f"  Triggers detected: {len(df)}")
            
            if len(df) > 0:
                print(f"  Skew ratio range: {df['skew_ratio'].min():.2f} - {df['skew_ratio'].max():.2f}")
                print(f"  Average skew ratio: {df['skew_ratio'].mean():.2f}")
                
                # Check for extreme values
                extreme_count = (df['skew_ratio'] > 100000).sum()
                if extreme_count > 0:
                    print(f"  WARNING: {extreme_count} extreme skew ratios detected (>100,000)")
                else:
                    print(f"  All skew ratios within reasonable range")
        else:
            print("\nNo CSV files generated (no triggers detected in test period)")
            
    except Exception as e:
        print(f"\nError during test: {e}")
        import traceback
        traceback.print_exc()
        
    print("\n" + "=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)

if __name__ == "__main__":
    run_test()