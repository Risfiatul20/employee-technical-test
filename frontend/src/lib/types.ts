export type Role = 'admin' | 'technician';

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
}

export interface Analysis {
  project: string | null;
  completed: string[];
  in_progress: string[];
  pending: string[];
  blockers: string[];
}

export type StatusKey = keyof Omit<Analysis, 'project'>;

export interface Report extends Analysis {
  id: number;
  source_type: 'text' | 'pdf';
  source_filename: string | null;
  llm_mode: string;
  created_at: string;
  owner_email: string | null;
  is_seed: boolean;
  can_delete: boolean;
  report_text?: string;
}

export interface ReportSummary {
  total_reports: number;
  reports_with_blockers: number;
  total_blockers: number;
  completion_rate: number;
}

export interface ReportList {
  scope: 'admin' | 'technician' | 'guest';
  reports: Report[];
  summary: ReportSummary;
}

export interface Citation {
  report_id: number;
  project: string | null;
  score: number;
}

export interface ChatMessage {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  citations: Citation[];
  created_at?: string;
}

export interface ChatReply {
  answer: string;
  citations: Citation[];
  llm_mode: string;
}

export interface Health {
  status: string;
  database: string;
  llm_mode: 'live' | 'mock';
  provider: string;
  reports_count: number;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface AdminOverview {
  total_reports: number;
  completion_ratio: number;
  blockers_by_project: { project: string; count: number; blockers: string[] }[];
  reports_by_user: { email: string; role: Role; count: number }[];
}

export interface AnalyzeResult {
  analysis: Analysis;
  reportId: string;
  mode: string;
}
