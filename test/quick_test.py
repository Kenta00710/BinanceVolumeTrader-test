#!/usr/bin/env python
"""Quick test to check WebSocket connection and data reception"""

import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


import asyncio
import json
import websockets
import time

async def test_binance_connection():
    """Test basic connection to Binance WebSocket"""
    
    print("Testing Binance WebSocket connection...")
    
    # Simple test with one stream
    url = "wss://fstream.binance.com/ws/btcusdt@aggTrade"
    
    try:
        async with websockets.connect(url) as ws:
            print(f"Connected to {url}")
            print("Waiting for messages (10 seconds)...")
            
            start_time = time.time()
            message_count = 0
            
            while time.time() - start_time < 10:
                try:
                    message = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    data = json.loads(message)
                    message_count += 1
                    
                    if message_count <= 3:  # Show first 3 messages
                        print(f"\nMessage {message_count}:")
                        print(f"  Symbol: {data.get('s')}")
                        print(f"  Price: {data.get('p')}")
                        print(f"  Quantity: {data.get('q')}")
                        print(f"  Trade time: {data.get('T')}")
                        print(f"  Is buyer maker: {data.get('m')}")
                        
                except asyncio.TimeoutError:
                    continue
                    
            print(f"\n✅ Test successful! Received {message_count} messages in 10 seconds")
            
    except Exception as e:
        print(f"❌ Error: {e}")
        return False
        
    return True

if __name__ == '__main__':
    result = asyncio.run(test_binance_connection())
    if result:
        print("\n✅ Connection test passed!")
        print("The bot should be able to receive data from Binance.")
    else:
        print("\n❌ Connection test failed!")
        print("Please check your internet connection and firewall settings.")