#!/usr/bin/env python
"""Test Binance API connectivity"""

import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


import asyncio
import aiohttp
import json

async def test_api():
    """Test Binance REST API"""
    
    print("Testing Binance API connectivity...")
    
    # Test server time endpoint
    url = "https://fapi.binance.com/fapi/v1/time"
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=5) as response:
                if response.status == 200:
                    data = await response.json()
                    print(f"[SUCCESS] API connection successful!")
                    print(f"Server time: {data['serverTime']}")
                    return True
                else:
                    print(f"[ERROR] API returned status: {response.status}")
                    return False
                    
    except asyncio.TimeoutError:
        print("[ERROR] Connection timeout - check your internet connection")
        return False
    except Exception as e:
        print(f"[ERROR] Error: {e}")
        return False

if __name__ == '__main__':
    result = asyncio.run(test_api())
    
    if result:
        print("\n[SUCCESS] Binance API is accessible")
        print("Note: WebSocket may still require additional configuration")
    else:
        print("\n[ERROR] Cannot connect to Binance API")
        print("Please check:")
        print("1. Internet connection")
        print("2. Firewall/antivirus settings")
        print("3. VPN or proxy configuration")