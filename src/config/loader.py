"""Configuration loader module"""

import os
import yaml
from pathlib import Path
from typing import Dict, Any, Optional
import structlog

logger = structlog.get_logger(__name__)


class ConfigLoader:
    """Configuration loader and manager"""
    
    DEFAULT_CONFIG = {
        'general': {
            'environment': 'development',
            'log_level': 'INFO',
            'timezone': 'UTC'
        },
        'symbol': 'BTCUSDT',
        'window': {
            'size_ms': 100,
            'late_allow_ms': 50
        },
        'measurement': {
            'horizons_ms': [50, 100, 250, 500],
            'align_tolerance_ms': 5,
            'price_type': 'book_mid',
            'baseline_method': 'vwap'
        },
        'triggers': {
            'skew_min_ratio': 2.5,
            'min_qty': 1.0,
            'min_notional_usd': 0
        },
        'websocket': {
            'url': 'wss://fstream.binance.com/stream',
            'heartbeat_interval_sec': 10,
            'ping_timeout_sec': 30,
            'close_timeout_sec': 10,
            'max_queue_size': 200000,
            'reconnect': {
                'backoff_ms': [500, 1000, 2000, 5000, 10000],
                'max_attempts': -1
            }
        },
        'time_sync': {
            'sync_interval_sec': 300,
            'api_url': 'https://fapi.binance.com'
        },
        'storage': {
            'output_dir': './data/records',
            'format': 'csv',
            'compression': None,
            'rotation': {
                'interval_sec': 300,
                'max_files_per_symbol': 288,
                'cleanup_on_start': True
            }
        },
        'monitoring': {
            'metrics_http_port': 9108,
            'health_check_port': 9109,
            'alerts': {
                'max_processing_latency_ms': 50,
                'min_events_per_sec': 10,
                'max_queue_utilization': 0.8
            }
        }
    }
    
    def __init__(self, config_path: Optional[str] = None):
        """Initialize configuration loader
        
        Args:
            config_path: Path to configuration file
        """
        self.config_path = config_path
        self.config: Dict[str, Any] = {}
        
    def load(self) -> Dict[str, Any]:
        """Load configuration from file or use defaults
        
        Returns:
            Configuration dictionary
        """
        if self.config_path and os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r') as f:
                    self.config = yaml.safe_load(f)
                logger.info("Configuration loaded", path=self.config_path)
            except Exception as e:
                logger.error("Failed to load configuration", 
                           path=self.config_path, 
                           error=str(e))
                logger.info("Using default configuration")
                self.config = self.DEFAULT_CONFIG.copy()
        else:
            logger.info("Using default configuration")
            self.config = self.DEFAULT_CONFIG.copy()
            
        # Merge with defaults
        self.config = self._merge_with_defaults(self.config, self.DEFAULT_CONFIG)
        
        # Expand paths
        self._expand_paths()
        
        return self.config
    
    def _merge_with_defaults(self, config: Dict, defaults: Dict) -> Dict:
        """Merge configuration with defaults
        
        Args:
            config: User configuration
            defaults: Default configuration
            
        Returns:
            Merged configuration
        """
        result = defaults.copy()
        
        for key, value in config.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_with_defaults(value, result[key])
            else:
                result[key] = value
                
        return result
    
    def _expand_paths(self) -> None:
        """Expand relative paths to absolute paths"""
        if 'storage' in self.config and 'output_dir' in self.config['storage']:
            path = self.config['storage']['output_dir']
            if not os.path.isabs(path):
                self.config['storage']['output_dir'] = str(Path(path).resolve())
                
    def get(self, key_path: str, default: Any = None) -> Any:
        """Get configuration value by key path
        
        Args:
            key_path: Dot-separated key path (e.g., 'websocket.url')
            default: Default value if key not found
            
        Returns:
            Configuration value
        """
        keys = key_path.split('.')
        value = self.config
        
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default
                
        return value
    
    def set(self, key_path: str, value: Any) -> None:
        """Set configuration value by key path
        
        Args:
            key_path: Dot-separated key path
            value: Value to set
        """
        keys = key_path.split('.')
        config = self.config
        
        for key in keys[:-1]:
            if key not in config:
                config[key] = {}
            config = config[key]
            
        config[keys[-1]] = value
        
    def save(self, path: Optional[str] = None) -> None:
        """Save configuration to file
        
        Args:
            path: Output path (uses original path if not specified)
        """
        save_path = path or self.config_path
        if not save_path:
            raise ValueError("No path specified for saving configuration")
            
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        
        with open(save_path, 'w') as f:
            yaml.dump(self.config, f, default_flow_style=False, sort_keys=False)
            
        logger.info("Configuration saved", path=save_path)