import { ImagePlus, X } from "lucide-react";
import type React from "react";
import { useMemo, useRef, useState } from "react";
import { LIVE2D_MODELS } from "../../lib/live2dModels";
import { useProjectStore } from "../../store/useProjectStore";

/** 角色配置面板（弹层）：头像、配色、名称、形象模型、参考音与出场统计。 */
export const CharacterWallPanel: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const script = useProjectStore((s) => s.script);
  const selectedSegmentId = useProjectStore((s) => s.selectedSegmentId);
  const updateSegmentLocal = useProjectStore((s) => s.updateSegmentLocal);
  const updateCharacter = useProjectStore((s) => s.updateCharacter);
  const setScript = useProjectStore((s) => s.setScript);

  const [uploading, setUploading] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const fileInputs = useRef<Record<string, HTMLInputElement | null>>({});

  const stats = useMemo(() => {
    const counts = new Map<string, number>();
    for (const segment of script?.segments ?? []) {
      counts.set(segment.speaker, (counts.get(segment.speaker) ?? 0) + 1);
    }
    return counts;
  }, [script]);

  if (!script) {
    return null;
  }

  const entries = Object.entries(script.characters);
  const selectedSegment = script.segments.find((segment) => segment.id === selectedSegmentId) ?? null;

  const uploadAvatar = async (speaker: string, file: File) => {
    setUploading(speaker);
    setMessage("");
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch(
        `/api/projects/${encodeURIComponent(script.project_id)}/characters/${encodeURIComponent(speaker)}/avatar-image`,
        { method: "POST", body: form },
      );
      if (!response.ok) {
        throw new Error(`上传失败（${response.status}）`);
      }
      const data = (await response.json()) as { script: typeof script };
      setScript(data.script);
      setMessage("头像已更新");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploading(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6" onClick={onClose}>
      <div
        className="max-h-[84vh] w-full max-w-4xl overflow-hidden rounded-lg border border-white/10 bg-[#161616] shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex h-10 items-center justify-between border-b border-white/10 px-3">
          <div className="flex items-center gap-2 text-[12px] text-neutral-200">
            <span className="font-medium">角色配置</span>
            <span className="text-neutral-500">
              {entries.length} 个角色
              {selectedSegment ? `｜当前片段 #${selectedSegment.id}` : "｜未选中片段"}
            </span>
            {message && <span className="text-emerald-400">{message}</span>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex h-7 w-7 items-center justify-center rounded hover:bg-white/10"
          >
            <X className="h-4 w-4 text-neutral-400" />
          </button>
        </div>

        <div className="max-h-[calc(84vh-2.5rem)] overflow-y-auto p-3">
          {!entries.length && <div className="p-6 text-center text-[12px] text-neutral-500">还没有角色</div>}
          <div className="grid grid-cols-3 gap-2">
            {entries.map(([speaker, character]) => {
              const refs = Object.values(character.emotion_refs ?? {}).filter((ref) => ref?.wav);
              const model = LIVE2D_MODELS.find((item) => item.url === character.avatar?.model_url);
              const hasWeights = Boolean(character.gpt_weights || character.sovits_weights);
              const segmentCount = stats.get(speaker) ?? 0;
              const isSelected = selectedSegment?.speaker === speaker;
              const imageUrl = character.avatar?.image_url ?? null;
              return (
                <div
                  key={speaker}
                  className={
                    "flex flex-col gap-2 rounded border p-2.5 " +
                    (isSelected ? "border-sky-500/60 bg-sky-500/10" : "border-white/10 bg-white/[0.03]")
                  }
                >
                  <div className="flex items-center gap-2">
                    <div
                      className="relative flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-full border border-white/10"
                      style={{ backgroundColor: character.color || "#3b82f6" }}
                    >
                      {imageUrl ? (
                        <img src={imageUrl} alt={character.display_name} className="h-full w-full object-cover" />
                      ) : (
                        <span className="text-[14px] font-medium text-white/90">
                          {(character.display_name || speaker).slice(0, 1)}
                        </span>
                      )}
                    </div>
                    <div className="min-w-0 flex-1 space-y-1">
                      <input
                        value={character.display_name}
                        onChange={(event) => updateCharacter(speaker, { display_name: event.target.value })}
                        className="h-6 w-full rounded border border-white/10 bg-black/30 px-1.5 text-[12px] text-neutral-100 outline-none focus:border-sky-500/60"
                      />
                      <div className="flex items-center gap-1.5">
                        <input
                          type="color"
                          value={character.color || "#3b82f6"}
                          onChange={(event) => updateCharacter(speaker, { color: event.target.value })}
                          className="h-5 w-6 cursor-pointer rounded border border-white/10 bg-transparent"
                          title="轨道颜色"
                        />
                        {hasWeights && (
                          <span className="rounded bg-emerald-500/20 px-1 text-[9px] text-emerald-300">权重</span>
                        )}
                        <span className="truncate text-[9px] text-neutral-500">{speaker.split("_").pop()}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-[10px] text-neutral-500">
                    <span className="truncate">形象：{model ? model.label.split("（")[0] : "未绑定"}</span>
                    <span>
                      {refs.length} 参考音 · {segmentCount} 段
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-1">
                    {LIVE2D_MODELS.map((item) => (
                      <button
                        key={item.url}
                        type="button"
                        onClick={() =>
                          updateCharacter(speaker, {
                            avatar: {
                              type: "live2d",
                              model_url: item.url,
                              image_url: character.avatar?.image_url ?? null,
                            },
                          })
                        }
                        className={
                          "rounded px-1.5 py-0.5 text-[9px] " +
                          (character.avatar?.model_url === item.url
                            ? "bg-sky-500/30 text-sky-200"
                            : "bg-white/[0.06] text-neutral-400 hover:bg-white/[0.12]")
                        }
                      >
                        {item.label.split("（")[0]}
                      </button>
                    ))}
                  </div>

                  <div className="flex items-center gap-1">
                    <input
                      ref={(element) => {
                        fileInputs.current[speaker] = element;
                      }}
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      className="hidden"
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        if (file) {
                          void uploadAvatar(speaker, file);
                        }
                        event.target.value = "";
                      }}
                    />
                    <button
                      type="button"
                      disabled={uploading === speaker}
                      onClick={() => fileInputs.current[speaker]?.click()}
                      className="flex flex-1 items-center justify-center gap-1 rounded bg-[#2a2a2a] py-1 text-[10px] text-neutral-200 hover:bg-[#343434] disabled:opacity-50"
                    >
                      <ImagePlus className="h-3 w-3" />
                      {uploading === speaker ? "上传中…" : "上传头像"}
                    </button>
                  </div>

                  <button
                    type="button"
                    disabled={!selectedSegment}
                    onClick={() => selectedSegment && updateSegmentLocal({ id: selectedSegment.id, speaker })}
                    className="rounded bg-[#2a2a2a] py-1 text-[10px] text-neutral-200 hover:bg-[#343434] disabled:opacity-40"
                  >
                    {selectedSegment ? `把片段 #${selectedSegment.id} 指派给该角色` : "先在时间轴选中片段"}
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
