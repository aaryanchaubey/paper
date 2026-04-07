import { useRealtimeStore } from '@/store/useRealtimeStore';
import { useAppStore } from '@/store/useAppStore';

class WebSocketManager {
    private ws: WebSocket | null = null;
    private reconnectAttempts = 0;
    private maxReconnects = 10;
    private reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    connect() {
        if (this.ws?.readyState === WebSocket.OPEN) return;
        try {
            this.ws = new WebSocket('ws://localhost:8000/ws');

            this.ws.onopen = () => {
                this.reconnectAttempts = 0;
                useAppStore.getState().setConnected(true);
            };

            this.ws.onmessage = (event) => {
                try {
                    const { event: type, data } = JSON.parse(event.data);
                    useRealtimeStore.getState().handleWsMessage(type, data);
                } catch {
                    // ignore malformed messages
                }
            };

            this.ws.onclose = () => {
                useAppStore.getState().setConnected(false);
                if (this.reconnectAttempts < this.maxReconnects) {
                    const delay = Math.min(1000 * 2 ** this.reconnectAttempts, 30000);
                    this.reconnectTimer = setTimeout(() => {
                        this.reconnectAttempts++;
                        this.connect();
                    }, delay);
                }
            };

            this.ws.onerror = () => {
                this.ws?.close();
            };
        } catch {
            // WebSocket not available or server down
        }
    }

    disconnect() {
        if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
        this.ws?.close();
        this.ws = null;
        this.reconnectAttempts = this.maxReconnects; // prevent reconnect
    }

    send(data: object) {
        if (this.ws?.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify(data));
        }
    }
}

export const wsManager = new WebSocketManager();
