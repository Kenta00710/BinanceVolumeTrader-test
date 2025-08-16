#!/usr/bin/env python
"""Test script for single symbol implementation"""

import asyncio
import sys
import os
# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.main import TradingBot
from src.config import ConfigLoader, ConfigValidator
from src.utils import setup_logging
import structlog

async def test_single_symbol():
    """Test bot with single symbol configuration"""
    
    # Setup logging
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    
    # Load configuration
    config_loader = ConfigLoader("config/config.yaml")
    config_data = config_loader.load()
    
    # Ensure single symbol configuration
    config_data['symbol'] = 'BTCUSDT'
    config_data['storage']['output_dir'] = './data/test_single'
    
    # Lower thresholds for testing
    config_data['triggers']['min_qty'] = 0.1  # Low threshold for testing
    config_data['triggers']['min_notional_usd'] = 0
    config_data['triggers']['skew_min_ratio'] = 2.0
    
    # Validate configuration
    validator = ConfigValidator()
    if not validator.validate(config_data):
        logger.error("Configuration validation failed")
        for error in validator.get_errors():
            logger.error("Config error", error=error)
        return 1
        
    # Create bot
    bot = TradingBot(config_data)
    
    try:
        # Start bot
        await bot.start()
        logger.info("Bot started, monitoring BTCUSDT for 30 seconds...")
        
        # Monitor for 30 seconds with status updates
        for i in range(6):  # 6 x 5 seconds = 30 seconds
            await asyncio.sleep(5)
            
            # Get statistics
            conn_status = bot.connection_manager.get_status()
            agg_stats = bot.window_aggregator.get_stats()
            trigger_stats = bot.trigger_detector.get_stats()
            recorder_stats = bot.data_recorder.get_stats()
            handler_stats = bot.message_handler.get_stats()
            
            # Show connection details
            clients = conn_status.get('clients', {})
            connected_clients = sum(1 for c in clients.values() if c.get('connected'))
            
            logger.info(f"Status {i+1}/6:",
                       connected=f"{connected_clients}/{len(clients)}",
                       messages=handler_stats.get('messages_received', 0),
                       trades=agg_stats.get('trades_processed', 0),
                       windows=agg_stats.get('windows_completed', 0),
                       triggers=trigger_stats.get('triggers_detected', 0),
                       records=recorder_stats.get('records_written', 0))
        
        logger.info("Test completed successfully")
        
    except Exception as e:
        logger.error("Error during test", error=str(e), exc_info=True)
        return 1
        
    finally:
        # Stop bot
        await bot.stop()
        
        # Final summary
        logger.info("=== Final Summary ===")
        logger.info(f"Symbol: BTCUSDT")
        logger.info(f"Messages received: {bot.message_handler.get_stats().get('messages_received', 0)}")
        logger.info(f"Trades processed: {bot.window_aggregator.get_stats().get('trades_processed', 0)}")
        logger.info(f"Windows completed: {bot.window_aggregator.get_stats().get('windows_completed', 0)}")
        logger.info(f"Triggers detected: {bot.trigger_detector.get_stats().get('triggers_detected', 0)}")
        logger.info(f"Records written: {bot.data_recorder.get_stats().get('records_written', 0)}")
        
    return 0

if __name__ == '__main__':
    try:
        exit_code = asyncio.run(test_single_symbol())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nTest interrupted by user")
        sys.exit(0)