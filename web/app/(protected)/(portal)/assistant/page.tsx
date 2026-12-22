import type { Metadata } from 'next';

import { getCurrentUser } from '@/lib/auth';

import CustomAssistant from './components/custom-assistant';
import { STARTER_QUESTIONS } from './lib/starter-questions';

export const metadata: Metadata = { title: 'Assistant' };

const AssistantPage = async () => {
  const { id, name } = await getCurrentUser();

  return <CustomAssistant userId={id} userName={name} suggestions={STARTER_QUESTIONS} />;
};

export default AssistantPage;
