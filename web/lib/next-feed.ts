import type { NextFeed } from '@/types/dashboard-summary';

type NextFeedParts = {
  time: string;
  period: 'AM' | 'PM';
  dayNote: string;
};

const toDayNote = (dayOffset: number) => {
  if (dayOffset === 0) return '';
  return dayOffset === 1 ? ' tomorrow' : ` in ${dayOffset} days`;
};

export const toNextFeedParts = ({ feed_time, day_offset }: NextFeed): NextFeedParts => {
  const [hours = 0, minutes = 0] = feed_time.split(':').map(Number);
  return {
    time: `${hours % 12 || 12}:${String(minutes).padStart(2, '0')}`,
    period: hours < 12 ? 'AM' : 'PM',
    dayNote: toDayNote(day_offset),
  };
};

export type FeedingStatus = {
  isOn: boolean;
  title: string;
  detail: string;
};

// undefined = no summary yet; null = no enabled schedule has an active cage
export const toFeedingStatus = (nextFeed: NextFeed | null | undefined): FeedingStatus => {
  if (nextFeed === undefined) return { isOn: false, title: 'Feeding', detail: 'Checking schedules…' };
  if (nextFeed === null) return { isOn: false, title: 'Feeding off', detail: 'No feed scheduled' };

  const { time, period, dayNote } = toNextFeedParts(nextFeed);
  return { isOn: true, title: 'Feeding on', detail: `Next feed ${time} ${period}${dayNote}` };
};
