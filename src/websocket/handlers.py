"""WebSocket message handlers"""

import time
from typing import Dict, Any, Optional
from decimal import Decimal
import structlog

logger = structlog.get_logger(__name__)


class MessageHandler:
    """Handles WebSocket messages"""
    
    def __init__(self):
        """Initialize message handler"""
        self.stats = {
            'messages_received': 0,
            'messages_processed': 0,
            'messages_error': 0,
            'last_message_time': 0
        }
        
    async def handle(self, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Handle incoming message
        
        Args:
            data: Raw message data
            
        Returns:
            Processed message or None
        """
        self.stats['messages_received'] += 1
        self.stats['last_message_time'] = time.time()
        
        try:
            # Check if it's a wrapped stream message (multi-stream format)
            if 'stream' in data and 'data' in data:
                stream = data['stream']
                stream_data = data['data']
                
                # Determine message type
                if '@aggTrade' in stream:
                    return self.handle_agg_trade(stream, stream_data)
                elif '@bookTicker' in stream:
                    return self.handle_book_ticker(stream, stream_data)
                else:
                    logger.debug("Unknown stream type", stream=stream)
                    return None
                    
            # Check if it's a direct message (single stream format)
            elif 'e' in data:
                event_type = data['e']
                
                if event_type == 'aggTrade':
                    # Extract symbol from the data
                    symbol = data.get('s', 'UNKNOWN')
                    stream = f"{symbol.lower()}@aggTrade"
                    return self.handle_agg_trade(stream, data)
                elif event_type == 'bookTicker':
                    # Extract symbol from the data
                    symbol = data.get('s', 'UNKNOWN')
                    stream = f"{symbol.lower()}@bookTicker"
                    return self.handle_book_ticker(stream, data)
                else:
                    logger.debug("Unknown event type", event_type=event_type)
                    return None
            else:
                logger.warning("Invalid message format", data=data)
                self.stats['messages_error'] += 1
                return None
                
        except Exception as e:
            logger.error("Error handling message", error=str(e), data=data)
            self.stats['messages_error'] += 1
            return None
            
    def handle_agg_trade(self, stream: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle aggregate trade message
        
        Args:
            stream: Stream name
            data: Trade data
            
        Returns:
            Processed trade data
        """
        try:
            # Extract symbol from stream name
            symbol = stream.split('@')[0].upper()
            
            # Parse trade data
            trade = {
                'type': 'aggTrade',
                'symbol': symbol,
                'event_time': data['E'],  # Event time
                'trade_time': data['T'],  # Trade time
                'price': Decimal(data['p']),
                'quantity': Decimal(data['q']),
                'is_buyer_maker': data['m'],  # True = sell, False = buy
                'first_trade_id': data['f'],
                'last_trade_id': data['l'],
                'agg_trade_id': data['a']
            }
            
            self.stats['messages_processed'] += 1
            return trade
            
        except (KeyError, ValueError) as e:
            logger.error("Failed to parse aggTrade", 
                        error=str(e), 
                        stream=stream,
                        data=data)
            self.stats['messages_error'] += 1
            return None
            
    def handle_book_ticker(self, stream: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle book ticker message
        
        Args:
            stream: Stream name
            data: Book ticker data
            
        Returns:
            Processed book ticker data
        """
        try:
            # Extract symbol from stream name
            symbol = stream.split('@')[0].upper()
            
            # Parse book ticker data
            book = {
                'type': 'bookTicker',
                'symbol': symbol,
                'event_time': data.get('E', time.time() * 1000),
                'update_id': data['u'],
                'bid_price': Decimal(data['b']),
                'bid_qty': Decimal(data['B']),
                'ask_price': Decimal(data['a']),
                'ask_qty': Decimal(data['A'])
            }
            
            self.stats['messages_processed'] += 1
            return book
            
        except (KeyError, ValueError) as e:
            logger.error("Failed to parse bookTicker",
                        error=str(e),
                        stream=stream,
                        data=data)
            self.stats['messages_error'] += 1
            return None
            
    def get_stats(self) -> Dict[str, Any]:
        """Get handler statistics
        
        Returns:
            Statistics dictionary
        """
        return self.stats.copy()
        
    def reset_stats(self) -> None:
        """Reset statistics"""
        self.stats = {
            'messages_received': 0,
            'messages_processed': 0,
            'messages_error': 0,
            'last_message_time': 0
        }