import { X } from "lucide-react";
import type React from "react";
import { useMemo } from "react";
import { LIVE2D_MODELS } from "../../lib/live2dModels";
import { useProjectStore } from "../../store/useProjectStore";

/** 角色卡片墙（弹层）：总览所有角色的形象、参考音、权重与出场片段数。 */
export const CharacterWallPanel: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const script = useProjectStore((s) => s.script);
  const selectedSegmentId = useProjectStore((s) => s.selectedSegmentId);
  const updateSegmentLocal = useProjectStore((s) => s.updateSegmentLocal);
  const updateCharacter = useProjectStore((s) => s.updateCharacter);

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

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6" onClick={onClose}>
      <div
        className="max-h-[80vh] w-full max-w-3xl overflow-hidden rounded-lg border border-white/10 bg-[#161616] shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex h-10 items-center justify-between border-b border-white/10 px-3">
          <div className="flex items-center gap-2 text-[12px] text-neutral-200">
            <span className="font-medium">角色墙</span>
            <span className="text-neutral-500">
              {entries.length} 个角色
              {selectedSegment ? `｜当前片段 #${selectedSegment.id}` : "｜未选中片段"}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex h-7 w-7 items-center justify-center rounded hover:bg-white/10"
          >
            <X className="h-4 w-4 text-neutral-400" />
          </button>
        </div>

        <div className="max-h-[calc(80vh-2.5rem)] overflow-y-auto p-3">
          {!entries.length && <div className="p-6 text-center text-[12px] text-neutral-500">还没有角色</div>}
          <div className="grid grid-cols-3 gap-2">
            {entries.map(([speaker, character]) => {
              const refs = Object.values(character.emotion_refs ?? {}).filter((ref) => ref?.wav);
              const model = LIVE2D_MODELS.find((item) => item.url === character.avatar?.model_url);
              const hasWeights = Boolean(character.gpt_weights || character.sovits_weights);
              const segmentCount = stats.get(speaker) ?? 0;
              const isSelected = selectedSegment?.speaker === speaker;
              return (
                <div
                  key={speaker}
                  className={
                    "flex flex-col gap-2 rounded border p-2.5 " +
                    (isSelected ? "border-sky-500/60 bg-sky-500/10" : "border-white/10 bg-white/[0.03]")
                  }
                >
                  <div className="flex items-center gap-2">
                    <span
                      className="h-3 w-3 shrink-0 rounded-full"
                      style={{ backgroundColor: character.color || "#3b82f6" }}
                    />
                    <span className="min-w-0 flex-1 truncate text-[12px] text-neutral-100">
                      {character.display_name || speaker}
                    </span>
                    {hasWeights && (
                      <span className="shrink-0 rounded bg-emerald-500/20 px-1 text-[9px] text-emerald-300">权重</span>
                    )}
                  </div>

                  <div className="space-y-0.5 text-[10px] text-neutral-500">
                    <div className="truncate">形象：{model ? model.label : "未绑定"}</div>
                    <div>
                      参考音 {refs.length} 条｜出场 {segmentCount} 段
                    </div>
                    <div className="truncate font-mono text-[9px] text-neutral-600">{speaker}</div>
                  </div>

                  <div className="flex flex-wrap gap-1">
                    {LIVE2D_MODELS.map((item) => (
                      <button
                        key={item.url}
                        type="button"
                        onClick={() =>
                          updateCharacter(speaker, { avatar: { type: "live2d", model_url: item.url } })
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

                  <button
                    type="button"
                    disabled={!selectedSegment}
                    onClick={() =>
                      selectedSegment &&
                      updateSegmentLocal({ id: selectedSegment.id, speaker })
                    }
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
