#!/usr/bin/env python3
"""Direct test to see detailed errors"""

import sys
import os
import traceback

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def test_imports():
    """Test if imports work"""
    print("Testing imports...")
    try:
        from src.config.loader import ConfigLoader
        print("OK: ConfigLoader imported")
        
        from src.utils.logger import get_logger
        print("OK: Logger imported")
        
        from src.websocket.manager import ConnectionManager
        print("OK: ConnectionManager imported")
        
        from src.processing.aggregator import WindowAggregator
        print("OK: WindowAggregator imported")
        
        from src.processing.trigger import TriggerDetector
        print("OK: TriggerDetector imported")
        
        from src.processing.pricing import PriceCalculator
        print("OK: PriceCalculator imported")
        
        from src.processing.recorder import DataRecorder
        print("OK: DataRecorder imported")
        
        return True
    except Exception as e:
        print(f"ERROR: Import failed: {e}")
        traceback.print_exc()
        return False

def test_config():
    """Test config loading"""
    print("\nTesting config loading...")
    try:
        from src.config.loader import ConfigLoader
        
        # Try test config
        config_path = "config/config_test_optimized.yaml"
        if not os.path.exists(config_path):
            print(f"ERROR: Config file not found: {config_path}")
            # Try default config
            config_path = "config/config.yaml"
            print(f"  Trying default: {config_path}")
        
        loader = ConfigLoader(config_path)
        config = loader.load()
        print(f"OK: Config loaded from {config_path}")
        
        # Check required fields
        if 'processing' not in config:
            print("  Note: 'processing' section missing, using defaults")
            config['processing'] = {
                'aggregation': {
                    'window_ms': 100,
                    'late_allow_ms': 50
                }
            }
        
        return config
    except Exception as e:
        print(f"ERROR: Config loading failed: {e}")
        traceback.print_exc()
        return None

def test_bot_init():
    """Test bot initialization"""
    print("\nTesting bot initialization...")
    try:
        from src.main import BinanceVolumeBot
        from src.config.loader import ConfigLoader
        
        # Load config
        config_path = "config/config.yaml"  # Use default config
        loader = ConfigLoader(config_path)
        config = loader.load()
        
        # Add missing processing section if needed
        if 'processing' not in config:
            config['processing'] = {
                'aggregation': {
                    'window_ms': 100,
                    'late_allow_ms': 50
                }
            }
        
        # Create bot
        bot = BinanceVolumeBot(config)
        print("OK: Bot created successfully")
        
        return bot
    except Exception as e:
        print(f"ERROR: Bot initialization failed: {e}")
        traceback.print_exc()
        return None

def main():
    """Run all tests"""
    print("=" * 60)
    print("DIAGNOSTIC TEST")
    print("=" * 60)
    
    # Test imports
    if not test_imports():
        print("\nImport test failed. Check dependencies.")
        return 1
    
    # Test config
    config = test_config()
    if not config:
        print("\nConfig test failed. Check config file.")
        return 1
    
    # Test bot init
    bot = test_bot_init()
    if not bot:
        print("\nBot initialization failed.")
        return 1
    
    print("\n" + "=" * 60)
    print("All tests passed! Bot should be able to run.")
    print("=" * 60)
    
    print("\nTo run the bot, use:")
    print("  python src/main.py")
    print("\nOr for a short test:")
    print("  python test/test_single_symbol.py")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())