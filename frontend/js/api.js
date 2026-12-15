// Обращение к backend. Сессия — HttpOnly-cookie; заголовок X-Requested-With защищает от CSRF.

export const DEMO_MSG = 'Демо-версия: эта функция пока недоступна. Попробуйте другое действие';

export class ApiError extends Error {
  constructor(status, data) {
    super((data && data.detail) || (status === 0 ? 'Нет связи с сервером. Проверьте интернет и попробуйте снова' : 'Что-то пошло не так'));
    this.status = status;
    this.data = data || {};
  }
}

async function request(method, url, body, extra = {}) {
  let res;
  try {
    res = await fetch(url, {
      method,
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'lala', ...extra },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, null);
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    // Сбой сервера или адрес, которого нет: в демо честно говорим, что функции пока нет.
    if (res.status >= 500 || (res.status === 404 && data && /адреса API нет|Неизвестное действие/.test(data.detail || ''))) {
      throw new ApiError(res.status, { ...(data || {}), detail: DEMO_MSG, demo: true });
    }
    throw new ApiError(res.status, data);
  }
  return data;
}

export const api = {
  get: (url) => request('GET', url),
  post: (url, body = {}) => request('POST', url, body),
  patch: (url, body = {}) => request('PATCH', url, body),
  del: (url) => request('DELETE', url),
  // Запрос с дополнительными заголовками (пульт демо-стенда).
  raw: (method, url, body, headers) => request(method, url, body, headers),
};

export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '' && v !== false) p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : '';
}
