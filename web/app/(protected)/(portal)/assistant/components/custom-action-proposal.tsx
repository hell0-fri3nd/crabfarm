'use client';

import Link from 'next/link';
import { useState } from 'react';
import { CircleCheck } from 'lucide-react';

import { feedCages } from '@/actions/feed-cages';
import { setCageActive } from '@/actions/set-cage-active';
import { setScheduleEnabled } from '@/actions/set-schedule-enabled';
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { notify } from '@/lib/notify';

import type { ActionProposal, ProposalOutcome } from '../types/assistant';

type CustomActionProposalProps = {
  proposal: ActionProposal;
  outcome?: ProposalOutcome;
  onResolve: (outcome: ProposalOutcome) => void;
};

type ProposalResult = { ok: true; cageNames: string[] } | { ok: false; message: string };

const toList = (names: string[]) =>
  names.length <= 1 ? (names[0] ?? '') : `${names.slice(0, -1).join(', ')} and ${names.at(-1) ?? ''}`;

const toFailureTitle = (proposal: ActionProposal) => {
  if (proposal.kind === 'schedule_switch') return "Couldn't change the schedule";
  if (proposal.kind === 'cage_switch') return "Couldn't change the cage";
  return proposal.cage_names.length > 0 ? `Couldn't feed ${toList(proposal.cage_names)}` : "Couldn't send the feed";
};

const toFeedDescription = (cageNames: string[]) => {
  const target = cageNames.length > 0 ? `Sent to ${toList(cageNames)}. ` : '';
  return `${target}Each cage shows Fed in Feeding once the feeder confirms.`;
};

const runProposal = async (proposal: ActionProposal): Promise<ProposalResult> => {
  if (proposal.kind === 'feed') {
    const result = await feedCages({ cage_ids: proposal.cage_ids }, 'assistant');
    return result.ok ? { ok: true, cageNames: result.data.cage_names } : { ok: false, message: result.message };
  }

  const result =
    proposal.kind === 'schedule_switch'
      ? await setScheduleEnabled({ id: proposal.schedule_id, is_enabled: proposal.is_enabled }, 'assistant')
      : await setCageActive({ id: proposal.cage_id, is_active: proposal.is_enabled }, 'assistant');
  return result.ok ? { ok: true, cageNames: [] } : { ok: false, message: result.message };
};

const CustomActionProposal = ({ proposal, outcome, onResolve }: CustomActionProposalProps) => {
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [isPending, setIsPending] = useState(false);

  const handleConfirm = async () => {
    setIsPending(true);
    const result = await runProposal(proposal);
    setIsPending(false);
    setIsDialogOpen(false);

    if (!result.ok) {
      notify.error(toFailureTitle(proposal), { description: result.message });
      return;
    }

    if (proposal.kind === 'feed') {
      const cageNames = result.cageNames.length > 0 ? result.cageNames : proposal.cage_names;
      notify.success('Feed sent', { description: toFeedDescription(cageNames) });
      onResolve('sent');
      return;
    }

    notify.success(proposal.success_title, { description: 'Logged in Activity, tagged Assistant.' });
    onResolve('done');
  };

  if (outcome === 'dismissed') {
    return <p className="text-sm text-muted-foreground">Suggestion dismissed. Nothing was changed.</p>;
  }

  if (outcome === 'sent') {
    return (
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium">
        <CircleCheck className="size-4 text-primary" aria-hidden />
        Sent to the feeder.
        <Link
          href="/feeding"
          className="inline-flex min-h-11 items-center rounded-sm text-primary underline underline-offset-4 outline-none focus-visible:ring-3 focus-visible:ring-ring/50 md:min-h-6"
        >
          Check it in Feeding
        </Link>
      </p>
    );
  }

  if (outcome === 'done') {
    return (
      <p className="flex items-center gap-2 text-sm font-medium text-primary">
        <CircleCheck className="size-4" aria-hidden />
        Done. {proposal.success_title}.
      </p>
    );
  }

  return (
    <section
      aria-label={`Suggested action: ${proposal.title}`}
      className="flex max-w-xl flex-col gap-3 rounded-xl border border-border bg-card p-4 sm:p-5"
    >
      <div className="flex flex-col gap-1">
        <p className="text-xs font-medium text-muted-foreground">Suggested action</p>
        <p className="text-base font-semibold md:text-sm">{proposal.title}</p>
        <p className="text-sm text-muted-foreground">{proposal.detail}</p>
      </div>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <AlertDialog open={isDialogOpen} onOpenChange={(isOpen) => !isPending && setIsDialogOpen(isOpen)}>
          <Button type="button" className="h-11 w-full sm:w-auto md:h-9" onClick={() => setIsDialogOpen(true)}>
            {proposal.confirm_label}
          </Button>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{proposal.confirm_title}</AlertDialogTitle>
              <AlertDialogDescription>{proposal.confirm_body}</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel className="h-11" disabled={isPending}>
                Cancel
              </AlertDialogCancel>
              <Button type="button" onClick={() => void handleConfirm()} disabled={isPending} className="h-11 min-w-32">
                {isPending ? proposal.pending_label : proposal.confirm_label}
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
        <Button
          type="button"
          variant="ghost"
          className="h-11 w-full sm:w-auto md:h-9"
          onClick={() => onResolve('dismissed')}
        >
          Not now
        </Button>
      </div>
    </section>
  );
};

export default CustomActionProposal;
