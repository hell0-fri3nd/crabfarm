import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import { ASSISTANT_CHAT_STORAGE } from '@/lib/assistant-chat-storage';

import { savedChatSchema } from '../types/assistant';

import type { AnswerMessage, ChatMessage, ProposalOutcome, QuestionMessage, SavedChat } from '../types/assistant';

type AssistantState = SavedChat & {
  openFor: (ownerId: string) => void;
  setThreadId: (threadId: string) => void;
  addTurn: (question: QuestionMessage, answer: AnswerMessage) => void;
  addAnswer: (answer: AnswerMessage) => void;
  updateAnswer: (id: string, update: (answer: AnswerMessage) => AnswerMessage) => void;
  resolveProposal: (answerId: string, proposalId: string, outcome: ProposalOutcome) => void;
  clearChat: () => void;
};

// A reload ends any stream, so an answer saved mid-stream comes back as stopped
const toSettled = (message: ChatMessage): ChatMessage =>
  message.role === 'assistant' && message.status === 'streaming'
    ? { ...message, reading: null, status: 'stopped' }
    : message;

// Kept in sessionStorage so the chat survives the trip through /pin when the session expires, and a reload.
// It belongs to one user and one tab: closing the tab or New chat ends it, and nothing is saved on the server
export const useAssistantStore = create<AssistantState>()(
  persist(
    (set) => ({
      ownerId: null,
      threadId: null,
      messages: [],
      openFor: (ownerId) =>
        set((state) =>
          state.ownerId === ownerId
            ? { messages: state.messages.map(toSettled) }
            : { ownerId, threadId: null, messages: [] },
        ),
      setThreadId: (threadId) => set({ threadId }),
      addTurn: (question, answer) => set(({ messages }) => ({ messages: [...messages, question, answer] })),
      addAnswer: (answer) => set(({ messages }) => ({ messages: [...messages, answer] })),
      updateAnswer: (id, update) =>
        set(({ messages }) => ({
          messages: messages.map((message) =>
            message.role === 'assistant' && message.id === id ? update(message) : message,
          ),
        })),
      resolveProposal: (answerId, proposalId, outcome) =>
        set(({ messages }) => ({
          messages: messages.map((message) =>
            message.role === 'assistant' && message.id === answerId
              ? { ...message, outcomes: { ...message.outcomes, [proposalId]: outcome } }
              : message,
          ),
        })),
      clearChat: () => set({ threadId: null, messages: [] }),
    }),
    {
      name: ASSISTANT_CHAT_STORAGE,
      storage: createJSONStorage(() => sessionStorage),
      partialize: ({ ownerId, threadId, messages }): SavedChat => ({ ownerId, threadId, messages }),
      // A saved chat that no longer fits the schema (an older build) is dropped instead of half-read
      merge: (saved, current) => {
        const parsed = savedChatSchema.safeParse(saved);
        return parsed.success ? { ...current, ...parsed.data } : current;
      },
      // Rehydrated after mount so the server and first client render agree
      skipHydration: true,
    },
  ),
);
