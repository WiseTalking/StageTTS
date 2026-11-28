import { RefreshCw, X } from "lucide-react";
import type React from "react";
import { useCallback, useEffect, useState } from "react";
import { useProjectStore } from "../../store/useProjectStore";

interface JobRow {
  id: string;
  project_id: string;
  kind: string;
  status: string;
  message: string;
  created_at: number;
  duration: number;
}

const KIND_LABEL: Record<string, string> = {
  parse: "解析",
  translate: "翻译",
  synthesize: "合成",
  render: "导出",
};

const STATUS_STYLE: Record<string, string> = {
  running: "bg-sky-500/20 text-sky-300",
  done: "bg-emerald-500/20 text-emerald-300",
  error: "bg-rose-500/20 text-rose-300",
  interrupted: "bg-amber-500/20 text-amber-300",
};

/** 任务历史（SQLite 持久化）：后端重启后仍能看到上次跑到哪一步。 */
export const JobsPanel: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const script = useProjectStore((s) => s.script);
  const [jobs, setJobs] = useState<JobRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const query = script ? `?project_id=${encodeURIComponent(script.project_id)}&limit=40` : "?limit=40";
      const response = await fetch(`/api/jobs${query}`);
      if (!response.ok) {
        throw new Error(`读取失败（${response.status}）`);
      }
      const data = (await response.json()) as { jobs: JobRow[] };
      setJobs(data.jobs ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取任务失败");
    } finally {
      setLoading(false);
    }
  }, [script]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6" onClick={onClose}>
      <div
        className="max-h-[80vh] w-full max-w-2xl overflow-hidden rounded-lg border border-white/10 bg-[#161616] shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex h-10 items-center justify-between border-b border-white/10 px-3">
          <div className="flex items-center gap-2 text-[12px] text-neutral-200">
            <span className="font-medium">任务历史</span>
            <span className="text-neutral-500">共 {jobs.length} 条</span>
            {error && <span className="text-rose-400">{error}</span>}
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void load()}
              className="flex h-7 w-7 items-center justify-center rounded hover:bg-white/10"
              title="刷新"
            >
              <RefreshCw className={loading ? "h-3.5 w-3.5 animate-spin text-neutral-400" : "h-3.5 w-3.5 text-neutral-400"} />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="flex h-7 w-7 items-center justify-center rounded hover:bg-white/10"
            >
              <X className="h-4 w-4 text-neutral-400" />
            </button>
          </div>
        </div>

        <div className="max-h-[calc(80vh-2.5rem)] overflow-y-auto p-2">
          {!jobs.length && !loading && (
            <div className="p-6 text-center text-[12px] text-neutral-500">还没有任务记录</div>
          )}
          <div className="space-y-1">
            {jobs.map((job) => (
              <div
                key={job.id}
                className="flex items-center gap-2 rounded border border-white/10 bg-white/[0.03] px-2 py-1.5 text-[11px]"
              >
                <span className={"rounded px-1.5 py-0.5 text-[10px] " + (STATUS_STYLE[job.status] ?? "bg-white/10 text-neutral-300")}>
                  {job.status}
                </span>
                <span className="w-12 shrink-0 text-neutral-300">{KIND_LABEL[job.kind] ?? job.kind}</span>
                <span className="min-w-0 flex-1 truncate text-neutral-500">{job.message || job.project_id}</span>
                <span className="shrink-0 text-neutral-500">{job.duration.toFixed(1)}s</span>
                <span className="shrink-0 text-neutral-600">
                  {new Date(job.created_at * 1000).toLocaleTimeString("zh-CN", { hour12: false })}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
