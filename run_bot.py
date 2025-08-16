#!/usr/bin/env python
"""Production runner for Binance Volume Trader Bot"""

import asyncio
import signal
import sys
import os
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.main import TradingBot
from src.config.loader import ConfigLoader
from src.config.validator import ConfigValidator
from src.utils.logger import setup_logging
import structlog

# Global bot instance for signal handling
bot_instance = None


async def shutdown(bot, signal_name):
    """Gracefully shutdown the bot"""
    logger = structlog.get_logger(__name__)
    logger.info(f"Received {signal_name}, shutting down gracefully...")
    
    if bot:
        try:
            await bot.stop()
        except Exception as e:
            logger.error(f"Error during shutdown: {e}")
    

async def main(config_file=None):
    """Main entry point"""
    global bot_instance
    
    # Setup logging
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    
    logger.info("=" * 60)
    logger.info("Binance Volume Trader Bot v1.0.0")
    logger.info("=" * 60)
    
    # Load configuration
    config_path = config_file or "config/config.yaml"
    if not os.path.exists(config_path):
        logger.error(f"Configuration file not found: {config_path}")
        return 1
        
    config_loader = ConfigLoader(config_path)
    config_data = config_loader.load()
    
    # Validate configuration
    validator = ConfigValidator()
    if not validator.validate(config_data):
        logger.error("Configuration validation failed:")
        for error in validator.get_errors():
            logger.error(f"  - {error}")
        return 1
        
    # Show warnings
    for warning in validator.get_warnings():
        logger.warning(f"Config warning: {warning}")
    
    # Display configuration summary
    symbol = config_data.get('symbol', 'BTCUSDT')
    logger.info(f"Configuration Summary:")
    logger.info(f"  Symbol: {symbol}")
    logger.info(f"  Window Size: {config_data.get('window', {}).get('size_ms', 100)}ms")
    logger.info(f"  Min Quantity: {config_data.get('triggers', {}).get('min_qty', 0)}")
    logger.info(f"  Min Notional: ${config_data.get('triggers', {}).get('min_notional_usd', 0):,}")
    logger.info(f"  Skew Ratio: {config_data.get('triggers', {}).get('skew_min_ratio', 2.5)}")
    
    # Get absolute path for output dir
    output_dir = config_data.get('storage', {}).get('output_dir', './data/records')
    output_path = Path(output_dir).resolve()
    logger.info(f"  Output Dir: {output_path}")
    logger.info("=" * 60)
    
    # Create bot
    bot_instance = TradingBot(config_data)
    
    # Setup signal handlers (platform-specific)
    if sys.platform != 'win32':
        # Unix-like systems
        loop = asyncio.get_running_loop()
        
        def signal_handler(sig):
            asyncio.create_task(shutdown(bot_instance, signal.Signals(sig).name))
        
        # Register signal handlers
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, lambda s=sig: signal_handler(s))
    else:
        # Windows doesn't support add_signal_handler
        # Signal handling will be done through KeyboardInterrupt
        pass
    
    try:
        # Start bot
        await bot_instance.start()
        
        logger.info("Bot is running. Press Ctrl+C to stop.")
        
        # Keep running until stopped
        while bot_instance.running:
            await asyncio.sleep(1)
            
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        import traceback
        traceback.print_exc()
        return 1
    finally:
        # Ensure cleanup
        if bot_instance and bot_instance.running:
            await bot_instance.stop()
    
    logger.info("Bot shutdown complete")
    return 0


if __name__ == '__main__':
    # For Windows, use different event loop policy
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    
    # Parse command line arguments
    import argparse
    parser = argparse.ArgumentParser(description='Binance Volume Trader Bot')
    parser.add_argument('--config', '-c', 
                       help='Configuration file path',
                       default='config/config.yaml')
    args = parser.parse_args()
    
    try:
        exit_code = asyncio.run(main(args.config))
    except KeyboardInterrupt:
        print("\nShutdown complete")
        exit_code = 0
    except Exception as e:
        print(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
        exit_code = 1
        
    sys.exit(exit_code)