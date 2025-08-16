"""Data recording module"""

import os
import csv
import time
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from decimal import Decimal
import structlog
from .trigger import TriggerEvent
from .pricing import PriceChange

logger = structlog.get_logger(__name__)


class DataRecorder:
    """Records trigger events and price changes to CSV"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize data recorder
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.storage_config = config.get('storage', {})
        self.output_dir = Path(self.storage_config.get('output_dir', './data/records'))
        self.format = self.storage_config.get('format', 'csv')
        self.rotation_config = self.storage_config.get('rotation', {})
        self.rotation_interval = self.rotation_config.get('interval_sec', 300)
        self.max_files_per_symbol = self.rotation_config.get('max_files_per_symbol', 288)
        
        # Generate CSV headers based on configured horizons
        self.horizons_ms = config.get('measurement', {}).get('horizons_ms', [1000, 5000, 10000, 20000])
        self.CSV_HEADERS = self._generate_csv_headers()
        
        # File management
        self.current_files: Dict[str, Dict[str, Any]] = {}
        self.stats = {
            'records_written': 0,
            'files_created': 0,
            'files_rotated': 0,
            'write_errors': 0
        }
        
        # Create output directory
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Cleanup old files if configured
        if self.rotation_config.get('cleanup_on_start', True):
            self.cleanup_old_files()
    
    def _generate_csv_headers(self) -> List[str]:
        """Generate CSV headers based on configured horizons"""
        headers = [
            # Basic info
            'timestamp',
            'symbol',
            'bucket_start',
            'bucket_end',
            
            # Volume data
            'buy_qty',
            'sell_qty',
            'total_qty',
            'buy_notional',
            'sell_notional',
            'total_notional',
            'buy_count',
            'sell_count',
            
            # Skew indicators
            'dominant_side',
            'skew_ratio',
            'buy_ratio',
            
            # Price data
            'baseline_price',
            'price_min',
            'price_max',
            'price_first',
            'price_last',
        ]
        
        # Add forward price changes based on configured horizons
        for horizon_ms in self.horizons_ms:
            headers.append(f'price_{horizon_ms}ms')
            headers.append(f'return_{horizon_ms}ms')
        
        # Add metadata
        headers.extend([
            'measure_type',
            'baseline_method',
            'latency_ms'
        ])
        
        return headers
            
    def record_trigger(self, trigger: TriggerEvent, price_changes: List[PriceChange]) -> None:
        """Record trigger event with price changes
        
        Args:
            trigger: Trigger event
            price_changes: List of price changes
        """
        try:
            # Prepare record
            record = self._prepare_record(trigger, price_changes)
            
            # Get or create file
            file_info = self._get_or_create_file(trigger.symbol)
            
            # Write record
            self._write_record(file_info, record)
            
            self.stats['records_written'] += 1
            
        except Exception as e:
            logger.error("Failed to record trigger",
                        symbol=trigger.symbol,
                        error=str(e))
            self.stats['write_errors'] += 1
            
    def _prepare_record(self, trigger: TriggerEvent, price_changes: List[PriceChange]) -> Dict[str, Any]:
        """Prepare record for writing
        
        Args:
            trigger: Trigger event
            price_changes: List of price changes
            
        Returns:
            Record dictionary
        """
        # Basic info
        timestamp = datetime.fromtimestamp(trigger.trigger_time / 1000, tz=timezone.utc)
        
        record = {
            'timestamp': timestamp.isoformat(),
            'symbol': trigger.symbol,
            'bucket_start': trigger.bucket,
            'bucket_end': trigger.bucket + self.config.get('window', {}).get('size_ms', 100),
            
            # Volume data
            'buy_qty': float(trigger.buy_qty),
            'sell_qty': float(trigger.sell_qty),
            'total_qty': float(trigger.total_qty),
            'buy_notional': float(trigger.window_data.notional_buy),
            'sell_notional': float(trigger.window_data.notional_sell),
            'total_notional': float(trigger.total_notional),
            'buy_count': trigger.window_data.n_buy,
            'sell_count': trigger.window_data.n_sell,
            
            # Skew indicators
            'dominant_side': trigger.dominant_side,
            'skew_ratio': trigger.skew_ratio,
            'buy_ratio': float(trigger.buy_qty / trigger.total_qty) if trigger.total_qty > 0 else 0,
            
            # Price data
            'baseline_price': float(trigger.baseline_price),
            'price_min': float(trigger.window_data.price_min) if trigger.window_data.price_min else None,
            'price_max': float(trigger.window_data.price_max) if trigger.window_data.price_max else None,
            'price_first': float(trigger.window_data.price_first) if trigger.window_data.price_first else None,
            'price_last': float(trigger.window_data.price_last) if trigger.window_data.price_last else None,
            
            # Metadata
            'measure_type': self.config.get('measurement', {}).get('price_type', 'book_mid'),
            'baseline_method': self.config.get('measurement', {}).get('baseline_method', 'vwap'),
            'latency_ms': int(time.time() * 1000) - trigger.trigger_time
        }
        
        # Add price changes based on configured horizons
        for change in price_changes:
            record[f'price_{change.horizon_ms}ms'] = float(change.measured_price) if change.measured_price else None
            record[f'return_{change.horizon_ms}ms'] = change.return_pct
            
        return record
    
    def _get_or_create_file(self, symbol: str) -> Dict[str, Any]:
        """Get or create file for symbol
        
        Args:
            symbol: Trading symbol
            
        Returns:
            File info dictionary
        """
        current_time = int(time.time() * 1000)
        
        # Check if we need to rotate
        if symbol in self.current_files:
            file_info = self.current_files[symbol]
            elapsed = (current_time - file_info['start_time']) / 1000
            
            if elapsed >= self.rotation_interval:
                # Close current file
                self._close_file(file_info)
                del self.current_files[symbol]
                self.stats['files_rotated'] += 1
            else:
                return file_info
                
        # Create new file
        file_info = self._create_file(symbol, current_time)
        self.current_files[symbol] = file_info
        self.stats['files_created'] += 1
        
        return file_info
    
    def _create_file(self, symbol: str, start_time: int) -> Dict[str, Any]:
        """Create new file for symbol
        
        Args:
            symbol: Trading symbol
            start_time: Start time in milliseconds
            
        Returns:
            File info dictionary
        """
        # Create symbol-specific directory
        symbol_dir = self.output_dir / symbol
        symbol_dir.mkdir(parents=True, exist_ok=True)
        
        # Generate filename
        start_dt = datetime.fromtimestamp(start_time / 1000, tz=timezone.utc)
        filename = f"{symbol}_{start_dt.strftime('%Y%m%d_%H%M%S')}.csv"
        filepath = symbol_dir / filename
        
        # Open file and write headers
        file = open(filepath, 'w', newline='', encoding='utf-8')
        writer = csv.DictWriter(file, fieldnames=self.CSV_HEADERS)
        writer.writeheader()
        
        logger.info("Created new file", symbol=symbol, filepath=str(filepath))
        
        return {
            'symbol': symbol,
            'filepath': filepath,
            'file': file,
            'writer': writer,
            'start_time': start_time,
            'record_count': 0
        }
    
    def _write_record(self, file_info: Dict[str, Any], record: Dict[str, Any]) -> None:
        """Write record to file
        
        Args:
            file_info: File info dictionary
            record: Record to write
        """
        writer = file_info['writer']
        
        # Ensure all headers have values
        row = {header: record.get(header, '') for header in self.CSV_HEADERS}
        
        writer.writerow(row)
        file_info['file'].flush()
        file_info['record_count'] += 1
        
    def _close_file(self, file_info: Dict[str, Any]) -> None:
        """Close file
        
        Args:
            file_info: File info dictionary
        """
        try:
            file_info['file'].close()
            logger.info("Closed file",
                       filepath=str(file_info['filepath']),
                       records=file_info['record_count'])
        except Exception as e:
            logger.error("Error closing file",
                        filepath=str(file_info['filepath']),
                        error=str(e))
            
    def cleanup_old_files(self, symbol: Optional[str] = None) -> None:
        """Cleanup old files
        
        Args:
            symbol: Symbol to cleanup, or None for all
        """
        if symbol:
            symbols = [symbol]
        else:
            # Find all symbol directories
            symbols = []
            if self.output_dir.exists():
                for subdir in self.output_dir.iterdir():
                    if subdir.is_dir():
                        symbols.append(subdir.name)
                
        for sym in symbols:
            symbol_dir = self.output_dir / sym
            if not symbol_dir.exists():
                continue
                
            pattern = f"{sym}_*.csv"
            files = sorted(symbol_dir.glob(pattern))
            
            if len(files) > self.max_files_per_symbol:
                files_to_delete = files[:-self.max_files_per_symbol]
                
                for file in files_to_delete:
                    try:
                        file.unlink()
                        logger.info("Deleted old file", filepath=str(file))
                    except Exception as e:
                        logger.error("Failed to delete file",
                                   filepath=str(file),
                                   error=str(e))
                                   
    def flush_all(self) -> None:
        """Flush all open files"""
        for file_info in self.current_files.values():
            try:
                file_info['file'].flush()
            except Exception as e:
                logger.error("Error flushing file",
                           filepath=str(file_info['filepath']),
                           error=str(e))
                           
    def close_all(self) -> None:
        """Close all open files"""
        for file_info in list(self.current_files.values()):
            self._close_file(file_info)
        self.current_files.clear()
        
    def get_stats(self) -> Dict[str, Any]:
        """Get recorder statistics
        
        Returns:
            Statistics dictionary
        """
        return {
            **self.stats,
            'open_files': len(self.current_files),
            'symbols_recording': list(self.current_files.keys())
        }
        
    def reset_stats(self) -> None:
        """Reset statistics"""
        self.stats = {
            'records_written': 0,
            'files_created': 0,
            'files_rotated': 0,
            'write_errors': 0
        }