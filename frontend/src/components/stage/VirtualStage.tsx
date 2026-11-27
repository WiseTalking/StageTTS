import type React from "react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fetchAvatarCues, type AvatarCuesResponse } from "../../services/avatarApi";
import { useProjectStore } from "../../store/useProjectStore";
import type { AvatarActionCue } from "../../types/stage";

declare global {
  interface Window {
    PIXI?: any;
  }
}

const LIVE2D_SCRIPTS = ["/live2d/live2dcubismcore.min.js", "/live2d/cubism4.min.js"];

const DEFAULT_MODELS = [
  { label: "Haru（官方样例）", url: "/assets/models/Haru/Haru.model3.json" },
  { label: "Hiyori（官方样例）", url: "/assets/models/Hiyori/Hiyori.model3.json" },
  { label: "Mark（官方样例·男）", url: "/assets/models/Mark/Mark.model3.json" },
  { label: "Natori（官方样例·男）", url: "/assets/models/Natori/Natori.model3.json" },
  { label: "Rice（官方样例）", url: "/assets/models/Rice/Rice.model3.json" },
];
let live2dLoader: Promise<boolean> | null = null;

function loadLive2DRuntime(): Promise<boolean> {
  if (live2dLoader) {
    return live2dLoader;
  }
  live2dLoader = new Promise<boolean>((resolve) => {
    let index = 0;
    const next = () => {
      if (index >= LIVE2D_SCRIPTS.length) {
        resolve(Boolean(window.PIXI?.live2d?.Live2DModel));
        return;
      }
      const script = document.createElement("script");
      script.src = LIVE2D_SCRIPTS[index];
      script.async = false;
      script.onload = () => {
        index += 1;
        next();
      };
      script.onerror = () => {
        index += 1;
        next();
      };
      document.head.appendChild(script);
    };
    next();
  });
  return live2dLoader;
}

const EMOTION_LABEL: Record<string, string> = {
  neutral: "平静",
  happy: "喜悦",
  angry: "愤怒",
  sad: "悲伤",
  whisper: "低语",
};

function lerpTrack(track: Array<[number, number]>, progress: number): number {
  if (!track.length) {
    return 0;
  }
  if (progress <= track[0][0]) {
    return track[0][1];
  }
  const last = track[track.length - 1];
  if (progress >= last[0]) {
    return last[1];
  }
  for (let i = 1; i < track.length; i += 1) {
    const [t1, v1] = track[i];
    if (progress <= t1) {
      const [t0, v0] = track[i - 1];
      const span = t1 - t0 || 1;
      const ratio = (progress - t0) / span;
      return v0 + (v1 - v0) * ratio;
    }
  }
  return last[1];
}

function activeCue(cues: AvatarActionCue[], time: number): AvatarActionCue | null {
  if (!cues.length) {
    return null;
  }
  const hit = cues.find((cue) => time >= cue.start && time <= cue.end);
  if (hit) {
    return hit;
  }
  // 落在句间：保留上一句的动作，避免形象瞬间僵住
  let previous: AvatarActionCue | null = null;
  for (const cue of cues) {
    if (cue.start <= time) {
      previous = cue;
    } else {
      break;
    }
  }
  return previous ?? cues[0];
}

function mouthAt(cue: AvatarActionCue | null, time: number): number {
  if (!cue || !cue.mouth?.length || !cue.mouth_fps) {
    return 0;
  }
  const index = Math.floor((time - cue.start) * cue.mouth_fps);
  if (index < 0 || index >= cue.mouth.length) {
    return 0;
  }
  return cue.mouth[index] ?? 0;
}

export const VirtualStage: React.FC = () => {
  const script = useProjectStore((s) => s.script);
  const currentTime = useProjectStore((s) => s.currentTime);
  const isPlaying = useProjectStore((s) => s.isPlaying);
  const setCurrentTime = useProjectStore((s) => s.setCurrentTime);
  const setIsPlaying = useProjectStore((s) => s.setIsPlaying);

  const canvasRef = useRef<HTMLDivElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const pixiRef = useRef<any>(null);
  const modelRef = useRef<any>(null);
  const syncingRef = useRef(false);

  const [cues, setCues] = useState<AvatarCuesResponse | null>(null);
  const [cueError, setCueError] = useState<string | null>(null);
  const [runtimeReady, setRuntimeReady] = useState(false);
  const [modelUrl, setModelUrl] = useState<string>("");
  const [modelInput, setModelInput] = useState("");
  const [modelError, setModelError] = useState<string | null>(null);

  const projectId = script?.project_id ?? null;
  const audioUrl = script?.media.output_video ?? null;

  const cueList = cues?.cues ?? [];
  const cue = useMemo(() => activeCue(cueList, currentTime), [cueList, currentTime]);
  const mouth = mouthAt(cue, currentTime);

  const speakerName = cue ? (script?.characters[cue.speaker]?.display_name ?? cue.speaker) : "";
  const speakerColor = cue ? (script?.characters[cue.speaker]?.color ?? "#3b82f6") : "#3b82f6";

  // 读取舞台时间轴
  useEffect(() => {
    if (!projectId) {
      setCues(null);
      return;
    }
    let cancelled = false;
    fetchAvatarCues(projectId)
      .then((data) => {
        if (!cancelled) {
          setCues(data);
          setCueError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setCueError(err instanceof Error ? err.message : "舞台时间轴读取失败");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  // 解析形象模型：优先当前说话人的配置，其次任一已配置角色
  const configuredModel = useMemo(() => {
    if (!script) {
      return "";
    }
    if (cue && script.characters[cue.speaker]?.avatar?.model_url) {
      return script.characters[cue.speaker]?.avatar?.model_url ?? "";
    }
    for (const character of Object.values(script.characters)) {
      if (character.avatar?.model_url) {
        return character.avatar.model_url;
      }
    }
    return "";
  }, [script, cue]);

  useEffect(() => {
    if (configuredModel) {
      setModelUrl(configuredModel);
      setModelInput(configuredModel);
      return;
    }
    const saved = projectId ? window.localStorage.getItem(`stage-model:${projectId}`) : null;
    setModelUrl(saved ?? "");
    setModelInput(saved ?? "");
  }, [configuredModel, projectId]);

  useEffect(() => {
    void loadLive2DRuntime().then((ok) => setRuntimeReady(ok));
  }, []);

  // 音频与播放状态同步
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    if (isPlaying) {
      void audio.play().catch(() => undefined);
    } else {
      audio.pause();
    }
  }, [isPlaying, audioUrl]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || syncingRef.current) {
      return;
    }
    if (Math.abs(audio.currentTime - currentTime) > 0.25) {
      syncingRef.current = true;
      audio.currentTime = currentTime;
      window.setTimeout(() => {
        syncingRef.current = false;
      }, 60);
    }
  }, [currentTime]);

  const applyLive2D = useCallback(
    (frame: AvatarActionCue | null, mouthValue: number) => {
      const model = modelRef.current;
      const core = model?.internalModel?.coreModel;
      if (!core) {
        return;
      }
      if (frame) {
        for (const [name, value] of Object.entries(frame.params)) {
          try {
            core.setParameterValueById(name, value, 1);
          } catch {
            /* 模型没有该参数时忽略 */
          }
        }
        const progress = frame.action_duration
          ? Math.min(1, Math.max(0, (currentTime - frame.start) / frame.action_duration))
          : 1;
        for (const [name, track] of Object.entries(frame.action_params)) {
          try {
            core.setParameterValueById(name, lerpTrack(track, progress), 1);
          } catch {
            /* 忽略未知参数 */
          }
        }
      }
      try {
        core.setParameterValueById("ParamMouthOpenY", mouthValue, 1);
      } catch {
        /* 无此参数 */
      }
    },
    [currentTime],
  );

  // 加载 Live2D 模型
  useEffect(() => {
    if (!runtimeReady || !modelUrl || !canvasRef.current) {
      return;
    }
    let disposed = false;
    const boot = async () => {
      const host = canvasRef.current;
      if (!host) {
        return;
      }
      try {
        const PIXI = window.PIXI;
        if (!PIXI) {
          setModelError("PIXI 运行时未就绪");
          return;
        }
        if (!pixiRef.current) {
          const app = new PIXI.Application({
            backgroundAlpha: 0,
            resizeTo: host,
            antialias: true,
          });
          host.appendChild(app.view as HTMLCanvasElement);
          pixiRef.current = app;
        }
        const app = pixiRef.current;
        if (modelRef.current) {
          app.stage.removeChild(modelRef.current);
          modelRef.current.destroy();
          modelRef.current = null;
        }
        const Live2DModel = PIXI.live2d.Live2DModel;
        const model = await Live2DModel.from(modelUrl);
        if (disposed) {
          model.destroy();
          return;
        }
        model.anchor.set(0.5, 0.5);
        const fit = () => {
          const width = app.renderer.width;
          const height = app.renderer.height;
          const scale = Math.min(width / model.width, height / model.height) * 1.6;
          model.scale.set(scale);
          model.position.set(width / 2, height / 2 + height * 0.18);
        };
        fit();
        app.stage.addChild(model);
        modelRef.current = model;
        setModelError(null);
      } catch (err) {
        setModelError(err instanceof Error ? err.message : "模型加载失败");
      }
    };
    void boot();
    return () => {
      disposed = true;
    };
  }, [runtimeReady, modelUrl]);

  // 每帧驱动参数
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      applyLive2D(cue, mouth);
      raf = window.requestAnimationFrame(tick);
    };
    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, [applyLive2D, cue, mouth]);

  const commitModel = () => {
    const value = modelInput.trim();
    if (!value) {
      return;
    }
    if (projectId) {
      window.localStorage.setItem(`stage-model:${projectId}`, value);
    }
    setModelUrl(value);
  };

  if (!script) {
    return (
      <div className="flex h-full items-center justify-center bg-[#111111] text-[12px] text-neutral-500">
        载入项目后显示虚拟舞台
      </div>
    );
  }

  const emotionLabel = cue ? (EMOTION_LABEL[cue.emotion] ?? cue.emotion) : "—";
  const actionLabel = cue?.action ?? "—";

  return (
    <div className="relative flex h-full flex-col bg-[#0d0d0d]">
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-[#242424] px-3 text-[11px] text-neutral-400">
        <div className="flex items-center gap-2">
          <span className="rounded bg-[#1c1c1c] px-1.5 py-0.5 text-[10px] text-neutral-300">虚拟舞台</span>
          <select
            value={modelUrl}
            onChange={(event) => {
              const value = event.target.value;
              setModelUrl(value);
              setModelInput(value);
              if (projectId) {
                window.localStorage.setItem(`stage-model:${projectId}`, value);
              }
            }}
            className="h-5 rounded border border-[#2a2a2a] bg-[#151515] px-1 text-[10px] text-neutral-300 outline-none"
          >
            {DEFAULT_MODELS.map((item) => (
              <option key={item.url} value={item.url}>
                {item.label}
              </option>
            ))}
            {modelUrl && !DEFAULT_MODELS.some((item) => item.url === modelUrl) && (
              <option value={modelUrl}>自定义模型</option>
            )}
          </select>
          <span className="text-neutral-500">口型 / 情绪 / 动作 由配音自动驱动</span>
        </div>
        <div className="flex items-center gap-3">
          <span>情绪：{emotionLabel}</span>
          <span>动作：{actionLabel}</span>
          <span>{currentTime.toFixed(2)}s</span>
        </div>
      </div>

      <div className="relative flex-1 overflow-hidden">
        <div ref={canvasRef} className="absolute inset-0" />

        {!modelUrl && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 px-6 text-center">
            <div
              className="relative flex h-40 w-40 items-center justify-center rounded-full border border-white/10"
              style={{ background: `radial-gradient(circle at 50% 35%, ${speakerColor}55, #101010 70%)` }}
            >
              <div className="flex flex-col items-center gap-2">
                <div className="flex gap-3">
                  <span
                    className="block rounded-full bg-white/85 transition-all"
                    style={{ width: 14, height: cue?.params.ParamEyeLOpen ? 6 + 8 * cue.params.ParamEyeLOpen : 12 }}
                  />
                  <span
                    className="block rounded-full bg-white/85 transition-all"
                    style={{ width: 14, height: cue?.params.ParamEyeROpen ? 6 + 8 * cue.params.ParamEyeROpen : 12 }}
                  />
                </div>
                <span
                  className="block rounded-full bg-white/80 transition-all"
                  style={{ width: 34, height: 6 + mouth * 22 }}
                />
              </div>
            </div>
            <div className="text-[12px] text-neutral-300">{speakerName || "等待台词"}</div>
            <div className="max-w-md text-[11px] leading-relaxed text-neutral-500">
              尚未配置 Live2D 模型。把模型放到 <code className="text-neutral-400">assets/models/&lt;名称&gt;/</code>
              （包含 <code className="text-neutral-400">.model3.json</code>），然后在下方填入 URL。
            </div>
            <div className="flex items-center gap-2">
              <input
                value={modelInput}
                onChange={(event) => setModelInput(event.target.value)}
                placeholder="/assets/models/host_a/host_a.model3.json"
                className="h-7 w-80 rounded border border-[#2a2a2a] bg-[#151515] px-2 text-[11px] text-neutral-200 outline-none focus:border-[#3a3a3a]"
              />
              <button
                type="button"
                onClick={commitModel}
                className="h-7 rounded bg-[#2a2a2a] px-2 text-[11px] text-neutral-200 hover:bg-[#333]"
              >
                加载
              </button>
            </div>
            {!runtimeReady && <div className="text-[10px] text-amber-500">Live2D 运行时未就绪</div>}
            {modelError && <div className="text-[10px] text-rose-400">{modelError}</div>}
          </div>
        )}

        {modelUrl && modelError && (
          <div className="absolute bottom-3 left-3 rounded bg-black/60 px-2 py-1 text-[10px] text-rose-300">
            {modelError}
          </div>
        )}

        {cueError && (
          <div className="absolute bottom-3 right-3 rounded bg-black/60 px-2 py-1 text-[10px] text-amber-300">
            {cueError}
          </div>
        )}
      </div>

      <div className="flex h-9 shrink-0 items-center gap-3 border-t border-[#242424] px-3">
        <button
          type="button"
          onClick={() => setIsPlaying(!isPlaying)}
          className="h-6 rounded bg-[#2a2a2a] px-3 text-[11px] text-neutral-200 hover:bg-[#343434]"
        >
          {isPlaying ? "暂停" : "播放"}
        </button>
        <button
          type="button"
          onClick={() => setCurrentTime(0)}
          className="h-6 rounded bg-[#1e1e1e] px-3 text-[11px] text-neutral-400 hover:bg-[#2a2a2a]"
        >
          回到开头
        </button>
        <div className="relative h-1 flex-1 overflow-hidden rounded bg-[#1c1c1c]">
          <div
            className="absolute inset-y-0 left-0 bg-[#3b82f6]"
            style={{ width: `${(currentTime / Math.max(1, script.media.duration ?? 1)) * 100}%` }}
          />
        </div>
        <span className="text-[11px] text-neutral-500">
          {cue ? `#${cue.segment_id} ${speakerName}` : "句间"}
        </span>
      </div>

      {audioUrl && (
        <audio
          ref={audioRef}
          src={audioUrl}
          onTimeUpdate={(event) => {
            if (!syncingRef.current) {
              setCurrentTime(event.currentTarget.currentTime);
            }
          }}
          onEnded={() => setIsPlaying(false)}
          className="hidden"
        />
      )}
    </div>
  );
};
