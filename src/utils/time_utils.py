"""Time utility functions"""

import time
import asyncio
from typing import Optional
import aiohttp
import structlog

logger = structlog.get_logger(__name__)


class TimeUtils:
    """Time synchronization and utility functions"""
    
    def __init__(self, config: Optional[dict] = None):
        """Initialize time utilities
        
        Args:
            config: Configuration dictionary
        """
        self.config = config or {}
        self.server_time_offset = 0  # Offset in milliseconds
        self.last_sync_time = 0
        self.sync_interval = self.config.get('time_sync', {}).get('sync_interval_sec', 300)
        self.api_url = self.config.get('time_sync', {}).get('api_url', 'https://fapi.binance.com')
        
    async def sync_server_time(self) -> None:
        """Synchronize with Binance server time"""
        try:
            # Record local time before request
            local_before = int(time.time() * 1000)
            
            # Get server time
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{self.api_url}/fapi/v1/time") as response:
                    data = await response.json()
                    server_time = data['serverTime']
                    
            # Record local time after request
            local_after = int(time.time() * 1000)
            
            # Estimate local time at server response (average of before and after)
            local_at_response = (local_before + local_after) // 2
            
            # Calculate offset
            self.server_time_offset = server_time - local_at_response
            self.last_sync_time = local_at_response
            
            logger.info("Time synchronized with server",
                       offset_ms=self.server_time_offset,
                       server_time=server_time)
                       
        except Exception as e:
            logger.error("Failed to sync server time", error=str(e))
            
    async def periodic_sync(self) -> None:
        """Periodically synchronize time"""
        while True:
            try:
                await self.sync_server_time()
                await asyncio.sleep(self.sync_interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Error in periodic sync", error=str(e))
                await asyncio.sleep(30)  # Retry after 30 seconds
                
    def get_server_time(self) -> int:
        """Get current server time
        
        Returns:
            Server time in milliseconds
        """
        local_time = int(time.time() * 1000)
        return local_time + self.server_time_offset
        
    def get_local_time(self) -> int:
        """Get current local time
        
        Returns:
            Local time in milliseconds
        """
        return int(time.time() * 1000)
        
    def should_sync(self) -> bool:
        """Check if time sync is needed
        
        Returns:
            True if sync is needed
        """
        if self.last_sync_time == 0:
            return True
            
        elapsed = self.get_local_time() - self.last_sync_time
        return elapsed >= (self.sync_interval * 1000)
        
    @staticmethod
    def get_bucket(timestamp_ms: int, window_ms: int) -> int:
        """Get time bucket for timestamp
        
        Args:
            timestamp_ms: Timestamp in milliseconds
            window_ms: Window size in milliseconds
            
        Returns:
            Bucket start time
        """
        return (timestamp_ms // window_ms) * window_ms
        
    @staticmethod
    def ms_to_seconds(ms: int) -> float:
        """Convert milliseconds to seconds
        
        Args:
            ms: Milliseconds
            
        Returns:
            Seconds
        """
        return ms / 1000.0
        
    @staticmethod
    def seconds_to_ms(seconds: float) -> int:
        """Convert seconds to milliseconds
        
        Args:
            seconds: Seconds
            
        Returns:
            Milliseconds
        """
        return int(seconds * 1000)