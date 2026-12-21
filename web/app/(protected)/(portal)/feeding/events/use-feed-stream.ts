'use client';

import { useEventStream } from '@/events/use-event-stream';

import { feedStatusEventSchema } from '../types/feeding';

import type { FeedStatusEvent } from '../types/feeding';

const FEED_STREAM_PATH = 'feeds/stream';
const FEED_EVENTS = ['feed.status'] as const;

// The feeder's replies (ESP8266 → MQTT crab/feeder/status → API → SSE): one per cage fed, or a refused command
export const useFeedStream = (onStatus: (event: FeedStatusEvent) => void) => {
  const { status } = useEventStream({
    path: FEED_STREAM_PATH,
    events: FEED_EVENTS,
    schema: feedStatusEventSchema,
    onEvent: (_, event) => onStatus(event),
  });

  return { isListening: status === 'open' };
};
