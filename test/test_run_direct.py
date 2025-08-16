#!/usr/bin/env python
"""Direct test to identify the error"""

import sys
import os
import traceback
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

try:
    print("Step 1: Importing modules...")
    from src.main import TradingBot
    from src.config.loader import ConfigLoader
    from src.config.validator import ConfigValidator
    from src.utils.logger import setup_logging
    import structlog
    print("  OK: All imports successful")
    
    print("\nStep 2: Setting up logging...")
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    print("  OK: Logging setup complete")
    
    print("\nStep 3: Loading configuration...")
    config_path = "config/config.yaml"
    config_loader = ConfigLoader(config_path)
    config = config_loader.load()
    print("  OK: Config loaded")
    
    print("\nStep 4: Validating configuration...")
    validator = ConfigValidator()
    if not validator.validate(config):
        print("  ERROR: Config validation failed:")
        for error in validator.get_errors():
            print(f"    - {error}")
        sys.exit(1)
    print("  OK: Config validated")
    
    print("\nStep 5: Creating bot instance...")
    bot = TradingBot(config)
    print("  OK: Bot created")
    
    print("\nStep 6: Starting bot (async)...")
    import asyncio
    
    async def start_bot():
        await bot.start()
        print("  OK: Bot started successfully!")
        # Run for 5 seconds
        await asyncio.sleep(5)
        await bot.stop()
        print("  OK: Bot stopped")
    
    asyncio.run(start_bot())
    
    print("\nAll steps completed successfully!")
    
except Exception as e:
    print(f"\n❌ Error at current step: {e}")
    print("\nFull traceback:")
    traceback.print_exc()
    
    # Try to identify the specific issue
    error_str = str(e)
    if "asyncio" in error_str.lower():
        print("\n💡 This appears to be an asyncio-related issue")
    elif "import" in error_str.lower():
        print("\n💡 This appears to be an import issue")
    elif "config" in error_str.lower():
        print("\n💡 This appears to be a configuration issue")