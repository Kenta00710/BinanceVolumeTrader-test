"""WebSocket connection manager"""

import asyncio
from typing import Dict, List, Any, Optional
import structlog
from .client import WebSocketClient

logger = structlog.get_logger(__name__)


class ConnectionManager:
    """Manages multiple WebSocket connections"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize connection manager
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.clients: Dict[str, WebSocketClient] = {}
        self.tasks: Dict[str, asyncio.Task] = {}
        self.message_queue: asyncio.Queue = asyncio.Queue(
            maxsize=config.get('websocket', {}).get('max_queue_size', 200000)
        )
        self.running = False
        
    def create_streams(self, symbols: List[str]) -> Dict[str, List[str]]:
        """Create stream configurations for symbols
        
        Args:
            symbols: List of trading symbols
            
        Returns:
            Dictionary of client_id to streams
        """
        client_streams = {}
        
        # Create separate client for each symbol (single stream per connection)
        for i, symbol in enumerate(symbols):
            symbol_lower = symbol.lower()
            
            # Create client for aggTrade stream
            client_id = f"client_{symbol}_agg"
            client_streams[client_id] = [f"{symbol_lower}@aggTrade"]
            
            # If using book prices, create separate client for bookTicker
            if self.config.get('measurement', {}).get('price_type', 'book_mid').startswith('book'):
                client_id_book = f"client_{symbol}_book"
                client_streams[client_id_book] = [f"{symbol_lower}@bookTicker"]
                
        return client_streams
    
    async def start(self, symbols: List[str]) -> None:
        """Start WebSocket connections for symbols
        
        Args:
            symbols: List of trading symbols
        """
        logger.info("Starting connection manager", symbols=symbols)
        
        # Create stream configurations
        client_streams = self.create_streams(symbols)
        
        # Create and start clients
        for client_id, streams in client_streams.items():
            client = WebSocketClient(self.config.get('websocket', {}))
            client.set_streams(streams)
            client.set_message_handler(self.handle_message)
            
            self.clients[client_id] = client
            
            # Start client task
            task = asyncio.create_task(
                self.run_client(client_id, client),
                name=f"ws_{client_id}"
            )
            self.tasks[client_id] = task
            
        self.running = True
        logger.info("Connection manager started", 
                   num_clients=len(self.clients),
                   total_streams=sum(len(s) for s in client_streams.values()))
        
    async def run_client(self, client_id: str, client: WebSocketClient) -> None:
        """Run a WebSocket client
        
        Args:
            client_id: Client identifier
            client: WebSocket client instance
        """
        logger.info("Starting WebSocket client", client_id=client_id)
        
        while self.running:
            try:
                await client.run()
            except Exception as e:
                logger.error("Client error", 
                           client_id=client_id,
                           error=str(e))
                
                if self.running:
                    logger.info("Restarting client", client_id=client_id)
                    await asyncio.sleep(5)
                else:
                    break
                    
    async def handle_message(self, data: Dict[str, Any]) -> None:
        """Handle incoming WebSocket message
        
        Args:
            data: Message data
        """
        try:
            # Add to queue for processing
            await self.message_queue.put(data)
            
        except asyncio.QueueFull:
            logger.error("Message queue full, dropping message",
                        stream=data.get('stream'))
            
    async def get_message(self, timeout: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """Get message from queue
        
        Args:
            timeout: Timeout in seconds
            
        Returns:
            Message data or None
        """
        try:
            if timeout:
                return await asyncio.wait_for(
                    self.message_queue.get(),
                    timeout=timeout
                )
            else:
                return await self.message_queue.get()
        except asyncio.TimeoutError:
            return None
            
    async def stop(self) -> None:
        """Stop all WebSocket connections"""
        logger.info("Stopping connection manager")
        self.running = False
        
        # Stop all clients
        for client_id, client in self.clients.items():
            try:
                await client.stop()
            except Exception as e:
                logger.error("Error stopping client",
                           client_id=client_id,
                           error=str(e))
                
        # Cancel all tasks (copy items to avoid iteration issues)
        tasks_to_cancel = list(self.tasks.items())
        for client_id, task in tasks_to_cancel:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.error("Error cancelling task",
                           client_id=client_id,
                           error=str(e))
                
        self.clients.clear()
        self.tasks.clear()
        
        logger.info("Connection manager stopped")
        
    def get_status(self) -> Dict[str, Any]:
        """Get connection status
        
        Returns:
            Status dictionary
        """
        return {
            'running': self.running,
            'clients': {
                client_id: {
                    'connected': client.is_connected(),
                    'uptime': client.get_uptime(),
                    'reconnect_attempts': client.reconnect_attempts,
                    'streams': client.streams
                }
                for client_id, client in self.clients.items()
            },
            'queue_size': self.message_queue.qsize(),
            'queue_maxsize': self.message_queue.maxsize
        }
        
    def is_healthy(self) -> bool:
        """Check if connection manager is healthy
        
        Returns:
            True if healthy, False otherwise
        """
        if not self.running:
            return False
            
        # Check if at least half of clients are connected
        connected_count = sum(
            1 for client in self.clients.values() 
            if client.is_connected()
        )
        
        if len(self.clients) > 0:
            connection_ratio = connected_count / len(self.clients)
            if connection_ratio < 0.5:
                return False
                
        # Check queue utilization
        if self.message_queue.maxsize > 0:
            queue_utilization = self.message_queue.qsize() / self.message_queue.maxsize
            if queue_utilization > 0.9:
                return False
                
        return True