#!/usr/bin/env python3
"""Test actual cache capacity"""

import sys
import os
from collections import deque

# Test deque maxlen behavior
test_deque = deque(maxlen=50000)

# Add 60000 items
for i in range(60000):
    test_deque.append(i)

print(f"Deque maxlen: {test_deque.maxlen}")
print(f"Actual size after adding 60000 items: {len(test_deque)}")
print(f"First item: {test_deque[0]}")
print(f"Last item: {test_deque[-1]}")

# Calculate data retention
updates_per_second = 20  # Approximate for book ticker
seconds_retained = 50000 / updates_per_second

print(f"\nWith {updates_per_second} updates/sec:")
print(f"50000 entries can hold {seconds_retained:.1f} seconds of data")
print(f"This should be sufficient for 20-second observation")

# Check memory usage
item_size = 100  # bytes per item (approximate)
memory_mb = (50000 * item_size) / (1024 * 1024)
print(f"\nEstimated memory usage: {memory_mb:.1f} MB")