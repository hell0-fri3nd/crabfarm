import type { RequestSource } from '@/types/api';

// FastAPI records this as the audit row's source, so Activity can tag what the assistant did
const SOURCE_HEADER = 'X-Crabfarm-Source';

export const toSourceHeaders = (source?: RequestSource): Record<string, string> =>
  source ? { [SOURCE_HEADER]: source } : {};
