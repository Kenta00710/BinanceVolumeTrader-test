#!/usr/bin/env python
"""Run bot with debug logging"""

import sys
import os
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

if __name__ == '__main__':
    # Run with debug logging
    os.system('python src/main.py --log-level DEBUG')