"""Metrics collection module"""

import time
from typing import Dict, Any, Optional
from prometheus_client import Counter, Histogram, Gauge, start_http_server, REGISTRY
import structlog

logger = structlog.get_logger(__name__)


class MetricsCollector:
    """Collects and exposes metrics via Prometheus"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize metrics collector
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.port = config.get('monitoring', {}).get('metrics_http_port', 9108)
        
        # Counters
        self.events_received = Counter(
            'bot_events_received_total',
            'Total events received',
            ['symbol', 'event_type']
        )
        
        self.triggers_detected = Counter(
            'bot_triggers_detected_total',
            'Total triggers detected',
            ['symbol', 'side']
        )
        
        self.processing_errors = Counter(
            'bot_processing_errors_total',
            'Total processing errors',
            ['symbol', 'error_type']
        )
        
        self.records_written = Counter(
            'bot_records_written_total',
            'Total records written to files',
            ['symbol']
        )
        
        # Histograms
        self.processing_latency = Histogram(
            'bot_processing_latency_seconds',
            'Processing latency in seconds',
            ['operation'],
            buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0)
        )
        
        self.window_volume = Histogram(
            'bot_window_volume_quantity',
            'Window volume quantities',
            ['symbol', 'side'],
            buckets=(1, 10, 100, 1000, 10000, 100000, 1000000)
        )
        
        self.skew_ratio = Histogram(
            'bot_skew_ratio',
            'Volume skew ratios',
            ['symbol'],
            buckets=(1.0, 1.5, 2.0, 2.5, 3.0, 5.0, 10.0, 20.0)
        )
        
        # Gauges
        self.queue_size = Gauge(
            'bot_queue_size',
            'Current queue size',
            ['queue_type']
        )
        
        self.connection_status = Gauge(
            'bot_connection_status',
            'WebSocket connection status (1=connected, 0=disconnected)',
            ['symbol']
        )
        
        self.last_trigger_time = Gauge(
            'bot_last_trigger_timestamp',
            'Last trigger timestamp',
            ['symbol']
        )
        
        self.open_files = Gauge(
            'bot_open_files',
            'Number of open output files'
        )
        
        self.uptime_seconds = Gauge(
            'bot_uptime_seconds',
            'Bot uptime in seconds'
        )
        
        # Internal state
        self.start_time = time.time()
        self.last_metrics_update = time.time()
        
    def start_server(self) -> None:
        """Start Prometheus metrics HTTP server"""
        try:
            start_http_server(self.port)
            logger.info("Metrics server started", port=self.port)
        except Exception as e:
            logger.error("Failed to start metrics server", 
                        port=self.port,
                        error=str(e))
            
    def record_event(self, symbol: str, event_type: str) -> None:
        """Record received event
        
        Args:
            symbol: Trading symbol
            event_type: Type of event
        """
        self.events_received.labels(symbol=symbol, event_type=event_type).inc()
        
    def record_trigger(self, symbol: str, side: str) -> None:
        """Record detected trigger
        
        Args:
            symbol: Trading symbol
            side: Dominant side (BUY/SELL)
        """
        self.triggers_detected.labels(symbol=symbol, side=side).inc()
        self.last_trigger_time.labels(symbol=symbol).set(time.time())
        
    def record_error(self, symbol: str, error_type: str) -> None:
        """Record processing error
        
        Args:
            symbol: Trading symbol
            error_type: Type of error
        """
        self.processing_errors.labels(symbol=symbol, error_type=error_type).inc()
        
    def record_latency(self, operation: str, duration_seconds: float) -> None:
        """Record processing latency
        
        Args:
            operation: Operation name
            duration_seconds: Duration in seconds
        """
        self.processing_latency.labels(operation=operation).observe(duration_seconds)
        
    def record_window_volume(self, symbol: str, buy_qty: float, sell_qty: float) -> None:
        """Record window volume
        
        Args:
            symbol: Trading symbol
            buy_qty: Buy quantity
            sell_qty: Sell quantity
        """
        self.window_volume.labels(symbol=symbol, side='BUY').observe(buy_qty)
        self.window_volume.labels(symbol=symbol, side='SELL').observe(sell_qty)
        
    def record_skew(self, symbol: str, ratio: float) -> None:
        """Record skew ratio
        
        Args:
            symbol: Trading symbol
            ratio: Skew ratio
        """
        self.skew_ratio.labels(symbol=symbol).observe(ratio)
        
    def record_record_written(self, symbol: str) -> None:
        """Record that a record was written
        
        Args:
            symbol: Trading symbol
        """
        self.records_written.labels(symbol=symbol).inc()
        
    def update_queue_size(self, queue_type: str, size: int) -> None:
        """Update queue size gauge
        
        Args:
            queue_type: Type of queue
            size: Current size
        """
        self.queue_size.labels(queue_type=queue_type).set(size)
        
    def update_connection_status(self, symbol: str, connected: bool) -> None:
        """Update connection status
        
        Args:
            symbol: Trading symbol
            connected: Connection status
        """
        self.connection_status.labels(symbol=symbol).set(1 if connected else 0)
        
    def update_open_files(self, count: int) -> None:
        """Update open files count
        
        Args:
            count: Number of open files
        """
        self.open_files.set(count)
        
    def update_uptime(self) -> None:
        """Update uptime metric"""
        uptime = time.time() - self.start_time
        self.uptime_seconds.set(uptime)
        
    def update_system_metrics(self, app_state: Optional[Dict[str, Any]] = None) -> None:
        """Update system-wide metrics
        
        Args:
            app_state: Application state dictionary
        """
        self.update_uptime()
        
        if app_state:
            # Update queue sizes
            if 'queues' in app_state:
                for queue_name, queue_info in app_state['queues'].items():
                    self.update_queue_size(queue_name, queue_info.get('size', 0))
                    
            # Update connection statuses
            if 'connections' in app_state:
                for symbol, conn_info in app_state['connections'].items():
                    self.update_connection_status(
                        symbol, 
                        conn_info.get('connected', False)
                    )
                    
            # Update file counts
            if 'files' in app_state:
                self.update_open_files(app_state['files'].get('open_count', 0))
                
    def get_metrics_summary(self) -> Dict[str, Any]:
        """Get summary of current metrics
        
        Returns:
            Metrics summary dictionary
        """
        # This is a simplified summary - actual Prometheus metrics
        # should be queried via the HTTP endpoint
        return {
            'uptime_seconds': time.time() - self.start_time,
            'metrics_port': self.port,
            'last_update': self.last_metrics_update
        }