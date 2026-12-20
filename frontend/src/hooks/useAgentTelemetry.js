import { useState, useEffect, useCallback } from 'react';
import { api } from '../services/api';

/**
 * Custom hook to manage agent telemetry, health data, runtime truth,
 * vault counts, and agent permission confirmations.
 */
export function useAgentTelemetry(activeChatId, onCancelOperation) {
  const [healthData, setHealthData] = useState(null);
  const [runtimeTruth, setRuntimeTruth] = useState(null);
  const [knowledgeDocCount, setKnowledgeDocCount] = useState(null);
  const [memoryCount, setMemoryCount] = useState(null);
  const [pendingConfirmation, setPendingConfirmation] = useState(null);
  const [agentTelemetry, setAgentTelemetry] = useState({
    state: 'IDLE',
    current_action: null,
    pending_confirmation: null,
    dry_run: false,
  });

  const loadHealth = useCallback(async () => {
    try {
      const [data, rTruth] = await Promise.all([
        api.getHealth(),
        api.getRuntimeTruth(activeChatId),
      ]);
      setHealthData(data);
      if (rTruth) {
        setRuntimeTruth(rTruth);
      } else if (data?.runtime_truth) {
        setRuntimeTruth(data.runtime_truth);
      }
    } catch (err) {
      console.warn('Failed to load health or runtime truth:', err);
    }
  }, [activeChatId]);

  const loadKnowledgeCount = useCallback(async () => {
    try {
      const data = await api.getKnowledgeDocuments();
      setKnowledgeDocCount(data.count ?? data.documents?.length ?? null);
    } catch (err) {
      console.warn('Failed to load knowledge count:', err);
    }
  }, []);

  const loadMemoryCount = useCallback(async () => {
    try {
      const data = await api.getMemoryStatus();
      setMemoryCount(data.total_memories ?? null);
    } catch (err) {
      console.warn('Failed to load memory count:', err);
    }
  }, []);

  // Initial load
  useEffect(() => {
    loadHealth();
    loadKnowledgeCount();
    loadMemoryCount();
  }, [loadHealth, loadKnowledgeCount, loadMemoryCount]);

  // Periodic polling for computer agent state & pending confirmation requests
  useEffect(() => {
    let isMounted = true;
    const pollAgent = async () => {
      try {
        const st = await api.getAgentState();
        if (!isMounted) return;
        setAgentTelemetry(st);
        if (st.pending_confirmation) {
          setPendingConfirmation(st.pending_confirmation);
        } else {
          setPendingConfirmation(null);
        }
      } catch {
        // ignore network hiccups
      }
    };

    pollAgent();
    const interval = setInterval(pollAgent, 2000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  const handleEmergencyStop = useCallback(async () => {
    try {
      await api.stopAgent();
      if (onCancelOperation) onCancelOperation();
      const st = await api.getAgentState();
      setAgentTelemetry(st);
    } catch (err) {
      console.error('Failed to emergency stop agent:', err);
    }
  }, [onCancelOperation]);

  const handleConfirmDecision = useCallback(async (confirmationId, decision, taskId = null) => {
    setPendingConfirmation(null);
    try {
      await api.confirmAction(confirmationId, decision, taskId);
      const st = await api.getAgentState();
      setAgentTelemetry(st);
    } catch (err) {
      console.error('Failed to submit confirmation decision:', err);
    }
  }, []);

  return {
    healthData,
    runtimeTruth,
    knowledgeDocCount,
    setKnowledgeDocCount,
    memoryCount,
    setMemoryCount,
    pendingConfirmation,
    agentTelemetry,
    loadHealth,
    loadKnowledgeCount,
    loadMemoryCount,
    handleEmergencyStop,
    handleConfirmDecision,
  };
}
