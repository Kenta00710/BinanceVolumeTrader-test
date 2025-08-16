#!/usr/bin/env python
"""Full bot test with detailed logging"""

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

async def test_bot():
    """Test the full bot with detailed output"""
    
    # Setup logging
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    
    # Load configuration
    config_loader = ConfigLoader("config/config.yaml")
    config_data = config_loader.load()
    
    # Modify for testing
    config_data['storage']['output_dir'] = './data/test_records'
    config_data['symbols']['enabled'] = ['BTCUSDT']
    
    # Lower thresholds for testing
    config_data['triggers']['volume_conditions']['BTCUSDT'] = {
        'min_qty': 0.01,  # Very low for testing
        'min_notional_usd': 0
    }
    config_data['triggers']['skew_min_ratio'] = 1.2  # Lower ratio
    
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
        logger.info("Bot started successfully, monitoring for 60 seconds...")
        
        # Monitor for 60 seconds with periodic status updates
        for i in range(12):  # 12 x 5 seconds = 60 seconds
            await asyncio.sleep(5)
            
            # Get statistics
            conn_status = bot.connection_manager.get_status()
            agg_stats = bot.window_aggregator.get_stats()
            trigger_stats = bot.trigger_detector.get_stats()
            recorder_stats = bot.data_recorder.get_stats()
            handler_stats = bot.message_handler.get_stats()
            
            logger.info(f"Status update {i+1}/12:",
                       messages_received=handler_stats.get('messages_received', 0),
                       messages_processed=handler_stats.get('messages_processed', 0),
                       trades_processed=agg_stats.get('trades_processed', 0),
                       windows_completed=agg_stats.get('windows_completed', 0),
                       triggers_detected=trigger_stats.get('triggers_detected', 0),
                       records_written=recorder_stats.get('records_written', 0),
                       queue_size=conn_status.get('queue_size', 0))
            
            # Check if we're receiving data
            if i == 2 and handler_stats.get('messages_received', 0) == 0:
                logger.warning("No messages received after 10 seconds")
            
        logger.info("Test duration completed")
        
    except Exception as e:
        logger.error("Error during test", error=str(e), exc_info=True)
        return 1
        
    finally:
        # Stop bot
        await bot.stop()
        
        # Final statistics
        final_stats = {
            'messages_received': bot.message_handler.get_stats().get('messages_received', 0),
            'trades_processed': bot.window_aggregator.get_stats().get('trades_processed', 0),
            'windows_completed': bot.window_aggregator.get_stats().get('windows_completed', 0),
            'triggers_detected': bot.trigger_detector.get_stats().get('triggers_detected', 0),
            'records_written': bot.data_recorder.get_stats().get('records_written', 0)
        }
        
        logger.info("Final statistics:", **final_stats)
        
        if final_stats['messages_received'] > 0:
            logger.info("[SUCCESS] Bot received and processed messages!")
        else:
            logger.warning("[WARNING] No messages were received")
    
    return 0

if __name__ == '__main__':
    try:
        exit_code = asyncio.run(test_bot())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nTest interrupted by user")
        sys.exit(0)