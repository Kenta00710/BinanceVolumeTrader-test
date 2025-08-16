#!/usr/bin/env python
"""Test runner with debug output"""

import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


import asyncio
import sys
from src.main import TradingBot
from src.config import ConfigLoader, ConfigValidator
from src.utils import setup_logging
import structlog

async def test_run():
    """Run the bot with debug output"""
    
    # Setup logging with DEBUG level
    setup_logging("DEBUG", "console")
    logger = structlog.get_logger(__name__)
    
    # Load configuration
    config_loader = ConfigLoader("config/config.yaml")
    config_data = config_loader.load()
    
    # Use dry-run mode
    config_data['storage']['output_dir'] = '/tmp/binance_bot_test'
    
    # Enable only one symbol for testing
    config_data['symbols']['enabled'] = ['BTCUSDT']
    
    # Reduce volume thresholds for testing
    config_data['triggers']['volume_conditions']['BTCUSDT'] = {
        'min_qty': 0.1,  # Very low threshold for testing
        'min_notional_usd': 0
    }
    config_data['triggers']['skew_min_ratio'] = 1.5  # Lower ratio for testing
    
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
        logger.info("Bot started, running for 20 seconds...")
        
        # Check status periodically
        for i in range(4):
            await asyncio.sleep(5)
            
            # Get stats
            conn_status = bot.connection_manager.get_status()
            agg_stats = bot.window_aggregator.get_stats()
            trigger_stats = bot.trigger_detector.get_stats()
            
            logger.info(f"Status check {i+1}:",
                       connections=conn_status.get('clients', {}),
                       queue_size=conn_status.get('queue_size', 0),
                       windows_created=agg_stats.get('windows_created', 0),
                       trades_processed=agg_stats.get('trades_processed', 0),
                       triggers_detected=trigger_stats.get('triggers_detected', 0))
        
        logger.info("Test completed, stopping bot...")
        
    except Exception as e:
        logger.error("Error during test", error=str(e), exc_info=True)
        return 1
        
    finally:
        # Stop bot
        await bot.stop()
        
    # Final stats
    logger.info("Final statistics:",
               windows_completed=bot.window_aggregator.get_stats().get('windows_completed', 0),
               triggers_detected=bot.trigger_detector.get_stats().get('triggers_detected', 0))
    
    return 0

if __name__ == '__main__':
    try:
        exit_code = asyncio.run(test_run())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nTest interrupted by user")
        sys.exit(0)