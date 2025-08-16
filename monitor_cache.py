#!/usr/bin/env python3
"""Monitor cache status in real-time"""

import time
import requests
import json

def get_metrics():
    """Get metrics from Prometheus endpoint"""
    try:
        response = requests.get('http://localhost:9108/metrics', timeout=1)
        return response.text
    except:
        return None

def main():
    print("=" * 60)
    print("CACHE MONITORING")
    print("=" * 60)
    print("\nMonitoring cache growth...")
    print("Press Ctrl+C to stop\n")
    
    last_cache_size = 0
    start_time = time.time()
    
    while True:
        try:
            metrics = get_metrics()
            if metrics:
                # Parse cache size from metrics
                for line in metrics.split('\n'):
                    if 'cache_size' in line or 'book_updates' in line:
                        parts = line.split()
                        if len(parts) >= 2:
                            try:
                                value = int(float(parts[-1]))
                                if 'cache_size' in line:
                                    cache_size = value
                                    if cache_size != last_cache_size:
                                        elapsed = int(time.time() - start_time)
                                        capacity_pct = (cache_size / 50000) * 100
                                        est_seconds = cache_size / 20  # Estimate based on ~20 updates/sec
                                        
                                        print(f"[{elapsed:3d}s] Cache: {cache_size:6d}/50000 "
                                              f"({capacity_pct:5.1f}%) - "
                                              f"Can observe ~{est_seconds:.1f} seconds")
                                        
                                        last_cache_size = cache_size
                                        
                                        # Check if we can observe 20 seconds
                                        if est_seconds >= 20:
                                            print("\n✓ Cache can now observe 20+ seconds!")
                                            print("  5s, 10s, and 20s measurements should work")
                            except:
                                pass
            
            time.sleep(2)
            
        except KeyboardInterrupt:
            print("\nMonitoring stopped")
            break
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(2)

if __name__ == "__main__":
    main()