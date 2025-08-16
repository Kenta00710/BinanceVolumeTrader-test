#!/usr/bin/env python
"""Test runner for the Binance Volume Trader Bot - runs for 30 seconds"""

import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


import asyncio
import sys
import signal
from src.main import TradingBot
from src.config import ConfigLoader, ConfigValidator
from src.utils import setup_logging
import structlog

async def test_run():
    """Run the bot for a limited time for testing"""
    
    # Setup logging
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    
    # Load configuration
    config_loader = ConfigLoader("config/config.yaml")
    config_data = config_loader.load()
    
    # Use dry-run mode for testing
    config_data['storage']['output_dir'] = '/tmp/binance_bot_test'
    
    # Validate configuration
    validator = ConfigValidator()
    if not validator.validate(config_data):
        logger.error("Configuration validation failed")
        return 1
        
    # Create bot
    bot = TradingBot(config_data)
    
    try:
        # Start bot
        await bot.start()
        logger.info("Bot started, running for 30 seconds...")
        
        # Run for 30 seconds
        await asyncio.sleep(30)
        
        logger.info("Test duration completed, stopping bot...")
        
    except Exception as e:
        logger.error("Error during test run", error=str(e))
        return 1
        
    finally:
        # Stop bot
        await bot.stop()
        
    logger.info("Test completed successfully")
    return 0

if __name__ == '__main__':
    try:
        exit_code = asyncio.run(test_run())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nTest interrupted by user")
        sys.exit(0)