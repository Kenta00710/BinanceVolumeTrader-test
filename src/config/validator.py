"""Configuration validator module"""

import os
from typing import Dict, Any, List
import structlog

logger = structlog.get_logger(__name__)


class ConfigValidator:
    """Configuration validator"""
    
    REQUIRED_FIELDS = [
        'symbol',
        'window.size_ms',
        'triggers.skew_min_ratio',
        'websocket.url',
        'storage.output_dir'
    ]
    
    NUMERIC_RANGES = [
        ('window.size_ms', 10, 10000),
        ('window.late_allow_ms', 0, 1000),
        ('triggers.skew_min_ratio', 1.1, 100.0),
        ('websocket.heartbeat_interval_sec', 1, 300),
        ('websocket.ping_timeout_sec', 5, 600),
        ('monitoring.alerts.max_processing_latency_ms', 10, 1000),
        ('monitoring.alerts.max_queue_utilization', 0.1, 1.0)
    ]
    
    def __init__(self):
        """Initialize validator"""
        self.errors: List[str] = []
        self.warnings: List[str] = []
        
    def validate(self, config: Dict[str, Any]) -> bool:
        """Validate configuration
        
        Args:
            config: Configuration dictionary
            
        Returns:
            True if valid, False otherwise
        """
        self.errors = []
        self.warnings = []
        
        # Check required fields
        self._check_required_fields(config)
        
        # Check numeric ranges
        self._check_numeric_ranges(config)
        
        # Check symbol configuration
        self._check_symbol_config(config)
        
        # Check directories
        self._check_directories(config)
        
        # Check WebSocket configuration
        self._check_websocket_config(config)
        
        # Log results
        if self.errors:
            for error in self.errors:
                logger.error("Configuration error", error=error)
        
        if self.warnings:
            for warning in self.warnings:
                logger.warning("Configuration warning", warning=warning)
                
        return len(self.errors) == 0
    
    def _check_required_fields(self, config: Dict[str, Any]) -> None:
        """Check required fields exist
        
        Args:
            config: Configuration dictionary
        """
        for field_path in self.REQUIRED_FIELDS:
            if not self._get_nested_value(config, field_path.split('.')):
                self.errors.append(f"Required field missing: {field_path}")
    
    def _check_numeric_ranges(self, config: Dict[str, Any]) -> None:
        """Check numeric values are within valid ranges
        
        Args:
            config: Configuration dictionary
        """
        for path, min_val, max_val in self.NUMERIC_RANGES:
            value = self._get_nested_value(config, path.split('.'))
            if value is not None:
                if not isinstance(value, (int, float)):
                    self.errors.append(f"Field {path} must be numeric, got {type(value).__name__}")
                elif not (min_val <= value <= max_val):
                    self.errors.append(f"Field {path}={value} out of range [{min_val}, {max_val}]")
    
    def _check_symbol_config(self, config: Dict[str, Any]) -> None:
        """Check symbol configuration
        
        Args:
            config: Configuration dictionary
        """
        symbol = config.get('symbol')
        if not symbol:
            self.errors.append("No symbol configured")
            return
            
        if not isinstance(symbol, str):
            self.errors.append("symbol must be a string")
            return
            
        # Check if symbol is valid format (ends with USDT for futures)
        if not symbol.endswith('USDT'):
            self.warnings.append(f"Symbol {symbol} does not end with USDT - make sure it's a valid futures symbol")
                    
    def _check_directories(self, config: Dict[str, Any]) -> None:
        """Check directory configuration
        
        Args:
            config: Configuration dictionary
        """
        output_dir = self._get_nested_value(config, ['storage', 'output_dir'])
        if output_dir:
            # Try to create directory if it doesn't exist
            try:
                os.makedirs(output_dir, exist_ok=True)
            except Exception as e:
                self.errors.append(f"Cannot create output directory {output_dir}: {str(e)}")
                
    def _check_websocket_config(self, config: Dict[str, Any]) -> None:
        """Check WebSocket configuration
        
        Args:
            config: Configuration dictionary
        """
        ws_url = self._get_nested_value(config, ['websocket', 'url'])
        if ws_url:
            if not ws_url.startswith(('ws://', 'wss://')):
                self.errors.append(f"Invalid WebSocket URL: {ws_url}")
                
        # Check reconnect settings
        backoff = self._get_nested_value(config, ['websocket', 'reconnect', 'backoff_ms'])
        if backoff and isinstance(backoff, list):
            if not all(isinstance(x, int) and x > 0 for x in backoff):
                self.errors.append("websocket.reconnect.backoff_ms must be a list of positive integers")
                
    def _get_nested_value(self, data: Dict[str, Any], keys: List[str]) -> Any:
        """Get nested value from dictionary
        
        Args:
            data: Dictionary to search
            keys: List of keys to traverse
            
        Returns:
            Value if found, None otherwise
        """
        value = data
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return None
        return value
    
    def get_errors(self) -> List[str]:
        """Get validation errors
        
        Returns:
            List of error messages
        """
        return self.errors.copy()
    
    def get_warnings(self) -> List[str]:
        """Get validation warnings
        
        Returns:
            List of warning messages
        """
        return self.warnings.copy()