#!/usr/bin/env python
"""Test run_bot.py with detailed error information"""

import sys
import traceback
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

try:
    from src.main import TradingBot
    from src.config.loader import ConfigLoader
    from src.config.validator import ConfigValidator
    from src.utils.logger import setup_logging
    import structlog
    
    print("All imports successful!")
    
    # Setup logging
    setup_logging("INFO", "console")
    logger = structlog.get_logger(__name__)
    
    # Load configuration
    config_path = "config/config.yaml"
    logger.info(f"Loading config from: {config_path}")
    
    config_loader = ConfigLoader(config_path)
    config_data = config_loader.load()
    
    logger.info("Config loaded successfully")
    
    # Validate configuration
    validator = ConfigValidator()
    if not validator.validate(config_data):
        logger.error("Configuration validation failed:")
        for error in validator.get_errors():
            logger.error(f"  - {error}")
        sys.exit(1)
    
    logger.info("Config validation passed")
    
    # Try to create bot
    logger.info("Creating TradingBot instance...")
    bot = TradingBot(config_data)
    logger.info("Bot created successfully!")
    
except Exception as e:
    print(f"\nError occurred: {e}")
    print("\nFull traceback:")
    traceback.print_exc()
    sys.exit(1)