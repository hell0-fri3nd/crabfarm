'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useEffectEvent, useRef, useState } from 'react';

import { apiErrorSchema } from '@/types/api';
import { chatPromptSchema } from '@/types/assistant-chat';

import { createSseParser } from './sse-parser';
import { useAssistantStore } from '../stores/assistant-store';
import { assistantEventSchema } from '../types/assistant';

import type { SseFrame } from './sse-parser';
import type { AnswerMessage, AssistantEvent, ChatMessage, QuestionMessage } from '../types/assistant';
import type { ChatKind } from '@/types/assistant-chat';

type Turn = { kind: 'question'; message: string } | { kind: 'briefing' };

const CHAT_ROUTE = '/api/assistant/chat';

const UNREACHABLE = "Couldn't reach the assistant. Check your connection and try again.";
const CUT_OFF = 'The answer was cut off before it finished. Check your connection and try again.';

const SESSION_ENDED = 'Your session ended. Unlock with your PIN, then try again.';

const PRE_STREAM_ERRORS: Record<number, string> = {
  401: SESSION_ENDED,
  429: "You're asking quickly. Wait a few seconds and try again.",
  503: "The assistant isn't set up yet. Add DEEPINFRA_API_KEY to the root .env and restart the API.",
};

const UNAUTHORIZED = 401;
const UNPROCESSABLE = 422;

const toAnswer = (kind: ChatKind, question: string): AnswerMessage => ({
  id: crypto.randomUUID(),
  role: 'assistant',
  kind,
  question,
  text: '',
  reading: null,
  sources: [],
  proposals: [],
  charts: [],
  outcomes: {},
  suggestions: [],
  status: 'streaming',
  error: null,
});

const toTurn = ({ kind, question }: AnswerMessage): Turn =>
  kind === 'briefing' ? { kind } : { kind, message: question };

// A briefing that was cut off or failed before its first word has nothing to show, so the next visit starts it again
const isUnstartedBriefing = (messages: ChatMessage[]) => {
  const [only, ...rest] = messages;
  return (
    rest.length === 0 &&
    only?.role === 'assistant' &&
    only.kind === 'briefing' &&
    only.status !== 'done' &&
    only.text === ''
  );
};

const toSessionEndedAnswer = (messages: ChatMessage[]) => {
  const last = messages.at(-1);
  return last?.role === 'assistant' && last.status === 'error' && last.error === SESSION_ENDED ? last : undefined;
};

const toEvent = ({ event, data }: SseFrame): AssistantEvent | null => {
  let json: unknown;
  try {
    json = JSON.parse(data);
  } catch {
    console.warn(`[assistant] dropped a ${event} event that isn't JSON`);
    return null;
  }
  const parsed = assistantEventSchema.safeParse({ event, data: json });
  if (parsed.success) return parsed.data;
  console.warn(`[assistant] dropped an invalid ${event} event`, parsed.error);
  return null;
};

const readPreStreamError = async (response: Response) => {
  if (response.status !== UNPROCESSABLE) return PRE_STREAM_ERRORS[response.status] ?? UNREACHABLE;
  const parsed = apiErrorSchema.safeParse(await response.json().catch(() => undefined));
  return parsed.success ? parsed.data.detail : UNREACHABLE;
};

const applyEvent = (answer: AnswerMessage, event: AssistantEvent): AnswerMessage => {
  switch (event.event) {
    case 'thread':
      return answer;
    case 'tool': {
      const { label } = event.data;
      return {
        ...answer,
        reading: label,
        sources: answer.sources.includes(label) ? answer.sources : [...answer.sources, label],
      };
    }
    case 'token':
      return { ...answer, reading: null, text: answer.text + event.data.content };
    case 'proposal':
      return answer.proposals.some(({ id }) => id === event.data.id)
        ? answer
        : { ...answer, proposals: [...answer.proposals, event.data] };
    case 'chart':
      return answer.charts.some(({ id }) => id === event.data.id)
        ? answer
        : { ...answer, charts: [...answer.charts, event.data] };
    case 'suggestions':
      return { ...answer, suggestions: event.data.questions };
    case 'done':
      return { ...answer, reading: null, status: 'done' };
    case 'error':
      return { ...answer, reading: null, status: 'error', error: event.data.detail };
  }
};

const failAnswer = (answerId: string, detail: string) =>
  useAssistantStore
    .getState()
    .updateAnswer(answerId, (answer) =>
      answer.status === 'streaming' ? { ...answer, reading: null, status: 'error', error: detail } : answer,
    );

const stopStreamingAnswers = () => {
  const { messages, updateAnswer } = useAssistantStore.getState();
  messages
    .filter((message) => message.role === 'assistant' && message.status === 'streaming')
    .forEach(({ id }) => updateAnswer(id, (answer) => ({ ...answer, reading: null, status: 'stopped' })));
};

export const useAssistantChat = (userId: string) => {
  const router = useRouter();
  const messages = useAssistantStore((state) => state.messages);
  const [isReady, setIsReady] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);
  const isStreaming = messages.some((message) => message.role === 'assistant' && message.status === 'streaming');

  const stop = () => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    stopStreamingAnswers();
  };

  const handleEvent = (answerId: string, event: AssistantEvent) => {
    const { setThreadId, updateAnswer } = useAssistantStore.getState();
    if (event.event === 'thread') setThreadId(event.data.thread_id);
    updateAnswer(answerId, (answer) => applyEvent(answer, event));
  };

  const readStream = async (answerId: string, body: ReadableStream<Uint8Array>, signal: AbortSignal) => {
    const parser = createSseParser();
    const decoder = new TextDecoder();
    const reader = body.getReader();
    const dispatch = (frames: SseFrame[]) =>
      frames.forEach((frame) => {
        const event = toEvent(frame);
        if (event) handleEvent(answerId, event);
      });

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        dispatch(parser.push(decoder.decode(value, { stream: true })));
      }
      dispatch(parser.push(decoder.decode()));
      dispatch(parser.flush());
    } catch {
      if (!signal.aborted) failAnswer(answerId, CUT_OFF);
      return;
    }
    failAnswer(answerId, CUT_OFF);
  };

  const ask = async (answerId: string, turn: Turn) => {
    const controller = new AbortController();
    controllerRef.current = controller;
    const { threadId } = useAssistantStore.getState();

    try {
      const response = await fetch(CHAT_ROUTE, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify({ ...turn, thread_id: threadId }),
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        // The BFF answers a dead session with 401; refreshing lets the server send the user to /pin
        if (response.status === UNAUTHORIZED) router.refresh();
        failAnswer(answerId, await readPreStreamError(response));
        return;
      }

      await readStream(answerId, response.body, controller.signal);
    } catch {
      if (!controller.signal.aborted) failAnswer(answerId, UNREACHABLE);
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
    }
  };

  const send = (prompt: string) => {
    const parsed = chatPromptSchema.safeParse(prompt);
    if (!parsed.success || isStreaming) return parsed.success;

    const question: QuestionMessage = { id: crypto.randomUUID(), role: 'user', text: parsed.data };
    const answer = toAnswer('question', parsed.data);
    useAssistantStore.getState().addTurn(question, answer);
    void ask(answer.id, toTurn(answer));
    return true;
  };

  const resend = (failed: AnswerMessage) => {
    useAssistantStore
      .getState()
      .updateAnswer(failed.id, ({ id, kind, question }) => ({ ...toAnswer(kind, question), id }));
    void ask(failed.id, toTurn(failed));
  };

  const openChat = useEffectEvent(async () => {
    await useAssistantStore.persist.rehydrate();
    const store = useAssistantStore.getState();
    store.openFor(userId);
    if (isUnstartedBriefing(useAssistantStore.getState().messages)) store.clearChat();
    setIsReady(true);

    const saved = useAssistantStore.getState().messages;
    if (saved.length === 0) {
      const answer = toAnswer('briefing', '');
      store.addAnswer(answer);
      void ask(answer.id, toTurn(answer));
      return;
    }

    // Back from /pin: the question the expired session refused goes out again without another tap
    const refused = toSessionEndedAnswer(saved);
    if (refused) resend(refused);
  });

  useEffect(() => {
    // Strict Mode mounts twice in development; waiting a tick lets the first mount cancel before it sends anything
    const timer = setTimeout(() => void openChat(), 0);
    return () => {
      clearTimeout(timer);
      controllerRef.current?.abort();
      stopStreamingAnswers();
    };
  }, []);

  const retry = (answerId: string) => {
    const failed = messages.find((message) => message.role === 'assistant' && message.id === answerId);
    if (failed?.role === 'assistant' && !isStreaming) resend(failed);
  };

  const newChat = () => {
    stop();
    useAssistantStore.getState().clearChat();
  };

  return { messages, isReady, isStreaming, send, stop, retry, newChat };
};
