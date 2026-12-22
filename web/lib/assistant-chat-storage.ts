export const ASSISTANT_CHAT_STORAGE = 'crabfarm-assistant-chat';

// A shared tablet changes hands at sign-in, so the last person's chat leaves the tab's storage there
export const forgetSavedChat = () => sessionStorage.removeItem(ASSISTANT_CHAT_STORAGE);
