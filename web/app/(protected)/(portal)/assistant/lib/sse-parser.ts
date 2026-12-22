export type SseFrame = {
  event: string;
  data: string;
};

const BLOCK_BREAK = /\r?\n\r?\n/;
const LINE_BREAK = /\r?\n/;

const toField = (line: string): [string, string] => {
  const colon = line.indexOf(':');
  if (colon === -1) return [line, ''];
  return [line.slice(0, colon), line.slice(colon + 1).replace(/^ /, '')];
};

const toFrame = (block: string): SseFrame[] => {
  const fields = block
    .split(LINE_BREAK)
    .filter((line) => line !== '' && !line.startsWith(':'))
    .map(toField);
  const data = fields.filter(([name]) => name === 'data').map(([, value]) => value);
  if (data.length === 0) return [];

  const event = fields.findLast(([name]) => name === 'event')?.[1] ?? 'message';
  return [{ event, data: data.join('\n') }];
};

// A chunk can end mid-event, so the unfinished tail waits for the next chunk
export const createSseParser = () => {
  let buffer = '';

  return {
    push: (chunk: string) => {
      buffer += chunk;
      const blocks = buffer.split(BLOCK_BREAK);
      buffer = blocks.pop() ?? '';
      return blocks.flatMap(toFrame);
    },
    flush: () => {
      const rest = buffer;
      buffer = '';
      return toFrame(rest);
    },
  };
};
