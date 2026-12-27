export interface ProjectReport {
  path: string;
  title: string;
  review_status: 'reviewed' | 'pending' | 'blocked';
  reviews: string[];
}

type ReviewState = 'approved' | 'blocked' | 'self_checked' | 'pending' | 'needs_review';
export type Evidence = { kind: string; path: string; sha256: string; scope: string; locator?: string; verification?: string };
export interface ResearchClaim {
  id: string;
  revision: number;
  statement: string;
  assumptions: string;
  judgment: 'supported' | 'refuted' | 'open';
  review_status: ReviewState;
  authors: string[];
  evidence: Evidence[];
  dependencies: { id: string; revision: number }[];
  history: string[];
  issues: string[];
  workstream_id: string;
  reviews: { id: string; path: string; comment: string; reviewer?: string; reviewer_kind?: string; decision: string }[];
}
export interface ResearchOverview {
  question: { outcome?: string; material?: string; reconsider?: string };
  latest_decision?: { by: string; content: string; timestamp: string } | null;
  goals: { id: string; revision: number; required: boolean; statement: string; issue: string; workstreams: string[] }[];
  members: { id: string; name: string; role: string; kind: string; scope: string }[];
  tasks: { id: string; title: string; revision?: number; owner?: string; executor?: string; reviewer?: string;
    goal_id: string; issues: string[]; ready: boolean; history?: { action: string; next_action?: string }[] }[];
  claims: ResearchClaim[];
  methods?: { name: string; at: string; task: string; workstream: string; version: string | null;
    commit: string; source_status: string; outputs: { path: string; sha256: string }[]; issues: string[] }[];
  review_queue: { id: string; kind: string; reviewer: string; workstream_id: string; source_issues: string[] }[];
  candidates: { id: string; path: string; expected_revision: number; current_revision: number }[];
  remaining: string[];
  complete: boolean;
  approved_workstreams: string[];
}

export interface Project {
  id: string;
  name: string;
  path: string;
  workspace: string;
  status: string;
  question: string;
  blocker: string;
  recent_update?: string;
  open_question?: string;
  next_action?: string;
  latest_note?: string;
  reports: ProjectReport[];
  working_paper: string;
  paper_outline: string;
  research?: ResearchOverview;
  paper_status?: 'complete' | 'partial' | 'draft' | 'needs_review' | 'missing';
}
export interface ProjectFolders { path: string; name: string; parent: string | null; folders: { name: string; path: string }[]; shortcuts: { name: string; path: string }[]; projectName: string; projectError: string; truncated: boolean; }
export interface ProjectFile { path: string; size: number; title?: string; internal?: boolean; }
export interface ProjectFilesPage { files: ProjectFile[]; directories: { path: string; name: string }[]; directory: string; parent: string | null; nextOffset: number | null; hasMore: boolean; warnings?: string[]; }
export interface MaterialSelection { startPage?: number; endPage?: number; startParagraph?: number; endParagraph?: number; }
export interface GoalView { question: string; questionStatus: string; language: string; goals: { id: string; title: string; revision: number; status: string; details: { label: string; content: string }[] }[]; }
export interface Document { path: string; content: string; title?: string; format?: 'markdown' | 'text' | 'goals'; readable?: boolean; truncated?: boolean; note?: string; pageCount?: number; paragraphCount?: number; selection?: MaterialSelection; selectionLabel?: string; rawContent?: string; goalsView?: GoalView; }
export interface Skill { source: 'project' | 'verymath'; path: string; directory?: string; name: string; title: string; description?: string; group?: string; mode?: 'guidance'; resources?: string[]; warnings?: string[]; }
export interface Message { id: string; order: number; role: 'user' | 'assistant'; content: string; createdAt: string; status?: 'running' | 'succeeded' | 'failed' | 'cancelled' | 'interrupted'; model?: string; profileName?: string; provider?: string; sources?: string[]; sourceNotes?: string[]; skill?: Skill; error?: string; }

export async function api<T>(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const response = await fetch('/api' + path, {
    method: options.method || 'GET', signal: options.signal,
    headers: options.body === undefined ? undefined : { 'Content-Type': 'application/json', 'X-Co-Math-Request': '1' },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || '操作未完成，请重试。');
  return result as T;
}
