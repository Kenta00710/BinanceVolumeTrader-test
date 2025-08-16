#!/usr/bin/env python
"""Fix time offset by calculating and storing the offset value"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import time
import aiohttp
import json
import statistics

async def calculate_precise_offset():
    """Calculate precise time offset with multiple measurements"""
    
    print("=" * 60)
    print("CALCULATING PRECISE TIME OFFSET")
    print("=" * 60)
    
    offsets = []
    
    # Make multiple measurements for accuracy
    async with aiohttp.ClientSession() as session:
        for i in range(10):
            print(f"\nMeasurement {i+1}/10...")
            
            # Measure with minimal delay
            local_before = time.time() * 1000
            
            url = "https://fapi.binance.com/fapi/v1/time"
            async with session.get(url) as response:
                data = await response.json()
                
            local_after = time.time() * 1000
            server_time = data['serverTime']
            
            # Calculate offset (assuming symmetric network delay)
            round_trip = local_after - local_before
            local_mid = (local_before + local_after) / 2
            offset = server_time - local_mid
            
            offsets.append(offset)
            
            print(f"  Server time:  {server_time}")
            print(f"  Local mid:    {local_mid:.0f}")
            print(f"  Round trip:   {round_trip:.0f}ms")
            print(f"  Offset:       {offset:+.0f}ms")
            
            # Small delay between measurements
            await asyncio.sleep(0.1)
    
    # Calculate statistics
    mean_offset = statistics.mean(offsets)
    median_offset = statistics.median(offsets)
    stdev_offset = statistics.stdev(offsets) if len(offsets) > 1 else 0
    
    print("\n" + "=" * 60)
    print("RESULTS:")
    print("=" * 60)
    print(f"Mean offset:   {mean_offset:+.1f}ms")
    print(f"Median offset: {median_offset:+.1f}ms")
    print(f"Std deviation: {stdev_offset:.1f}ms")
    print(f"Min offset:    {min(offsets):+.1f}ms")
    print(f"Max offset:    {max(offsets):+.1f}ms")
    
    # Recommendation
    recommended_offset = median_offset
    
    print("\n" + "=" * 60)
    print("RECOMMENDATION:")
    print("=" * 60)
    print(f"Use offset value: {recommended_offset:+.0f}ms")
    
    # Create offset configuration
    offset_config = {
        "time_offset_ms": int(recommended_offset),
        "calculated_at": time.time(),
        "measurements": len(offsets),
        "mean": mean_offset,
        "median": median_offset,
        "stdev": stdev_offset
    }
    
    # Save to file
    config_file = "config/time_offset.json"
    with open(config_file, 'w') as f:
        json.dump(offset_config, f, indent=2)
    
    print(f"\nOffset configuration saved to: {config_file}")
    
    # Show how to use it
    print("\n" + "=" * 60)
    print("HOW TO USE:")
    print("=" * 60)
    print("1. The system can now compensate for this offset")
    print("2. When recording timestamps, add this offset")
    print("3. When searching for past prices, subtract this offset")
    print("\nExample code modification:")
    print("```python")
    print("# In pricing.py")
    print("def get_adjusted_time(self):")
    print(f"    return int(time.time() * 1000) + {int(recommended_offset)}")
    print("```")
    
    return recommended_offset

async def test_with_offset(offset_ms):
    """Test price measurement with offset compensation"""
    
    print("\n" + "=" * 60)
    print("TESTING WITH OFFSET COMPENSATION")
    print("=" * 60)
    
    # Simulate trigger with offset compensation
    local_time = int(time.time() * 1000)
    adjusted_time = local_time + offset_ms
    
    print(f"\nLocal time:    {local_time}")
    print(f"Adjusted time: {adjusted_time} (offset: {offset_ms:+.0f}ms)")
    
    # Simulate processing delay
    await asyncio.sleep(0.5)
    
    # Check horizons with compensation
    current_local = int(time.time() * 1000)
    current_adjusted = current_local + offset_ms
    
    print(f"\nAfter 500ms processing:")
    print(f"Current local:    {current_local}")
    print(f"Current adjusted: {current_adjusted}")
    
    print("\nPrice measurement windows (with compensation):")
    
    trigger_time = adjusted_time
    for horizon in [50, 100, 250, 500]:
        target_time = trigger_time + horizon
        
        # For searching in cache, we need server time
        # But our cache has server timestamps
        # So we compare server time to server time
        
        if target_time > current_adjusted:
            wait_needed = target_time - current_adjusted
            print(f"  {horizon:3d}ms: Need to wait {wait_needed}ms")
        else:
            past_by = current_adjusted - target_time
            if past_by < 100:  # Within cache window
                print(f"  {horizon:3d}ms: [OK] Can retrieve from cache (past by {past_by}ms)")
            else:
                print(f"  {horizon:3d}ms: [WARN] Might be in cache (past by {past_by}ms)")

if __name__ == '__main__':
    print("Calculating precise time offset...\n")
    offset = asyncio.run(calculate_precise_offset())
    asyncio.run(test_with_offset(offset))