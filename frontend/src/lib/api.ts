import type {
  AdminOverview,
  Analysis,
  AnalyzeResult,
  AuthResponse,
  ChatMessage,
  ChatReply,
  Health,
  Report,
  ReportList,
  User,
} from './types';

const SESSION_KEY = 'wra.session-id';
const AUTH_KEY = 'wra.auth';

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

function newId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
    const value = (Math.random() * 16) | 0;
    const digit = char === 'x' ? value : (value & 0x3) | 0x8;
    return digit.toString(16);
  });
}

export function getSessionId(): string {
  let value = localStorage.getItem(SESSION_KEY);
  if (!value) {
    value = newId();
    localStorage.setItem(SESSION_KEY, value);
  }
  return value;
}

export function getStoredUser(): User | null {
  try {
    const raw = localStorage.getItem(AUTH_KEY);
    return raw ? (JSON.parse(raw).user as User) : null;
  } catch {
    return null;
  }
}

function getToken(): string | null {
  try {
    const raw = localStorage.getItem(AUTH_KEY);
    return raw ? (JSON.parse(raw).token as string) : null;
  } catch {
    return null;
  }
}

function storeAuth(payload: AuthResponse): void {
  localStorage.setItem(AUTH_KEY, JSON.stringify({ token: payload.access_token, user: payload.user }));
}

export function clearAuth(): void {
  localStorage.removeItem(AUTH_KEY);
}

export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Something went wrong. Try again.';
}

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<{ data: T; response: Response }> {
  const headers = new Headers(init.headers);
  headers.set('X-Session-Id', getSessionId());
  if (typeof init.body === 'string') {
    headers.set('Content-Type', 'application/json');
  }
  const token = getToken();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError('Cannot reach the API. Is the backend running?', 'NETWORK_ERROR', 0);
  }

  const payload = (await response.json().catch(() => null)) as
    | (T & { error?: string; code?: string })
    | null;

  if (!response.ok) {
    throw new ApiError(
      payload?.error ?? `Request failed (${response.status})`,
      payload?.code ?? 'ERROR',
      response.status,
    );
  }
  return { data: payload as T, response };
}

export async function fetchHealth(): Promise<Health> {
  return (await request<Health>('/api/health')).data;
}

export async function analyzeReport(reportText: string): Promise<AnalyzeResult> {
  const { data, response } = await request<Analysis>('/api/analyze', {
    method: 'POST',
    body: JSON.stringify({ report_text: reportText }),
  });
  return {
    analysis: data,
    reportId: response.headers.get('X-Report-Id') ?? '',
    mode: response.headers.get('X-LLM-Mode') ?? '',
  };
}

export async function analyzePdf(file: File): Promise<AnalyzeResult> {
  const form = new FormData();
  form.append('file', file);
  const { data, response } = await request<Analysis>('/api/analyze/pdf', {
    method: 'POST',
    body: form,
  });
  return {
    analysis: data,
    reportId: response.headers.get('X-Report-Id') ?? '',
    mode: response.headers.get('X-LLM-Mode') ?? '',
  };
}

export async function extractPdf(file: File): Promise<string> {
  const form = new FormData();
  form.append('file', file);
  const { data } = await request<{ extracted_text: string }>('/api/extract-pdf', {
    method: 'POST',
    body: form,
  });
  return data.extracted_text;
}

export async function login(email: string, password: string): Promise<User> {
  const { data } = await request<AuthResponse>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  storeAuth(data);
  return data.user;
}

export async function register(name: string, email: string, password: string): Promise<User> {
  const { data } = await request<AuthResponse>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({ name, email, password }),
  });
  storeAuth(data);
  return data.user;
}

export async function fetchMe(): Promise<User> {
  return (await request<User>('/api/auth/me')).data;
}

export async function listReports(): Promise<ReportList> {
  return (await request<ReportList>('/api/reports')).data;
}

export async function getReport(id: number): Promise<Report> {
  return (await request<Report>(`/api/reports/${id}`)).data;
}

export async function removeReport(id: number): Promise<void> {
  await request<{ deleted: number }>(`/api/reports/${id}`, { method: 'DELETE' });
}

export async function fetchAdminOverview(): Promise<AdminOverview> {
  return (await request<AdminOverview>('/api/admin/overview')).data;
}

export async function sendChat(question: string): Promise<ChatReply> {
  return (await request<ChatReply>('/api/rag/chat', {
    method: 'POST',
    body: JSON.stringify({ question }),
  })).data;
}

export async function fetchHistory(): Promise<ChatMessage[]> {
  return (await request<{ messages: ChatMessage[] }>('/api/rag/history')).data.messages;
}

export async function clearHistory(): Promise<void> {
  await request<{ deleted: number }>('/api/rag/history', { method: 'DELETE' });
}
