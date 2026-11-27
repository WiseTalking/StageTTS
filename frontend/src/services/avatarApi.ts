import type { AvatarActionCue } from "../types/stage";

const API_BASE = "/api";

export interface AvatarCatalogEntry {
  id: string;
  label: string;
  aliases: string[];
  duration: number;
  curve: string;
  vrm_expression: string;
  params: Record<string, Array<[number, number]>>;
}

export interface AvatarCatalog {
  actions: AvatarCatalogEntry[];
  emotions: Record<string, Record<string, number>>;
  vrm_emotions: Record<string, string>;
}

export interface AvatarCuesResponse {
  project_id: string;
  fps: number;
  duration: number | null;
  cues: AvatarActionCue[];
}

export async function fetchAvatarCatalog(): Promise<AvatarCatalog> {
  const response = await fetch(`${API_BASE}/avatar/catalog`);
  if (!response.ok) {
    throw new Error(`动作目录读取失败（${response.status}）`);
  }
  return (await response.json()) as AvatarCatalog;
}

export async function fetchAvatarCues(projectId: string, includeMouth = true): Promise<AvatarCuesResponse> {
  const params = new URLSearchParams({ include_mouth: String(includeMouth) });
  const response = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/avatar/cues?${params}`);
  if (!response.ok) {
    throw new Error(`舞台时间轴读取失败（${response.status}）`);
  }
  return (await response.json()) as AvatarCuesResponse;
}
