import { Skeleton } from '@/components/ui/skeleton';

const AssistantLoading = () => (
  <div className="mx-auto flex w-full max-w-3xl flex-col gap-3 sm:gap-4" aria-busy="true">
    <p className="sr-only" role="status">
      Loading the assistant…
    </p>
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-4">
        <Skeleton className="h-9 w-40" />
        <Skeleton className="h-11 w-28 md:h-9" />
      </div>
      <Skeleton className="h-5 w-56 lg:hidden" />
    </div>
    <Skeleton className="h-80 w-full rounded-2xl" />
    <Skeleton className="h-14 w-full rounded-2xl" />
  </div>
);

export default AssistantLoading;
