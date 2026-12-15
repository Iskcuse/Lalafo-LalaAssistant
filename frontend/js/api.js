// Клиент API. Если в config.js задан apiUrl и backend отвечает — работаем с ним,
// иначе с демо-движком в браузере (тот же контракт, данные в памяти).

import { createDemoApi } from './demo-api.js';
import { ApiError } from './errors.js';

export { ApiError };

function createRemoteApi(baseUrl, listingId) {
  const root = baseUrl.replace(/\/$/, '');
  let hostToken = '';

  async function request(path, { method = 'GET', body, host = false } = {}) {
    const headers = { 'Content-Type': 'application/json' };
    if (host) headers['X-Host-Token'] = hostToken;
    const res = await fetch(root + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = typeof data.detail === 'string' ? data.detail : 'Проверьте введённые данные';
      throw new ApiError(detail, res.status, data);
    }
    return data;
  }

  const pub = `/listings/${listingId}`;
  const host = `/host/listings/${listingId}`;
  return {
    mode: 'api',
    needsHostToken: true,
    setHostToken: (token) => { hostToken = token; },
    // гость
    getListing: () => request(pub),
    getCalendar: () => request(`${pub}/calendar`),
    requestBooking: (body) => request(`${pub}/bookings`, { method: 'POST', body }),
    chat: (message, pending) => request(`${pub}/chat`, { method: 'POST', body: { message, pending } }),
    // хозяин
    getHostCalendar: () => request(`${host}/calendar`, { host: true }),
    listBookings: () => request(`${host}/bookings`, { host: true }),
    addHostBooking: (body) => request(`${host}/bookings`, { method: 'POST', body, host: true }),
    setStatus: (id, status) => request(`/host/bookings/${id}`, { method: 'PATCH', body: { status }, host: true }),
  };
}

export async function createApi({ apiUrl, listingId = 1 }) {
  if (apiUrl) {
    try {
      const res = await fetch(apiUrl.replace(/\/$/, '') + '/health');
      if (res.ok) return createRemoteApi(apiUrl, listingId);
    } catch {
      // backend недоступен — честно переключаемся на демо-режим
    }
  }
  return createDemoApi();
}
