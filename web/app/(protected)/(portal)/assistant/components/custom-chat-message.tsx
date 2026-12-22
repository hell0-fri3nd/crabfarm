'use client';

import { Bot, CircleX } from 'lucide-react';

import { Alert, AlertDescription } from '@/components/ui/alert';
import { Bubble, BubbleContent } from '@/components/ui/bubble';
import { Button } from '@/components/ui/button';
import { Message, MessageAvatar, MessageContent } from '@/components/ui/message';
import { toInitials } from '@/lib/format';

import CustomActionProposal from './custom-action-proposal';
import CustomChartCard from './custom-chart-card';
import CustomMarkdown from './custom-markdown';
import CustomSourceChip from './custom-source-chip';
import CustomSuggestionChips from './custom-suggestion-chips';
import { useAssistantStore } from '../stores/assistant-store';

import type { AnswerMessage, ChatMessage } from '../types/assistant';

type CustomChatMessageProps = {
  message: ChatMessage;
  userName: string;
  isLast: boolean;
  isStreaming: boolean;
  onAsk: (question: string) => void;
  onRetry: (answerId: string) => void;
};

const toReadingText = (label: string) => `Reading ${label.charAt(0).toLowerCase()}${label.slice(1)}…`;

const toProgressText = ({ reading }: AnswerMessage) => (reading ? toReadingText(reading) : 'Thinking…');

const CustomChatMessage = ({ message, userName, isLast, isStreaming, onAsk, onRetry }: CustomChatMessageProps) => {
  const resolveProposal = useAssistantStore((state) => state.resolveProposal);

  if (message.role === 'user') {
    return (
      <Message align="end">
        <MessageAvatar className="hidden size-7 bg-primary/15 text-xs font-bold text-primary sm:flex">{toInitials(userName)}</MessageAvatar>
        <MessageContent>
          <Bubble align="end" className="max-w-[85%] sm:max-w-[80%]">
            <BubbleContent className="px-4 py-3 text-base whitespace-pre-wrap md:py-2.5 md:text-sm">{message.text}</BubbleContent>
          </Bubble>
        </MessageContent>
      </Message>
    );
  }

  const { kind, status, text, sources, proposals, charts, outcomes, suggestions, error } = message;
  const isBriefing = kind === 'briefing';
  const isAnswering = status === 'streaming';
  const hasText = text.trim().length > 0;

  return (
    <Message aria-busy={isAnswering}>
      <MessageAvatar className="hidden size-7 self-start bg-primary/10 text-primary sm:flex">
        <Bot className="size-4" aria-hidden />
      </MessageAvatar>
      <MessageContent className="gap-3">
        <Bubble variant="ghost" className="w-full max-w-full">
          <BubbleContent className="flex w-full max-w-[72ch] flex-col gap-3 text-base leading-relaxed md:text-sm md:leading-6">
            {isBriefing && <h2 className="font-semibold">Today on the farm</h2>}
            {hasText && <CustomMarkdown text={text} />}
            {isAnswering && (
              <span className="text-sm text-muted-foreground motion-safe:animate-pulse">{toProgressText(message)}</span>
            )}
            {status === 'stopped' && (
              <p className="text-sm text-muted-foreground">
                {isBriefing
                  ? 'Stopped. Ask “What should I do today?” to get it again.'
                  : 'Stopped. Ask again to get the full answer.'}
              </p>
            )}
          </BubbleContent>
        </Bubble>

        {status === 'error' && (
          <Alert className="max-w-xl rounded-xl border-destructive/50 bg-destructive/10 text-foreground [&>svg]:text-destructive">
            <CircleX aria-hidden />
            <AlertDescription className="gap-3 text-foreground">
              <p>{error ?? "The assistant couldn't finish this answer."}</p>
              <Button
                type="button"
                variant="outline"
                className="h-11 w-full sm:w-auto md:h-9"
                disabled={isStreaming}
                onClick={() => onRetry(message.id)}
              >
                Try again
              </Button>
            </AlertDescription>
          </Alert>
        )}

        {!isAnswering && charts.map((chart) => <CustomChartCard key={chart.id} chart={chart} />)}

        {!isAnswering && sources.length > 0 && (
          <ul aria-label="Sources" className="flex flex-wrap gap-2">
            {sources.map((label) => (
              <CustomSourceChip key={label} label={label} />
            ))}
          </ul>
        )}

        {!isAnswering &&
          proposals.map((proposal) => (
            <CustomActionProposal
              key={proposal.id}
              proposal={proposal}
              outcome={outcomes[proposal.id]}
              onResolve={(outcome) => resolveProposal(message.id, proposal.id, outcome)}
            />
          ))}

        {isLast && status === 'done' && suggestions.length > 0 && (
          <CustomSuggestionChips
            questions={suggestions}
            isDisabled={isStreaming}
            onPick={onAsk}
            className="flex-wrap"
          />
        )}
      </MessageContent>
    </Message>
  );
};

export default CustomChatMessage;
