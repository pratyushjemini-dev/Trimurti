import React, { useState, useEffect, useCallback, useRef } from 'react';
import LeftSidebar from './components/sidebar/LeftSidebar';
import ChatContainer from './components/chat/ChatContainer';
import RightSidebar from './components/hud/RightSidebar';
import KnowledgeBaseModal from './components/knowledge/KnowledgeBaseModal';
import SmritiMemoryModal from './components/knowledge/SmritiMemoryModal';
import VoiceSettingsModal from './components/chat/VoiceSettingsModal';
import AgentPermissionModal from './components/agent/AgentPermissionModal';
import AgentToolsModal from './components/agent/AgentToolsModal';
import { api } from './services/api';
import { vaaniService } from './services/voice';
import { useAgentTelemetry } from './hooks/useAgentTelemetry';
import { useChatSessions } from './hooks/useChatSessions';

export default function App() {
  const [isSending, setIsSending] = useState(false);
  const [isLeftSidebarOpen, setIsLeftSidebarOpen] = useState(false);
  const [isRightPanelOpen, setIsRightPanelOpen] = useState(() => {
    if (typeof window !== 'undefined') {
      return window.innerWidth >= 1200;
    }
    return true;
  });
  const [draftPrompt, setDraftPrompt] = useState('');
  const [isKnowledgeModalOpen, setIsKnowledgeModalOpen] = useState(false);
  const [isMemoryModalOpen, setIsMemoryModalOpen] = useState(false);
  const [isAgentToolsModalOpen, setIsAgentToolsModalOpen] = useState(false);
  const [isVoiceMode, setIsVoiceMode] = useState(false);
  const [voiceState, setVoiceState] = useState('IDLE');
  const [isDryRun, setIsDryRun] = useState(false);

  // Turn-Taking & Cancellation State
  // 'IDLE' | 'LISTENING' | 'THINKING' | 'TOOL_EXECUTION' | 'GENERATING' | 'SPEAKING' | 'ERROR' | 'CANCELLED'
  const [interactionState, setInteractionState] = useState('IDLE');
  const [currentTool, setCurrentTool] = useState(null);
  const [isVoiceSettingsOpen, setIsVoiceSettingsOpen] = useState(false);
  const abortControllerRef = useRef(null);

  // Immediate interruption and cancellation of any ongoing operation
  const handleCancelOperation = useCallback(() => {
    if (abortControllerRef.current) {
      try {
        abortControllerRef.current.abort();
      } catch (e) {
        // ignore
      }
      abortControllerRef.current = null;
    }

    vaaniService.halt();

    setIsSending(false);
    setCurrentTool(null);
    setInteractionState('CANCELLED');

    setTimeout(() => {
      setInteractionState('IDLE');
    }, 1200);
  }, []);

  // Chat sessions state hook
  const {
    chats,
    activeChatId,
    setActiveChatId,
    activeChat,
    messages,
    setMessages,
    lastTelemetry,
    setLastTelemetry,
    loadChats,
    handleSelectChat,
    handleNewChat: createNewChat,
    handleDeleteChat,
  } = useChatSessions();

  // Telemetry & agent state hook
  const {
    healthData,
    runtimeTruth,
    knowledgeDocCount,
    setKnowledgeDocCount,
    memoryCount,
    setMemoryCount,
    pendingConfirmation,
    agentTelemetry,
    loadHealth,
    handleEmergencyStop,
    handleConfirmDecision,
  } = useAgentTelemetry(activeChatId, handleCancelOperation);

  // Subscribe to Vāṇī Voice State
  useEffect(() => {
    const unsub = vaaniService.onStateChange((st) => {
      setVoiceState(st);
      if (st === 'LISTENING') {
        setInteractionState('LISTENING');
      } else if (st === 'SPEAKING') {
        setInteractionState('SPEAKING');
      } else if (st === 'IDLE' && !isSending) {
        setInteractionState('IDLE');
      }
    });
    return () => unsub();
  }, [isSending]);

  // Initial saved voice settings
  useEffect(() => {
    const settings = vaaniService.getSettings();
    if (settings?.voiceMode) {
      setIsVoiceMode(true);
    }
  }, []);

  const handleNewChat = useCallback(async () => {
    await createNewChat();
    setDraftPrompt('');
  }, [createNewChat]);

  const handleSelectPrompt = useCallback((promptText) => {
    setDraftPrompt(promptText);
  }, []);

  const handleClearDraftPrompt = useCallback(() => {
    setDraftPrompt('');
  }, []);

  const handleToggleLeftSidebar = useCallback(() => {
    setIsLeftSidebarOpen((prev) => !prev);
  }, []);

  const handleToggleRightPanel = useCallback(() => {
    setIsRightPanelOpen((prev) => !prev);
  }, []);

  const handleToggleVoiceMode = useCallback(() => {
    setIsVoiceMode((prev) => {
      const next = !prev;
      vaaniService.saveSettings({ voiceMode: next });
      if (!next) {
        vaaniService.stopSpeaking();
        vaaniService.stopListening();
        setInteractionState('IDLE');
      }
      return next;
    });
  }, []);

  const handleSendMessage = async (content) => {
    vaaniService.stopSpeaking();

    let currentChatId = activeChatId;

    const tempUserMsg = {
      id: `usr-${Date.now()}`,
      role: 'user',
      content,
      created_at: new Date().toISOString(),
    };

    const tempAstId = `ast-${Date.now()}`;
    const tempAstMsg = {
      id: tempAstId,
      role: 'assistant',
      content: '',
      isStreaming: true,
      created_at: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, tempUserMsg, tempAstMsg]);
    setIsSending(true);
    setInteractionState('THINKING');
    setCurrentTool(null);

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    let streamedText = '';
    let streamSucceeded = false;
    let finalDonePayload = null;

    try {
      await api.streamChat(
        content,
        currentChatId,
        null,
        null,
        isVoiceMode,
        (evt) => {
          if (!evt) return;
          if (evt.event === 'session') {
            if (!currentChatId && evt.chat_id) {
              currentChatId = evt.chat_id;
              setActiveChatId(evt.chat_id);
              localStorage.setItem('narad_active_chat_id', evt.chat_id);
            }
          } else if (evt.event === 'thinking') {
            setInteractionState('THINKING');
          } else if (evt.event === 'tool_execution') {
            setInteractionState('TOOL_EXECUTION');
            const tools = evt.tools || [];
            if (tools.length > 0) {
              setCurrentTool(tools[0].tool_name || tools[0].name || tools[0].tool || 'kriya');
            }
          } else if (evt.event === 'token') {
            streamSucceeded = true;
            setInteractionState('GENERATING');
            streamedText += evt.token || '';
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAstId ? { ...m, content: streamedText, isStreaming: true } : m
              )
            );
          } else if (evt.event === 'done') {
            finalDonePayload = evt;
          } else if (evt.event === 'cancelled') {
            handleCancelOperation();
          } else if (evt.event === 'error') {
            throw new Error(evt.detail || 'Core generation error');
          }
        },
        controller.signal
      );

      // Finalize assistant response when stream completed successfully
      if (finalDonePayload || streamSucceeded) {
        const telemetryPayload = {
          provider: finalDonePayload?.provider || 'local',
          model: finalDonePayload?.model || 'narad',
          latency_ms: finalDonePayload?.latency_ms || 0,
          status: finalDonePayload?.status || 'success',
          fallback: finalDonePayload?.fallback || false,
          fallback_path: finalDonePayload?.fallback_path,
          fallback_reason: finalDonePayload?.fallback_reason,
          route_reason: finalDonePayload?.route_reason,
          tools_executed: finalDonePayload?.tools_executed || [],
        };
        setLastTelemetry(telemetryPayload);

        setMessages((prev) =>
          prev.map((m) =>
            m.id === tempAstId
              ? {
                  ...m,
                  content: streamedText,
                  isStreaming: false,
                  metadata_json: JSON.stringify(telemetryPayload),
                }
              : m
          )
        );

        const voiceSettings = vaaniService.getSettings();
        const shouldSpeak =
          (isVoiceMode || voiceSettings.autoSpeak) &&
          streamedText &&
          finalDonePayload?.status !== 'error' &&
          finalDonePayload?.status !== 'service_unavailable';

        if (shouldSpeak) {
          setInteractionState('SPEAKING');
          vaaniService.speak(streamedText, {
            onStart: () => setInteractionState('SPEAKING'),
            onEnd: () => setInteractionState('IDLE'),
            onError: () => setInteractionState('IDLE'),
          });
        } else {
          setInteractionState('IDLE');
        }

        loadChats();
        loadHealth();
        return;
      }

      // If streamChat ended without tokens or done payload, fall back to sendChat
      throw new Error('Stream finished prematurely without response tokens');
    } catch (streamErr) {
      if (streamErr.name === 'AbortError') {
        console.log('[NARAD] Directive cancelled by user.');
        handleCancelOperation();
        return;
      }

      // If we didn't receive any streamed tokens, try fallback to standard api.sendChat
      if (!streamSucceeded && !controller.signal.aborted) {
        console.warn('[NARAD] SSE stream unavailable, engaging standard fallback dispatch:', streamErr);
        try {
          const res = await api.sendChat(
            content,
            currentChatId,
            null,
            null,
            isVoiceMode,
            controller.signal
          );

          if (!currentChatId && res.chat_id) {
            currentChatId = res.chat_id;
            setActiveChatId(res.chat_id);
            localStorage.setItem('narad_active_chat_id', res.chat_id);
          }

          const executedTools = res.tools_executed || [];
          if (executedTools.length > 0) {
            setCurrentTool(executedTools[0].tool_name || executedTools[0].name || 'kriya');
          }

          const telemetryPayload = {
            provider: res.provider,
            model: res.model,
            latency_ms: res.latency_ms,
            status: res.status,
            fallback: res.fallback,
            fallback_path: res.fallback_path,
            fallback_reason: res.fallback_reason,
            route_reason: res.route_reason,
            tools_executed: res.tools_executed,
          };
          setLastTelemetry(telemetryPayload);

          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAstId
                ? res.assistant_message || {
                    id: tempAstId,
                    role: 'assistant',
                    content: res.response,
                    isStreaming: false,
                    metadata_json: JSON.stringify(telemetryPayload),
                    created_at: new Date().toISOString(),
                  }
                : m
            )
          );

          const voiceSettings = vaaniService.getSettings();
          const shouldSpeak =
            (isVoiceMode || voiceSettings.autoSpeak) &&
            res.response &&
            res.status !== 'error' &&
            res.status !== 'service_unavailable';

          if (shouldSpeak) {
            setInteractionState('SPEAKING');
            vaaniService.speak(res.response, {
              onStart: () => setInteractionState('SPEAKING'),
              onEnd: () => setInteractionState('IDLE'),
              onError: () => setInteractionState('IDLE'),
            });
          } else {
            setInteractionState('IDLE');
          }

          loadChats();
          loadHealth();
          return;
        } catch (fallbackErr) {
          if (fallbackErr.name === 'AbortError') {
            handleCancelOperation();
            return;
          }
          console.error('[NARAD] Fallback dispatch failed:', fallbackErr);
        }
      }

      // Display clean error state in assistant bubble
      console.error('Directive transmission failure:', streamErr);
      vaaniService.stopSpeaking();
      setInteractionState('ERROR');

      const errorPayload = {
        id: tempAstId,
        role: 'assistant',
        content: `⚠️ **NARAD Core Communication Failure:** ${streamErr.message || 'Unable to connect to local server.'}`,
        created_at: new Date().toISOString(),
        metadata_json: JSON.stringify({
          provider: 'error',
          model: 'none',
          status: 'error',
          latency_ms: 0,
        }),
      };

      setMessages((prev) =>
        prev.map((m) => (m.id === tempAstId ? errorPayload : m))
      );

      setTimeout(() => {
        setInteractionState('IDLE');
      }, 3000);
    } finally {
      setIsSending(false);
      abortControllerRef.current = null;
    }
  };

  const handleVoiceInteraction = async (audioBlob) => {
    vaaniService.stopSpeaking();

    let currentChatId = activeChatId;
    setIsSending(true);
    setInteractionState('PROCESSING');
    setCurrentTool(null);

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const res = await api.voiceInteract(
        audioBlob,
        currentChatId,
        null,
        null,
        controller.signal
      );

      if (!currentChatId && res.chat_id) {
        currentChatId = res.chat_id;
        setActiveChatId(res.chat_id);
        localStorage.setItem('narad_active_chat_id', res.chat_id);
      }

      const executedTools = res.tools_executed || [];
      if (executedTools.length > 0) {
        setCurrentTool(
          executedTools[0].tool_name || executedTools[0].name || executedTools[0].tool || 'kriya'
        );
      }

      const telemetryPayload = {
        provider: res.provider,
        model: res.model,
        latency_ms: Math.round((res.telemetry?.total_latency || 0) * 1000),
        status: 'success',
        tools_executed: res.tools_executed,
        stt_engine: res.telemetry?.stt_engine,
        stt_latency: res.telemetry?.stt_latency,
        llm_engine: res.telemetry?.llm_engine,
        llm_latency: res.telemetry?.llm_latency,
        tts_engine: res.telemetry?.tts_engine,
        tts_device: res.telemetry?.tts_device,
        tts_latency: res.telemetry?.tts_latency,
        total_latency: res.telemetry?.total_latency,
        detected_language: res.detected_language,
        device: res.telemetry?.device,
      };
      setLastTelemetry(telemetryPayload);

      setMessages((prev) => [
        ...prev,
        res.user_message || {
          id: `usr-${Date.now()}`,
          role: 'user',
          content: res.transcription,
          created_at: new Date().toISOString(),
        },
        res.assistant_message || {
          id: `ast-${Date.now()}`,
          role: 'assistant',
          content: res.response,
          metadata_json: JSON.stringify(telemetryPayload),
          created_at: new Date().toISOString(),
        },
      ]);

      if (res.audio_base64) {
        setInteractionState('SPEAKING');
        await vaaniService.playBase64Audio(res.audio_base64, res.audio_format || 'wav');
      } else {
        setInteractionState('IDLE');
      }

      loadChats();
      loadHealth();
    } catch (err) {
      if (err.name === 'AbortError') {
        handleCancelOperation();
        return;
      }
      console.error('Voice interaction failed:', err);
      vaaniService.stopSpeaking();
      setInteractionState('ERROR');
      setTimeout(() => setInteractionState('IDLE'), 3000);
    } finally {
      setIsSending(false);
      abortControllerRef.current = null;
    }
  };

  const activeModel = lastTelemetry?.model || healthData?.active_model || 'unknown';
  const activeProvider = lastTelemetry?.provider || healthData?.active_provider || 'unknown';

  return (
    <div className="flex h-[100dvh] w-full max-w-full bg-narad-bg overflow-hidden text-narad-text select-none font-sans relative">
      {/* Mobile Backdrops */}
      {isLeftSidebarOpen && (
        <div
          className="fixed inset-0 bg-black/60 backdrop-blur-sm z-40 md:hidden transition-opacity"
          onClick={() => setIsLeftSidebarOpen(false)}
          aria-hidden="true"
        />
      )}
      {isRightPanelOpen && (
        <div
          className="fixed inset-0 bg-black/60 backdrop-blur-sm z-40 lg:hidden transition-opacity"
          onClick={() => setIsRightPanelOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* 1. Left Sidebar */}
      <LeftSidebar
        chats={chats}
        activeChatId={activeChatId}
        onSelectChat={handleSelectChat}
        onNewChat={handleNewChat}
        onDeleteChat={handleDeleteChat}
        isHealthy={healthData?.status === 'online'}
        onOpenKnowledgeBase={() => setIsKnowledgeModalOpen(true)}
        knowledgeDocCount={knowledgeDocCount}
        onOpenSmritiMemory={() => setIsMemoryModalOpen(true)}
        memoryCount={memoryCount}
        onOpenAgentTools={() => setIsAgentToolsModalOpen(true)}
        onOpenSystemSettings={() => setIsVoiceSettingsOpen(true)}
        isOpen={isLeftSidebarOpen}
        onClose={() => setIsLeftSidebarOpen(false)}
      />

      {/* 2. Center Conversation Interface */}
      <main className="flex-1 h-full flex flex-col min-w-0 relative">
        <ChatContainer
          chat={activeChat}
          messages={messages}
          isSending={isSending}
          onSendMessage={handleSendMessage}
          onVoiceInteraction={handleVoiceInteraction}
          activeProvider={activeProvider}
          activeModel={activeModel}
          draftPrompt={draftPrompt}
          onSelectPrompt={handleSelectPrompt}
          onClearDraftPrompt={handleClearDraftPrompt}
          onToggleLeftSidebar={handleToggleLeftSidebar}
          isLeftSidebarOpen={isLeftSidebarOpen}
          onToggleRightPanel={handleToggleRightPanel}
          isRightPanelOpen={isRightPanelOpen}
          isVoiceMode={isVoiceMode}
          onToggleVoiceMode={handleToggleVoiceMode}
          interactionState={interactionState}
          currentTool={currentTool}
          onCancel={handleCancelOperation}
          onOpenVoiceSettings={() => setIsVoiceSettingsOpen(true)}
          isDryRun={isDryRun}
          onToggleDryRun={() => setIsDryRun(!isDryRun)}
          onEmergencyStop={handleEmergencyStop}
          agentState={agentTelemetry?.state || 'IDLE'}
          onOpenKnowledgeBase={() => setIsKnowledgeModalOpen(true)}
        />
      </main>

      {/* 3. Right Sidebar (HUD & Telemetry Information Panel) */}
      <RightSidebar
        healthData={healthData}
        runtimeTruth={runtimeTruth}
        onRefreshHealth={loadHealth}
        messages={messages}
        onSelectPrompt={handleSelectPrompt}
        isOpen={isRightPanelOpen}
        onClose={() => setIsRightPanelOpen(false)}
        lastTelemetry={lastTelemetry}
        isSending={isSending}
        isVoiceMode={isVoiceMode}
        voiceState={voiceState}
        agentTelemetry={agentTelemetry}
      />

      {/* 4. Local Knowledge Base Vault Modal (V2.2) */}
      <KnowledgeBaseModal
        isOpen={isKnowledgeModalOpen}
        onClose={() => setIsKnowledgeModalOpen(false)}
        onDocumentChange={(docs) => setKnowledgeDocCount(docs.length)}
      />

      {/* 4b. Smṛti 3.0 Personal Memory Vault Modal */}
      <SmritiMemoryModal
        isOpen={isMemoryModalOpen}
        onClose={() => setIsMemoryModalOpen(false)}
        onMemoryChange={(count) => setMemoryCount(count)}
      />

      {/* 5. Vāṇī Voice Settings Modal (V3.2) */}
      <VoiceSettingsModal
        isOpen={isVoiceSettingsOpen}
        onClose={() => setIsVoiceSettingsOpen(false)}
      />

      {/* 6. V4 Action Permission Confirmation Modal */}
      <AgentPermissionModal
        confirmation={pendingConfirmation}
        onDecision={handleConfirmDecision}
      />

      {/* 7. Krīya Agent Tools Registry Modal */}
      <AgentToolsModal
        isOpen={isAgentToolsModalOpen}
        onClose={() => setIsAgentToolsModalOpen(false)}
        onSelectPrompt={handleSelectPrompt}
      />
    </div>
  );
}
