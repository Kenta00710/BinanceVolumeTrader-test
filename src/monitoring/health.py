"""Health check module"""

import json
import time
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from aiohttp import web
import structlog

logger = structlog.get_logger(__name__)


class HealthCheck:
    """Health check service"""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize health check
        
        Args:
            config: Configuration dictionary
        """
        self.config = config
        self.port = config.get('monitoring', {}).get('health_check_port', 9109)
        self.app_state: Optional[AppState] = None
        self.app: Optional[web.Application] = None
        self.runner: Optional[web.AppRunner] = None
        
    def set_app_state(self, app_state: 'AppState') -> None:
        """Set application state reference
        
        Args:
            app_state: Application state object
        """
        self.app_state = app_state
        
    async def start(self) -> None:
        """Start health check HTTP server"""
        self.app = web.Application()
        self.app.router.add_get('/health', self.health_handler)
        self.app.router.add_get('/ready', self.ready_handler)
        self.app.router.add_get('/metrics', self.metrics_handler)
        
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        
        site = web.TCPSite(self.runner, '0.0.0.0', self.port)
        await site.start()
        
        logger.info("Health check server started", port=self.port)
        
    async def stop(self) -> None:
        """Stop health check server"""
        if self.runner:
            await self.runner.cleanup()
            logger.info("Health check server stopped")
            
    async def health_handler(self, request: web.Request) -> web.Response:
        """Health check endpoint handler
        
        Args:
            request: HTTP request
            
        Returns:
            HTTP response
        """
        try:
            health_data = self._get_health_data()
            
            if health_data['status'] == 'unhealthy':
                return web.Response(
                    text=json.dumps(health_data, indent=2),
                    status=503,
                    content_type='application/json'
                )
            else:
                return web.Response(
                    text=json.dumps(health_data, indent=2),
                    content_type='application/json'
                )
                
        except Exception as e:
            logger.error("Health check error", error=str(e))
            
            error_data = {
                'status': 'error',
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'error': str(e)
            }
            
            return web.Response(
                text=json.dumps(error_data, indent=2),
                status=500,
                content_type='application/json'
            )
            
    async def ready_handler(self, request: web.Request) -> web.Response:
        """Readiness check endpoint handler
        
        Args:
            request: HTTP request
            
        Returns:
            HTTP response
        """
        if self._is_ready():
            return web.Response(text='Ready', status=200)
        else:
            return web.Response(text='Not Ready', status=503)
            
    async def metrics_handler(self, request: web.Request) -> web.Response:
        """Metrics endpoint handler
        
        Args:
            request: HTTP request
            
        Returns:
            HTTP response
        """
        if not self.app_state:
            return web.Response(
                text=json.dumps({'error': 'No app state available'}),
                status=503,
                content_type='application/json'
            )
            
        metrics = self.app_state.get_metrics()
        
        return web.Response(
            text=json.dumps(metrics, indent=2, default=str),
            content_type='application/json'
        )
        
    def _get_health_data(self) -> Dict[str, Any]:
        """Get health check data
        
        Returns:
            Health data dictionary
        """
        if not self.app_state:
            return {
                'status': 'unknown',
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'message': 'No application state available'
            }
            
        health_data = {
            'status': 'healthy',
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'version': '1.0.0',
            'uptime_seconds': self.app_state.get_uptime(),
            'checks': {}
        }
        
        # Check WebSocket connections
        conn_status = self.app_state.get_connection_status()
        connected_count = sum(1 for s in conn_status.values() if s.get('connected'))
        total_count = len(conn_status)
        
        health_data['checks']['websocket'] = {
            'status': 'healthy' if connected_count > total_count * 0.5 else 'unhealthy',
            'connected': connected_count,
            'total': total_count,
            'details': conn_status
        }
        
        # Check processing metrics
        processing = self.app_state.get_processing_stats()
        avg_latency = processing.get('avg_latency_ms', 0)
        max_latency_threshold = self.config.get('monitoring', {}).get('alerts', {}).get('max_processing_latency_ms', 50)
        
        health_data['checks']['processing'] = {
            'status': 'healthy' if avg_latency < max_latency_threshold else 'unhealthy',
            'avg_latency_ms': avg_latency,
            'threshold_ms': max_latency_threshold,
            'windows_processed': processing.get('windows_processed', 0),
            'triggers_detected': processing.get('triggers_detected', 0)
        }
        
        # Check queue utilization
        queue_info = self.app_state.get_queue_info()
        queue_util = queue_info.get('utilization', 0)
        max_queue_util = self.config.get('monitoring', {}).get('alerts', {}).get('max_queue_utilization', 0.8)
        
        health_data['checks']['queue'] = {
            'status': 'healthy' if queue_util < max_queue_util else 'unhealthy',
            'size': queue_info.get('size', 0),
            'maxsize': queue_info.get('maxsize', 0),
            'utilization': queue_util
        }
        
        # Check event rate
        event_rate = self.app_state.get_event_rate()
        min_event_rate = self.config.get('monitoring', {}).get('alerts', {}).get('min_events_per_sec', 10)
        
        health_data['checks']['event_rate'] = {
            'status': 'healthy' if event_rate >= min_event_rate else 'unhealthy',
            'current_rate': event_rate,
            'min_rate': min_event_rate
        }
        
        # Determine overall status
        unhealthy_checks = [
            check for check in health_data['checks'].values()
            if check['status'] == 'unhealthy'
        ]
        
        if unhealthy_checks:
            health_data['status'] = 'unhealthy'
            health_data['unhealthy_checks'] = len(unhealthy_checks)
            
        return health_data
    
    def _is_ready(self) -> bool:
        """Check if application is ready
        
        Returns:
            True if ready, False otherwise
        """
        if not self.app_state:
            return False
            
        # Check if at least one connection is active
        conn_status = self.app_state.get_connection_status()
        if not any(s.get('connected') for s in conn_status.values()):
            return False
            
        # Check if processing is running
        if not self.app_state.is_running():
            return False
            
        return True
    
    def _is_healthy(self) -> bool:
        """Check if application is healthy
        
        Returns:
            True if healthy, False otherwise
        """
        health_data = self._get_health_data()
        return health_data['status'] == 'healthy'


class AppState:
    """Application state container"""
    
    def __init__(self):
        """Initialize application state"""
        self.start_time = time.time()
        self.running = False
        self.connections: Dict[str, Dict[str, Any]] = {}
        self.processing_stats: Dict[str, Any] = {}
        self.queue_info: Dict[str, Any] = {}
        self.event_count = 0
        self.last_event_time = 0
        
    def get_uptime(self) -> float:
        """Get uptime in seconds"""
        return time.time() - self.start_time
        
    def is_running(self) -> bool:
        """Check if application is running"""
        return self.running
        
    def set_running(self, running: bool) -> None:
        """Set running state"""
        self.running = running
        
    def update_connection(self, symbol: str, connected: bool, **kwargs) -> None:
        """Update connection status"""
        if symbol not in self.connections:
            self.connections[symbol] = {}
        self.connections[symbol].update({
            'connected': connected,
            'last_update': time.time(),
            **kwargs
        })
        
    def get_connection_status(self) -> Dict[str, Dict[str, Any]]:
        """Get connection status"""
        return self.connections.copy()
        
    def update_processing_stats(self, **kwargs) -> None:
        """Update processing statistics"""
        self.processing_stats.update(kwargs)
        
    def get_processing_stats(self) -> Dict[str, Any]:
        """Get processing statistics"""
        return self.processing_stats.copy()
        
    def update_queue_info(self, size: int, maxsize: int) -> None:
        """Update queue information"""
        self.queue_info = {
            'size': size,
            'maxsize': maxsize,
            'utilization': size / maxsize if maxsize > 0 else 0
        }
        
    def get_queue_info(self) -> Dict[str, Any]:
        """Get queue information"""
        return self.queue_info.copy()
        
    def record_event(self) -> None:
        """Record an event"""
        self.event_count += 1
        self.last_event_time = time.time()
        
    def get_event_rate(self) -> float:
        """Get event rate per second"""
        if self.last_event_time == 0:
            return 0.0
            
        time_since_last = time.time() - self.last_event_time
        if time_since_last > 60:  # No events in last minute
            return 0.0
            
        uptime = self.get_uptime()
        if uptime > 0:
            return self.event_count / uptime
            
        return 0.0
        
    def get_metrics(self) -> Dict[str, Any]:
        """Get all metrics"""
        return {
            'uptime_seconds': self.get_uptime(),
            'running': self.running,
            'connections': self.connections,
            'processing': self.processing_stats,
            'queue': self.queue_info,
            'events': {
                'total': self.event_count,
                'rate_per_sec': self.get_event_rate(),
                'last_event_time': self.last_event_time
            }
        }