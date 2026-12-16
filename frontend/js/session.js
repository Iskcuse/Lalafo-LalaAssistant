import { api } from './api.js';

export const session = {
  user: null,
  unread: 0,
  chatUnread: 0,
  lastNotif: 0,
  async load() {
    this.user = await api.get('/api/auth/me').catch(() => null);
    return this.user;
  },
  require(next) {
    if (!this.user) {
      location.hash = `#/login?next=${encodeURIComponent(next || location.hash)}`;
      return false;
    }
    return true;
  },
};
