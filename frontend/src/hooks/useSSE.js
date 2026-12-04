import { useState, useRef, useCallback, useEffect } from 'react';
import { api } from '../lib/api';

/**
 * Custom hook for consuming Server-Sent Events (SSE) from the backend.
 */
export function useSSE() {
  const [events, setEvents] = useState([]);
  const [isConnected, setIsConnected] = useState(false);
  const [isDone, setIsDone] = useState(false);
  const [error, setError] = useState(null);
  const eventSourceRef = useRef(null);

  const connect = useCallback((jobId) => {
    // Close any existing connection
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }

    setEvents([]);
    setIsDone(false);
    setError(null);
    setIsConnected(true);

    const url = api.streamUrl(jobId);
    const eventSource = new EventSource(url);
    eventSourceRef.current = eventSource;

    eventSource.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);

        if (data.type === 'done') {
          setIsDone(true);
          setIsConnected(false);
          eventSource.close();
          return;
        }

        if (data.type === 'error') {
          setError(data.detail || 'Unknown error');
          setIsConnected(false);
          eventSource.close();
          return;
        }

        if (data.type === 'heartbeat') {
          return; // Ignore heartbeats
        }

        // Regular trace event
        setEvents((prev) => [...prev, data]);
      } catch (e) {
        console.error('SSE parse error:', e);
      }
    };

    eventSource.onerror = () => {
      setIsConnected(false);
      setError('Connection lost');
      eventSource.close();
    };
  }, []);

  const disconnect = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    setIsConnected(false);
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
      }
    };
  }, []);

  return {
    events,
    isConnected,
    isDone,
    error,
    connect,
    disconnect,
  };
}
