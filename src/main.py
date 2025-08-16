"""Main entry point for Binance Volume Trader Bot"""

import asyncio
import signal
import sys
import time
from typing import Dict, Any, Optional
import click
import structlog
from pathlib import Path

# Import modules
from src.config import ConfigLoader, ConfigValidator
from src.websocket import ConnectionManager, MessageHandler
from src.processing import (
    WindowAggregator,
    TriggerDetector,
    DataRecorder
)
from src.processing.pricing_snapshot import SnapshotPriceMeasurement
from src.monitoring import MetricsCollector, HealthCheck
from src.monitoring.health import AppState
from src.utils import TimeUtils, setup_logging

logger = structlog.get_logger(__name__)


class TradingBot:
    """Main trading bot application"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize trading bot
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.running = False
        
        # Initialize components
        self.app_state = AppState()
        self.time_utils = TimeUtils(config)
        self.connection_manager = ConnectionManager(config)
        self.message_handler = MessageHandler()
        self.window_aggregator = WindowAggregator(config)
        self.trigger_detector = TriggerDetector(config)
        self.price_measurement = SnapshotPriceMeasurement(config)
        self.data_recorder = DataRecorder(config)
        self.metrics = MetricsCollector(config)
        self.health_check = HealthCheck(config)
        
        # Set app state reference
        self.health_check.set_app_state(self.app_state)
        
        # Processing tasks
        self.tasks = []
        
    async def start(self) -> None:
        """Start the trading bot"""
        logger.info("Starting trading bot")
        
        # Start metrics server
        self.metrics.start_server()
        
        # Start health check server
        await self.health_check.start()
        
        # Sync server time
        await self.time_utils.sync_server_time()
        
        # Start time sync task
        time_sync_task = asyncio.create_task(
            self.time_utils.periodic_sync(),
            name="time_sync"
        )
        self.tasks.append(time_sync_task)
        
        # Get symbol (single symbol only)
        symbol = self.config.get('symbol', 'BTCUSDT')
        
        logger.info("Starting bot for symbol", symbol=symbol)
        
        # Start WebSocket connections
        await self.connection_manager.start([symbol])
        
        # Start processing tasks
        process_task = asyncio.create_task(
            self.process_messages(),
            name="process_messages"
        )
        self.tasks.append(process_task)
        
        # Start metrics update task
        metrics_task = asyncio.create_task(
            self.update_metrics(),
            name="update_metrics"
        )
        self.tasks.append(metrics_task)
        
        # Set running state
        self.running = True
        self.app_state.set_running(True)
        
        logger.info("Trading bot started successfully")
        
    async def process_messages(self) -> None:
        """Process incoming WebSocket messages"""
        logger.info("Starting message processor")
        
        while self.running:
            try:
                # Get message from queue
                message = await self.connection_manager.get_message(timeout=1.0)
                
                if not message:
                    continue
                    
                # Record event
                self.app_state.record_event()
                
                # Handle message
                processed = await self.message_handler.handle(message)
                
                if not processed:
                    continue
                    
                # Update metrics
                if processed.get('type') == 'aggTrade':
                    self.metrics.record_event(
                        processed['symbol'],
                        'aggTrade'
                    )
                    
                    # Update price cache for measurement
                    self.price_measurement.update_trade(processed)
                    
                    # Process trade through aggregator
                    completed_window = self.window_aggregator.process_trade(processed)
                    
                    if completed_window:
                        await self.handle_completed_window(completed_window)
                        
                elif processed.get('type') == 'bookTicker':
                    self.metrics.record_event(
                        processed['symbol'],
                        'bookTicker'
                    )
                    
                    # Update price cache for measurement
                    self.price_measurement.update_book(processed)
                    
            except Exception as e:
                logger.error("Error processing message", error=str(e))
                self.metrics.record_error('unknown', 'processing_error')
                
    async def handle_completed_window(self, window) -> None:
        """Handle a completed window
        
        Args:
            window: Completed window data
        """
        try:
            start_time = time.time()
            
            # Update metrics
            self.metrics.record_window_volume(
                window.symbol,
                float(window.q_buy),
                float(window.q_sell)
            )
            
            # Check for trigger
            trigger = self.trigger_detector.check_trigger(window)
            
            if trigger:
                # Record trigger metrics
                self.metrics.record_trigger(
                    trigger.symbol,
                    trigger.dominant_side
                )
                
                self.metrics.record_skew(
                    trigger.symbol,
                    trigger.skew_ratio
                )
                
                # Measure forward price changes
                price_changes = await self.price_measurement.measure_price_changes(
                    trigger.symbol,
                    trigger.baseline_price,
                    trigger.trigger_time
                )
                
                # Record to file
                self.data_recorder.record_trigger(trigger, price_changes)
                
                # Update metrics
                self.metrics.record_record_written(trigger.symbol)
                
                logger.info("Trigger recorded",
                           symbol=trigger.symbol,
                           side=trigger.dominant_side,
                           ratio=trigger.skew_ratio)
                
            # Record latency
            latency = time.time() - start_time
            self.metrics.record_latency('window_processing', latency)
            
        except Exception as e:
            logger.error("Error handling window",
                        symbol=window.symbol,
                        error=str(e))
            self.metrics.record_error(window.symbol, 'window_error')
            
    async def update_metrics(self) -> None:
        """Update system metrics periodically"""
        while self.running:
            try:
                await asyncio.sleep(5)  # Update every 5 seconds
                
                # Get connection status
                conn_status = self.connection_manager.get_status()
                
                # Update app state
                for client_id, client_info in conn_status.get('clients', {}).items():
                    for stream in client_info.get('streams', []):
                        symbol = stream.split('@')[0].upper()
                        self.app_state.update_connection(
                            symbol,
                            client_info.get('connected', False),
                            uptime=client_info.get('uptime', 0)
                        )
                        
                # Update queue info
                queue_size = conn_status.get('queue_size', 0)
                queue_maxsize = conn_status.get('queue_maxsize', 0)
                self.app_state.update_queue_info(queue_size, queue_maxsize)
                self.metrics.update_queue_size('message', queue_size)
                
                # Update processing stats
                agg_stats = self.window_aggregator.get_stats()
                trigger_stats = self.trigger_detector.get_stats()
                recorder_stats = self.data_recorder.get_stats()
                
                self.app_state.update_processing_stats(
                    windows_processed=agg_stats.get('windows_completed', 0),
                    triggers_detected=trigger_stats.get('triggers_detected', 0),
                    records_written=recorder_stats.get('records_written', 0)
                )
                
                # Update file metrics
                self.metrics.update_open_files(recorder_stats.get('open_files', 0))
                
                # Update system metrics
                self.metrics.update_system_metrics(self.app_state.get_metrics())
                
            except Exception as e:
                logger.error("Error updating metrics", error=str(e))
                
    async def stop(self) -> None:
        """Stop the trading bot"""
        if not self.running:
            return  # Already stopped
            
        logger.info("Stopping trading bot")
        
        self.running = False
        self.app_state.set_running(False)
        
        # Stop connection manager
        await self.connection_manager.stop()
        
        # Cancel tasks
        for task in self.tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
                
        # Flush and close data files
        self.data_recorder.flush_all()
        self.data_recorder.close_all()
        
        # Stop health check server
        await self.health_check.stop()
        
        logger.info("Trading bot stopped")
        
    async def run(self) -> None:
        """Run the trading bot"""
        await self.start()
        
        # Wait for shutdown signal
        try:
            while self.running:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            logger.info("Received keyboard interrupt")
            
        await self.stop()


@click.command()
@click.option('--config', '-c', 
              default='config/config.yaml',
              help='Configuration file path')
@click.option('--log-level', '-l',
              default='INFO',
              type=click.Choice(['DEBUG', 'INFO', 'WARNING', 'ERROR']),
              help='Logging level')
@click.option('--log-format', '-f',
              default='console',
              type=click.Choice(['json', 'console']),
              help='Log output format')
@click.option('--dry-run', is_flag=True,
              help='Run without writing output files')
def main(config: str, log_level: str, log_format: str, dry_run: bool):
    """Binance Volume Trader Bot"""
    
    # Setup logging
    setup_logging(log_level, log_format)
    
    logger.info("Binance Volume Trader Bot starting",
               version="1.0.0",
               config_path=config,
               dry_run=dry_run)
    
    # Load configuration
    config_loader = ConfigLoader(config)
    config_data = config_loader.load()
    
    # Override log level if specified
    if log_level:
        config_data['general']['log_level'] = log_level
        
    # Set dry run mode
    if dry_run:
        config_data['storage']['output_dir'] = '/tmp/binance_bot_dryrun'
        logger.warning("Running in dry-run mode, output to temporary directory")
        
    # Validate configuration
    validator = ConfigValidator()
    if not validator.validate(config_data):
        logger.error("Configuration validation failed")
        for error in validator.get_errors():
            logger.error("Config error", error=error)
        sys.exit(1)
        
    # Log warnings
    for warning in validator.get_warnings():
        logger.warning("Config warning", warning=warning)
        
    # Create and run bot
    bot = TradingBot(config_data)
    
    # Setup signal handlers (Windows compatible)
    def signal_handler(sig, frame):
        logger.info("Received signal", signal=sig)
        # For Windows, create task in a thread-safe way
        try:
            loop = asyncio.get_running_loop()
            loop.call_soon_threadsafe(lambda: asyncio.create_task(bot.stop()))
        except RuntimeError:
            # If no loop is running, just set a flag
            bot.running = False
        
    signal.signal(signal.SIGINT, signal_handler)
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, signal_handler)
    
    # Run bot
    try:
        asyncio.run(bot.run())
    except Exception as e:
        logger.error("Fatal error", error=str(e), exc_info=True)
        sys.exit(1)
        
    logger.info("Bot shutdown complete")


if __name__ == '__main__':
    main()