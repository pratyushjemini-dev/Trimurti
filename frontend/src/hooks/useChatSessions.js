import { useState, useEffect, useCallback } from 'react';
import { api } from '../services/api';

/**
 * Custom hook to manage chat sessions, active session selection,
 * message loading, session creation, and session deletion.
 */
export function useChatSessions() {
  const [chats, setChats] = useState([]);
  const [activeChatId, setActiveChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [lastTelemetry, setLastTelemetry] = useState(null);

  const loadChats = useCallback(async () => {
    try {
      const data = await api.getChats();
      setChats(data);
      const savedChatId = localStorage.getItem('narad_active_chat_id');
      if (savedChatId && data.some((c) => c.id === savedChatId)) {
        setActiveChatId(savedChatId);
      } else if (data.length > 0 && !activeChatId) {
        setActiveChatId(data[0].id);
        localStorage.setItem('narad_active_chat_id', data[0].id);
      }
    } catch (err) {
      console.error('Failed to load chats:', err);
    }
  }, [activeChatId]);

  const loadChatMessages = useCallback(async (chatId) => {
    try {
      const chatDetails = await api.getChat(chatId);
      const loadedMessages = chatDetails.messages || [];
      setMessages(loadedMessages);

      const lastAssistant = [...loadedMessages].reverse().find((m) => m.role === 'assistant');
      if (lastAssistant && lastAssistant.metadata_json) {
        try {
          const meta =
            typeof lastAssistant.metadata_json === 'string'
              ? JSON.parse(lastAssistant.metadata_json)
              : lastAssistant.metadata_json;
          setLastTelemetry(meta);
        } catch {
          // ignore parsing error
        }
      }
    } catch (err) {
      console.error('Failed to load messages for chat:', chatId, err);
    }
  }, []);

  // Initial chats load
  useEffect(() => {
    loadChats();
  }, [loadChats]);

  // Load messages whenever activeChatId changes
  useEffect(() => {
    if (activeChatId) {
      loadChatMessages(activeChatId);
    } else {
      setMessages([]);
    }
  }, [activeChatId, loadChatMessages]);

  const handleSelectChat = useCallback((chatId) => {
    setActiveChatId(chatId);
    if (chatId) {
      localStorage.setItem('narad_active_chat_id', chatId);
    } else {
      localStorage.removeItem('narad_active_chat_id');
    }
  }, []);

  const handleNewChat = useCallback(async () => {
    try {
      const newChat = await api.createChat('New Briefing');
      setChats((prev) => [newChat, ...prev]);
      setActiveChatId(newChat.id);
      localStorage.setItem('narad_active_chat_id', newChat.id);
      setMessages([]);
      return newChat;
    } catch (err) {
      console.error('Failed to create new chat:', err);
      return null;
    }
  }, []);

  const handleDeleteChat = useCallback(
    async (chatId) => {
      try {
        await api.deleteChat(chatId);
        const remaining = chats.filter((c) => c.id !== chatId);
        setChats(remaining);
        if (activeChatId === chatId) {
          const nextId = remaining.length > 0 ? remaining[0].id : null;
          setActiveChatId(nextId);
          if (nextId) {
            localStorage.setItem('narad_active_chat_id', nextId);
          } else {
            localStorage.removeItem('narad_active_chat_id');
          }
        }
      } catch (err) {
        console.error('Failed to delete chat:', err);
      }
    },
    [chats, activeChatId]
  );

  const activeChat = chats.find((c) => c.id === activeChatId);

  return {
    chats,
    setChats,
    activeChatId,
    setActiveChatId,
    activeChat,
    messages,
    setMessages,
    lastTelemetry,
    setLastTelemetry,
    loadChats,
    loadChatMessages,
    handleSelectChat,
    handleNewChat,
    handleDeleteChat,
  };
}
