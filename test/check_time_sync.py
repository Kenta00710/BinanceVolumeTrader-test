#!/usr/bin/env python
"""Check time synchronization between local PC and Binance server"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import time
import aiohttp
import json
import websockets
from datetime import datetime

async def check_time_sync():
    """Check time synchronization with multiple methods"""
    
    print("=" * 60)
    print("TIME SYNCHRONIZATION CHECK")
    print("=" * 60)
    
    # 1. Local time
    local_time_ms = int(time.time() * 1000)
    local_dt = datetime.fromtimestamp(local_time_ms / 1000)
    print(f"\n1. LOCAL TIME:")
    print(f"   Timestamp: {local_time_ms}")
    print(f"   DateTime:  {local_dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} UTC")
    
    # 2. Binance REST API server time
    print(f"\n2. BINANCE REST API TIME:")
    try:
        async with aiohttp.ClientSession() as session:
            # Futures API
            url = "https://fapi.binance.com/fapi/v1/time"
            
            # Measure round trip time
            request_time = int(time.time() * 1000)
            async with session.get(url) as response:
                response_time = int(time.time() * 1000)
                data = await response.json()
                
            server_time = data['serverTime']
            round_trip = response_time - request_time
            
            # Estimate actual server time (compensate for network latency)
            estimated_server_time = server_time + (round_trip // 2)
            
            server_dt = datetime.fromtimestamp(server_time / 1000)
            print(f"   Server Time: {server_time}")
            print(f"   DateTime:    {server_dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} UTC")
            print(f"   Round Trip:  {round_trip}ms")
            
            # Calculate offset
            offset_raw = server_time - local_time_ms
            offset_adjusted = estimated_server_time - response_time
            
            print(f"\n   OFFSET (Server - Local):")
            print(f"   Raw:      {offset_raw:+d}ms")
            print(f"   Adjusted: {offset_adjusted:+d}ms (compensated for network latency)")
            
            # Analysis
            print(f"\n   ANALYSIS:")
            if abs(offset_adjusted) < 100:
                print(f"   [OK] Time sync is GOOD (offset < 100ms)")
            elif abs(offset_adjusted) < 500:
                print(f"   [WARN] Time sync is ACCEPTABLE (offset < 500ms)")
            else:
                print(f"   [ERROR] Time sync is BAD (offset > 500ms)")
                print(f"   This will cause price measurement failures!")
                
    except Exception as e:
        print(f"   [ERROR] Failed to get server time: {e}")
    
    # 3. WebSocket event times
    print(f"\n3. WEBSOCKET EVENT TIMES:")
    try:
        url = "wss://fstream.binance.com/ws/btcusdt@aggTrade"
        
        async with websockets.connect(url) as ws:
            print(f"   Connected to WebSocket")
            
            # Collect a few messages
            events = []
            for i in range(5):
                message = await asyncio.wait_for(ws.recv(), timeout=5.0)
                receive_time = int(time.time() * 1000)
                data = json.loads(message)
                
                event_time = data.get('E')  # Event time
                trade_time = data.get('T')  # Trade time
                
                events.append({
                    'event_time': event_time,
                    'trade_time': trade_time,
                    'receive_time': receive_time
                })
            
            # Analyze
            print(f"   Collected {len(events)} events")
            
            total_event_offset = 0
            total_trade_offset = 0
            
            for i, event in enumerate(events):
                event_offset = event['event_time'] - event['receive_time']
                trade_offset = event['trade_time'] - event['receive_time']
                
                total_event_offset += event_offset
                total_trade_offset += trade_offset
                
                print(f"\n   Event {i+1}:")
                print(f"     Event Time:   {event['event_time']}")
                print(f"     Trade Time:   {event['trade_time']}")
                print(f"     Receive Time: {event['receive_time']}")
                print(f"     Event Offset: {event_offset:+d}ms")
                print(f"     Trade Offset: {trade_offset:+d}ms")
            
            avg_event_offset = total_event_offset / len(events)
            avg_trade_offset = total_trade_offset / len(events)
            
            print(f"\n   AVERAGE OFFSETS:")
            print(f"   Event Time Offset: {avg_event_offset:+.1f}ms")
            print(f"   Trade Time Offset: {avg_trade_offset:+.1f}ms")
            
    except Exception as e:
        print(f"   [ERROR] WebSocket error: {e}")
    
    # 4. Impact on price measurement
    print(f"\n4. IMPACT ON PRICE MEASUREMENT:")
    print(f"   With 500ms processing delay + time offset:")
    
    if 'offset_adjusted' in locals():
        total_delay = 500 + abs(offset_adjusted)
        print(f"   Total delay: ~{total_delay}ms")
        
        print(f"\n   Price measurement windows:")
        for horizon in [50, 100, 250, 500]:
            if total_delay > horizon:
                print(f"   {horizon:3d}ms: [ERROR] WILL FAIL (target already passed)")
            else:
                print(f"   {horizon:3d}ms: [OK] Might work")
    
    # 5. Recommendations
    print(f"\n5. RECOMMENDATIONS:")
    
    if 'offset_adjusted' in locals() and abs(offset_adjusted) > 100:
        print(f"   1. Sync Windows time with NTP server:")
        print(f"      - Open Settings > Time & Language > Date & Time")
        print(f"      - Enable 'Set time automatically'")
        print(f"      - Click 'Sync now'")
        print(f"   2. Or run in PowerShell (as admin):")
        print(f"      w32tm /resync")
        print(f"   3. Consider using WSL2 with better time sync")
    else:
        print(f"   Time sync is acceptable.")
        print(f"   The price measurement issue is likely due to:")
        print(f"   - Processing delay (500ms)")
        print(f"   - Cache management issues")
        print(f"   - Waiting logic in pricing.py")

async def test_processing_flow():
    """Test the actual processing flow timing"""
    
    print(f"\n" + "=" * 60)
    print("PROCESSING FLOW TIMING TEST")
    print("=" * 60)
    
    # Simulate trigger detection
    trigger_time = int(time.time() * 1000)
    print(f"\nTrigger detected at: {trigger_time}")
    
    # Simulate processing delay
    await asyncio.sleep(0.5)  # 500ms delay
    
    current_time = int(time.time() * 1000)
    elapsed = current_time - trigger_time
    print(f"After processing delay: {current_time} (elapsed: {elapsed}ms)")
    
    # Check each horizon
    horizons = [50, 100, 250, 500]
    for horizon in horizons:
        target_time = trigger_time + horizon
        current = int(time.time() * 1000)
        
        if target_time > current:
            wait_needed = target_time - current
            print(f"\nHorizon {horizon}ms:")
            print(f"  Target time:  {target_time}")
            print(f"  Current time: {current}")
            print(f"  Status: FUTURE (need to wait {wait_needed}ms)")
        else:
            past_by = current - target_time
            print(f"\nHorizon {horizon}ms:")
            print(f"  Target time:  {target_time}")
            print(f"  Current time: {current}")
            print(f"  Status: PAST (by {past_by}ms) - WILL FAIL")

if __name__ == '__main__':
    print("Starting time synchronization check...\n")
    asyncio.run(check_time_sync())
    print("\n" + "=" * 60)
    asyncio.run(test_processing_flow())