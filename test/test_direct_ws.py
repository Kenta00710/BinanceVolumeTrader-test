#!/usr/bin/env python
"""Direct WebSocket test with proper URL format"""

import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


import asyncio
import json
import websockets

async def test_websocket():
    """Test WebSocket connection with correct URL format"""
    
    print("Testing Binance WebSocket connection...")
    
    # Use the correct WebSocket endpoint format
    # For multiple streams, use /stream with query parameter
    url = "wss://fstream.binance.com/stream?streams=btcusdt@aggTrade/btcusdt@bookTicker"
    
    print(f"Connecting to: {url}")
    
    try:
        async with websockets.connect(url) as ws:
            print("Connected successfully!")
            
            agg_count = 0
            book_count = 0
            
            # Receive messages for 5 seconds
            for i in range(50):  # Try to get 50 messages
                try:
                    message = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    data = json.loads(message)
                    
                    if 'stream' in data and 'data' in data:
                        stream_name = data['stream']
                        
                        if 'aggTrade' in stream_name:
                            agg_count += 1
                            if agg_count == 1:
                                trade_data = data['data']
                                print(f"\nFirst aggTrade received:")
                                print(f"  Symbol: {trade_data.get('s')}")
                                print(f"  Price: {trade_data.get('p')}")
                                print(f"  Quantity: {trade_data.get('q')}")
                                
                        elif 'bookTicker' in stream_name:
                            book_count += 1
                            if book_count == 1:
                                book_data = data['data']
                                print(f"\nFirst bookTicker received:")
                                print(f"  Bid: {book_data.get('b')}")
                                print(f"  Ask: {book_data.get('a')}")
                                
                    if agg_count > 0 and book_count > 0 and i > 10:
                        break
                        
                except asyncio.TimeoutError:
                    print(".", end="", flush=True)
                    continue
                    
            print(f"\n\nResults:")
            print(f"  aggTrade messages: {agg_count}")
            print(f"  bookTicker messages: {book_count}")
            
            return agg_count > 0 or book_count > 0
            
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return False

async def test_single_stream():
    """Test with single stream first"""
    
    print("\nTesting single stream connection...")
    
    # Try single stream endpoint
    url = "wss://fstream.binance.com/ws/btcusdt@aggTrade"
    
    print(f"Connecting to: {url}")
    
    try:
        async with websockets.connect(url) as ws:
            print("Connected to single stream!")
            
            # Get one message
            message = await asyncio.wait_for(ws.recv(), timeout=5.0)
            data = json.loads(message)
            
            print(f"Received aggTrade:")
            print(f"  Symbol: {data.get('s')}")
            print(f"  Price: {data.get('p')}")
            print(f"  Quantity: {data.get('q')}")
            
            return True
            
    except Exception as e:
        print(f"Single stream error: {e}")
        return False

if __name__ == '__main__':
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    # Test single stream first
    single_result = loop.run_until_complete(test_single_stream())
    
    if single_result:
        print("\n" + "="*50)
        # Test multiple streams
        multi_result = loop.run_until_complete(test_websocket())
        
        if multi_result:
            print("\n[SUCCESS] WebSocket connections are working!")
        else:
            print("\n[ERROR] Multi-stream connection failed")
    else:
        print("\n[ERROR] Cannot connect to Binance WebSocket")