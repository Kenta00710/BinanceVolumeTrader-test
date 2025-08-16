#!/usr/bin/env python
"""Diagnose WebSocket stream issues - check if bookTicker is working"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import json
import websockets
import time
from collections import defaultdict

async def diagnose_streams():
    """Check both aggTrade and bookTicker streams"""
    
    print("Diagnosing WebSocket streams...")
    print("-" * 50)
    
    # Track message counts
    message_counts = defaultdict(int)
    message_samples = {}
    
    # Test both streams
    streams = [
        ("aggTrade", "wss://fstream.binance.com/ws/btcusdt@aggTrade"),
        ("bookTicker", "wss://fstream.binance.com/ws/btcusdt@bookTicker")
    ]
    
    async def test_stream(stream_name, url):
        """Test a single stream"""
        print(f"\nTesting {stream_name} stream...")
        
        try:
            async with websockets.connect(url) as ws:
                print(f"✓ Connected to {stream_name}")
                
                start_time = time.time()
                
                # Collect messages for 5 seconds
                while time.time() - start_time < 5:
                    try:
                        message = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        data = json.loads(message)
                        
                        message_counts[stream_name] += 1
                        
                        # Store first sample
                        if stream_name not in message_samples:
                            message_samples[stream_name] = data
                            
                    except asyncio.TimeoutError:
                        continue
                    except Exception as e:
                        print(f"✗ Error in {stream_name}: {e}")
                        break
                        
        except Exception as e:
            print(f"✗ Failed to connect to {stream_name}: {e}")
            return
    
    # Test streams in parallel
    tasks = [test_stream(name, url) for name, url in streams]
    await asyncio.gather(*tasks)
    
    # Print results
    print("\n" + "=" * 50)
    print("RESULTS:")
    print("=" * 50)
    
    for stream_name in ["aggTrade", "bookTicker"]:
        count = message_counts.get(stream_name, 0)
        rate = count / 5.0 if count > 0 else 0
        
        print(f"\n{stream_name}:")
        print(f"  Messages received: {count}")
        print(f"  Rate: {rate:.1f} msg/sec")
        
        if stream_name in message_samples:
            sample = message_samples[stream_name]
            print(f"  Sample data keys: {list(sample.keys())}")
            
            # Check specific fields
            if stream_name == "aggTrade":
                print(f"    - Price: {sample.get('p', 'N/A')}")
                print(f"    - Quantity: {sample.get('q', 'N/A')}")
                print(f"    - Trade time: {sample.get('T', 'N/A')}")
            elif stream_name == "bookTicker":
                print(f"    - Bid: {sample.get('b', 'N/A')}")
                print(f"    - Ask: {sample.get('a', 'N/A')}")
                print(f"    - Update ID: {sample.get('u', 'N/A')}")
        else:
            print(f"  ✗ No messages received!")
    
    # Diagnosis
    print("\n" + "=" * 50)
    print("DIAGNOSIS:")
    print("=" * 50)
    
    if message_counts['bookTicker'] == 0:
        print("✗ CRITICAL: bookTicker stream not receiving data!")
        print("  This explains why price measurements are failing.")
    elif message_counts['bookTicker'] < message_counts['aggTrade']:
        print("⚠ WARNING: bookTicker receiving fewer messages than aggTrade")
        print(f"  Ratio: {message_counts['bookTicker']}/{message_counts['aggTrade']}")
    else:
        print("✓ Both streams are receiving data normally")
    
    # Check message rates
    if message_counts['bookTicker'] > 0 and message_counts['bookTicker'] < 10:
        print("⚠ WARNING: bookTicker rate is very low (< 2 msg/sec)")
        print("  This may cause price measurement failures")
    
    return message_counts

async def test_combined_stream():
    """Test combined stream (how the bot actually connects)"""
    
    print("\n" + "=" * 50)
    print("Testing COMBINED stream (as bot uses it)...")
    print("=" * 50)
    
    # Combined stream URL
    url = "wss://fstream.binance.com/stream?streams=btcusdt@aggTrade/btcusdt@bookTicker"
    
    message_types = defaultdict(int)
    
    try:
        async with websockets.connect(url) as ws:
            print("✓ Connected to combined stream")
            
            start_time = time.time()
            
            while time.time() - start_time < 5:
                try:
                    message = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    data = json.loads(message)
                    
                    # Combined stream wraps data
                    if 'stream' in data and 'data' in data:
                        stream_name = data['stream']
                        if 'aggTrade' in stream_name:
                            message_types['aggTrade'] += 1
                        elif 'bookTicker' in stream_name:
                            message_types['bookTicker'] += 1
                        else:
                            message_types['unknown'] += 1
                            
                except asyncio.TimeoutError:
                    continue
                    
    except Exception as e:
        print(f"✗ Failed to connect: {e}")
        return
    
    print(f"\nResults (5 seconds):")
    print(f"  aggTrade messages: {message_types['aggTrade']}")
    print(f"  bookTicker messages: {message_types['bookTicker']}")
    
    if message_types['bookTicker'] == 0:
        print("\n✗ CRITICAL: No bookTicker messages in combined stream!")
    elif message_types['bookTicker'] < message_types['aggTrade'] / 2:
        print("\n⚠ WARNING: bookTicker messages significantly fewer than aggTrade")

async def main():
    """Run all diagnostics"""
    
    print("=" * 60)
    print("BINANCE WEBSOCKET DIAGNOSTIC TOOL")
    print("=" * 60)
    
    # Test individual streams
    counts = await diagnose_streams()
    
    # Test combined stream
    await test_combined_stream()
    
    # Final recommendations
    print("\n" + "=" * 60)
    print("RECOMMENDATIONS:")
    print("=" * 60)
    
    if counts.get('bookTicker', 0) == 0:
        print("1. Check if bookTicker stream URL is correct")
        print("2. Verify Binance API status")
        print("3. Check firewall/network settings")
    elif counts.get('bookTicker', 0) < 50:
        print("1. bookTicker updates are infrequent")
        print("2. Consider using 'last_trade' price type instead")
        print("3. Increase align_tolerance_ms to 100-200ms")
    else:
        print("✓ Streams appear to be working correctly")
        print("  If price measurement still fails, check:")
        print("  1. Message processing in main.py")
        print("  2. Cache management in pricing.py")
        print("  3. Time synchronization issues")

if __name__ == '__main__':
    asyncio.run(main())