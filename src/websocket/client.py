"""WebSocket client for Binance streams"""

import asyncio
import json
import time
from typing import Dict, List, Optional, Callable, Any
import websockets
from websockets.client import WebSocketClientProtocol
import structlog

logger = structlog.get_logger(__name__)


class WebSocketClient:
    """WebSocket client for Binance streams"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize WebSocket client
        
        Args:
            config: WebSocket configuration
        """
        self.config = config
        self.url = config.get('url', 'wss://fstream.binance.com/stream')
        self.streams: List[str] = []
        self.websocket: Optional[WebSocketClientProtocol] = None
        self.running = False
        self.message_handler: Optional[Callable] = None
        self.last_ping_time = 0
        self.heartbeat_interval = config.get('heartbeat_interval_sec', 10)
        self.ping_timeout = config.get('ping_timeout_sec', 30)
        self.reconnect_config = config.get('reconnect', {})
        self.reconnect_attempts = 0
        self.connection_start_time = 0
        
    def set_streams(self, streams: List[str]) -> None:
        """Set streams to subscribe
        
        Args:
            streams: List of stream names (e.g., ['btcusdt@aggTrade'])
        """
        self.streams = streams
        logger.info("Streams configured", streams=streams)
        
    def set_message_handler(self, handler: Callable) -> None:
        """Set message handler callback
        
        Args:
            handler: Callback function for messages
        """
        self.message_handler = handler
        
    async def connect(self) -> None:
        """Connect to WebSocket"""
        if not self.streams:
            raise ValueError("No streams configured")
            
        # For single symbol, use direct WebSocket endpoint
        # Format: wss://fstream.binance.com/ws/<streamName>
        if len(self.streams) == 1:
            # Single stream connection
            ws_url = f"wss://fstream.binance.com/ws/{self.streams[0]}"
        else:
            # Multiple streams (for backwards compatibility)
            streams_path = '/'.join(self.streams)
            ws_url = f"{self.url}?streams={streams_path}"
        
        logger.info("Connecting to WebSocket", url=ws_url[:50] + "...")
        
        try:
            self.websocket = await websockets.connect(
                ws_url,
                ping_interval=20,  # Let websockets library handle ping/pong automatically
                ping_timeout=self.ping_timeout,
                close_timeout=self.config.get('close_timeout_sec', 10),
                max_size=2**20,  # 1MB max message size
                max_queue=self.config.get('max_queue_size', 200000)
            )
            
            self.connection_start_time = time.time()
            self.reconnect_attempts = 0
            logger.info("WebSocket connected successfully")
            
        except Exception as e:
            logger.error("Failed to connect to WebSocket", error=str(e))
            raise
            
    async def disconnect(self) -> None:
        """Disconnect from WebSocket"""
        if self.websocket:
            try:
                await self.websocket.close()
                logger.info("WebSocket disconnected")
            except Exception as e:
                logger.warning("Error during disconnect", error=str(e))
            finally:
                self.websocket = None
                
    async def send_pong(self) -> None:
        """Send pong frame to keep connection alive"""
        # Binance doesn't require manual pong frames - the websockets library handles this automatically
        # We'll just update the timestamp
        self.last_ping_time = time.time()
        logger.debug("Heartbeat updated")
                
    async def heartbeat_task(self) -> None:
        """Heartbeat task to keep connection alive"""
        while self.running:
            try:
                await asyncio.sleep(self.heartbeat_interval)
                
                if self.websocket and self.is_connected():
                    await self.send_pong()
                else:
                    logger.warning("WebSocket not connected during heartbeat")
                    
            except Exception as e:
                logger.error("Heartbeat error", error=str(e))
                
    async def receive_messages(self) -> None:
        """Receive and process messages"""
        while self.running:
            try:
                if not self.websocket or not self.is_connected():
                    logger.warning("WebSocket not connected")
                    await self.reconnect()
                    continue
                    
                # Receive message with timeout
                try:
                    message = await asyncio.wait_for(
                        self.websocket.recv(),
                        timeout=self.ping_timeout
                    )
                except asyncio.TimeoutError:
                    logger.warning("Receive timeout, reconnecting")
                    await self.reconnect()
                    continue
                    
                # Parse message
                try:
                    data = json.loads(message)
                except json.JSONDecodeError as e:
                    logger.error("Failed to parse message", 
                               message=message[:100], 
                               error=str(e))
                    continue
                    
                # Handle message
                if self.message_handler:
                    try:
                        await self.message_handler(data)
                    except Exception as e:
                        logger.error("Message handler error", 
                                   error=str(e),
                                   data_type=data.get('stream') if isinstance(data, dict) else None)
                        
            except websockets.ConnectionClosed as e:
                logger.warning("Connection closed", code=e.code, reason=e.reason)
                await self.reconnect()
                
            except Exception as e:
                logger.error("Receive error", error=str(e))
                await asyncio.sleep(1)
                
    async def reconnect(self) -> None:
        """Reconnect to WebSocket with backoff"""
        if self.websocket:
            await self.disconnect()
            
        backoff_ms = self.reconnect_config.get('backoff_ms', [500, 1000, 2000, 5000, 10000])
        max_attempts = self.reconnect_config.get('max_attempts', -1)
        
        if max_attempts > 0 and self.reconnect_attempts >= max_attempts:
            logger.error("Max reconnection attempts reached")
            self.running = False
            return
            
        # Calculate backoff time
        backoff_index = min(self.reconnect_attempts, len(backoff_ms) - 1)
        wait_time = backoff_ms[backoff_index] / 1000.0
        
        logger.info("Reconnecting", 
                   attempt=self.reconnect_attempts + 1,
                   wait_time=wait_time)
        
        await asyncio.sleep(wait_time)
        
        try:
            await self.connect()
            self.reconnect_attempts = 0
        except Exception as e:
            logger.error("Reconnection failed", error=str(e))
            self.reconnect_attempts += 1
            
    async def run(self) -> None:
        """Run WebSocket client"""
        self.running = True
        
        try:
            # Connect
            await self.connect()
            
            # Start heartbeat task
            heartbeat = asyncio.create_task(self.heartbeat_task())
            
            # Receive messages
            await self.receive_messages()
            
        except Exception as e:
            logger.error("WebSocket client error", error=str(e))
            
        finally:
            self.running = False
            
            # Cancel heartbeat
            if 'heartbeat' in locals():
                heartbeat.cancel()
                try:
                    await heartbeat
                except asyncio.CancelledError:
                    pass
                    
            # Disconnect
            await self.disconnect()
            
    async def stop(self) -> None:
        """Stop WebSocket client"""
        logger.info("Stopping WebSocket client")
        self.running = False
        await self.disconnect()
        
    def is_connected(self) -> bool:
        """Check if WebSocket is connected
        
        Returns:
            True if connected, False otherwise
        """
        if self.websocket is None:
            return False
        # Check for websockets library connection state
        try:
            # For websockets library, check state attribute
            if hasattr(self.websocket, 'state'):
                import websockets
                return self.websocket.state == websockets.protocol.State.OPEN
            # Fallback to closed attribute if available
            elif hasattr(self.websocket, 'closed'):
                return not self.websocket.closed
            else:
                return False
        except:
            return False
    
    def get_uptime(self) -> float:
        """Get connection uptime in seconds
        
        Returns:
            Uptime in seconds
        """
        if self.connection_start_time > 0:
            return time.time() - self.connection_start_time
        return 0.0