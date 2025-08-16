#!/usr/bin/env python
"""Basic synchronous WebSocket test"""

import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


import websocket
import json
import threading
import time

def on_message(ws, message):
    """Handle incoming message"""
    try:
        data = json.loads(message)
        if 'stream' in data:
            stream = data['stream']
            if 'aggTrade' in stream:
                trade = data['data']
                print(f"aggTrade: price={trade['p']}, qty={trade['q']}")
            elif 'bookTicker' in stream:
                book = data['data']
                print(f"bookTicker: bid={book['b']}, ask={book['a']}")
    except Exception as e:
        print(f"Error parsing message: {e}")

def on_error(ws, error):
    """Handle error"""
    print(f"Error: {error}")

def on_close(ws, close_status_code, close_msg):
    """Handle connection close"""
    print(f"Connection closed: {close_status_code} - {close_msg}")

def on_open(ws):
    """Handle connection open"""
    print("WebSocket opened successfully!")
    
    # Close after 5 seconds
    def close_after_delay():
        time.sleep(5)
        ws.close()
        print("Closing connection after 5 seconds")
    
    thread = threading.Thread(target=close_after_delay)
    thread.daemon = True
    thread.start()

if __name__ == "__main__":
    print("Testing Binance WebSocket with websocket-client library...")
    
    # Install websocket-client if needed
    try:
        import websocket
    except ImportError:
        print("Installing websocket-client...")
        import subprocess
        subprocess.check_call(["pip", "install", "websocket-client"])
        import websocket
    
    # Test URL
    url = "wss://fstream.binance.com/stream?streams=btcusdt@aggTrade/btcusdt@bookTicker"
    
    print(f"Connecting to: {url}")
    
    # Create WebSocket
    ws = websocket.WebSocketApp(url,
                                on_open=on_open,
                                on_message=on_message,
                                on_error=on_error,
                                on_close=on_close)
    
    # Run WebSocket
    ws.run_forever()