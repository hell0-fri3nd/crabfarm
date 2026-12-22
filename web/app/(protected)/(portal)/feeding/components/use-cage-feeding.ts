'use client';

import { useEffect, useRef, useState } from 'react';

import { feedCages } from '@/actions/feed-cages';
import { notify } from '@/lib/notify';

import { useFeedStream } from '../events/use-feed-stream';
import { formatClock } from '../lib/feeding-format';

import type { Cage } from '@/types/feeding';

import type { FeedStatusEvent, FeedTarget } from '../types/feeding';

type PendingFeed = {
  label: string;
  total: number;
  waitingIds: Set<string>;
  timer?: number;
};

// The feeder drops one portion about every second, one cage after another
const REPLY_BASE_MS = 5000;
const REPLY_PER_CAGE_MS = 1500;

const toFedDescription = (fedAt: string, total: number) =>
  `${fedAt} · one portion${total > 1 ? ` in each of ${total} cages` : ''}`;

export const useCageFeeding = (cages: Cage[]) => {
  const [feedingIds, setFeedingIds] = useState<string[]>([]);
  const [fedLabels, setFedLabels] = useState<Record<string, string>>({});
  const pendingRef = useRef(new Set<PendingFeed>());
  // A cage can confirm before the action returns, so its reply must still count for that feed
  const lastFedAtRef = useRef(new Map<string, number>());

  useEffect(() => {
    const pending = pendingRef.current;
    return () => pending.forEach(({ timer }) => window.clearTimeout(timer));
  }, []);

  const stopWaiting = (ids: string[]) => setFeedingIds((current) => current.filter((id) => !ids.includes(id)));

  const finish = (feed: PendingFeed) => {
    window.clearTimeout(feed.timer);
    pendingRef.current.delete(feed);
  };

  const handleCageFed = (cageId: string, fedAt: string) => {
    lastFedAtRef.current.set(cageId, Date.now());
    setFedLabels((current) => ({ ...current, [cageId]: fedAt }));
    stopWaiting([cageId]);
    pendingRef.current.forEach((feed) => {
      if (!feed.waitingIds.delete(cageId) || feed.waitingIds.size > 0) return;
      finish(feed);
      notify.success(`${feed.label} fed`, { description: toFedDescription(fedAt, feed.total) });
    });
  };

  const handleRefused = () =>
    pendingRef.current.forEach((feed) => {
      finish(feed);
      stopWaiting([...feed.waitingIds]);
      notify.error(`Couldn't feed ${feed.label}`, { description: "The feeder didn't accept the command." });
    });

  const handleNoReply = (feed: PendingFeed) => {
    finish(feed);
    stopWaiting([...feed.waitingIds]);
    const names = cages.filter(({ id }) => feed.waitingIds.has(id)).map(({ cage_name }) => cage_name);
    notify.warning(`No reply from the feeder for ${names.join(', ')}`, {
      description: 'Check those cages before feeding them again.',
    });
  };

  const handleStatus = ({ cage_name, status, received_at }: FeedStatusEvent) => {
    if (status === 'invalid_command') {
      handleRefused();
      return;
    }
    const cage = cages.find((item) => item.cage_name === cage_name);
    if (cage) handleCageFed(cage.id, formatClock(new Date(received_at)));
  };

  useFeedStream(handleStatus);

  const feed = async ({ label, cageIds }: FeedTarget) => {
    const startedAt = Date.now();
    setFeedingIds((current) => [...current, ...cageIds]);

    const result = await feedCages({ cage_ids: cageIds });
    if (!result.ok) {
      stopWaiting(cageIds);
      notify.error(`Couldn't feed ${label}`, { description: result.message });
      return;
    }

    const waitingIds = cageIds.filter((id) => (lastFedAtRef.current.get(id) ?? 0) < startedAt);
    if (waitingIds.length === 0) {
      notify.success(`${label} fed`, { description: toFedDescription(formatClock(new Date()), cageIds.length) });
      return;
    }
    const pending: PendingFeed = { label, total: cageIds.length, waitingIds: new Set(waitingIds) };
    pending.timer = window.setTimeout(() => handleNoReply(pending), REPLY_BASE_MS + REPLY_PER_CAGE_MS * cageIds.length);
    pendingRef.current.add(pending);
  };

  return { feedingIds, fedLabels, feed };
};
