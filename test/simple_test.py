#!/usr/bin/env python
"""Simple WebSocket test to verify message reception"""

import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


import asyncio
import json
import websockets

async def test_websocket():
    """Test WebSocket connection and message reception"""
    
    print("Connecting to Binance WebSocket...")
    
    # Connect to both aggTrade and bookTicker streams
    url = "wss://fstream.binance.com/stream?streams=btcusdt@aggTrade/btcusdt@bookTicker"
    
    async with websockets.connect(url) as ws:
        print("Connected! Receiving messages for 10 seconds...")
        
        agg_count = 0
        book_count = 0
        start_time = asyncio.get_event_loop().time()
        
        while asyncio.get_event_loop().time() - start_time < 10:
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=1.0)
                data = json.loads(message)
                
                if 'stream' in data:
                    stream_type = data['stream']
                    if 'aggTrade' in stream_type:
                        agg_count += 1
                        if agg_count == 1:  # Show first aggTrade
                            print(f"\nFirst aggTrade message:")
                            print(f"  Price: {data['data']['p']}")
                            print(f"  Quantity: {data['data']['q']}")
                    elif 'bookTicker' in stream_type:
                        book_count += 1
                        
            except asyncio.TimeoutError:
                continue
                
        print(f"\nResults:")
        print(f"  aggTrade messages: {agg_count}")
        print(f"  bookTicker messages: {book_count}")
        print(f"  Total messages: {agg_count + book_count}")
        
        if agg_count > 0 and book_count > 0:
            print("\n[SUCCESS] Both streams are working!")
        else:
            print("\n[WARNING] Some streams may not be working")
            
if __name__ == '__main__':
    asyncio.run(test_websocket())