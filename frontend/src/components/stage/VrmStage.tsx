import type React from "react";
import { useEffect, useRef, useState } from "react";
import type { AvatarActionCue } from "../../types/stage";

/**
 * VRM 预览舞台：three.js + @pixiv/three-vrm，按需动态加载。
 * 复用虚拟舞台的 cue（情绪/动作/口型包络），只做应用内预览，不做导出。
 */

const EMOTION_EXPRESSION: Record<string, string> = {
  happy: "happy",
  angry: "angry",
  sad: "sad",
  whisper: "relaxed",
  neutral: "neutral",
};

/** 动作 → 骨骼旋转（弧度），键为 humanoid 标准骨骼名。 */
const ACTION_BONES: Record<string, Record<string, [number, number, number]>> = {
  nod: { head: [0.35, 0, 0] },
  shake_head: { head: [0, 0.4, 0] },
  bow: { head: [0.5, 0, 0], spine: [0.25, 0, 0] },
  tilt_left: { head: [0, 0, 0.35] },
  tilt_right: { head: [0, 0, -0.35] },
  look_left: { head: [0, 0.45, 0] },
  look_right: { head: [0, -0.45, 0] },
  surprised: { spine: [-0.2, 0, 0], head: [-0.15, 0, 0] },
  think: { head: [0, 0.2, 0.25] },
  wave: { rightUpperArm: [0, 0, 1.1], rightLowerArm: [0, 0, 0.6] },
  clap: { leftUpperArm: [0, 0, -0.9], rightUpperArm: [0, 0, 0.9] },
  stretch: { leftUpperArm: [0, 0, -1.5], rightUpperArm: [0, 0, 1.5] },
  point: { rightUpperArm: [0.9, 0, 0.3] },
  step_back: { spine: [-0.25, 0, 0] },
  breath: { spine: [0.04, 0, 0] },
  idle: {},
};

interface VrmStageProps {
  modelUrl: string;
  cue: AvatarActionCue | null;
  mouth: number;
}

export const VrmStage: React.FC<VrmStageProps> = ({ modelUrl, cue, mouth }) => {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const vrmRef = useRef<any>(null);
  const mouthRef = useRef(0);
  const cueRef = useRef<AvatarActionCue | null>(null);
  const [status, setStatus] = useState("加载 VRM");
  const [error, setError] = useState("");

  mouthRef.current = mouth;
  cueRef.current = cue;

  useEffect(() => {
    let disposed = false;
    let renderer: any = null;
    let frame = 0;
    let clock: any = null;

    const boot = async () => {
      const host = hostRef.current;
      if (!host) {
        return;
      }
      try {
        setStatus("加载运行时");
        const THREE = await import("three");
        const { GLTFLoader } = await import("three/examples/jsm/loaders/GLTFLoader.js");
        const { VRMLoaderPlugin, VRMUtils } = await import("@pixiv/three-vrm");

        const scene = new THREE.Scene();
        const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 20);
        camera.position.set(0, 1.35, 2.2);

        renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
        renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
        renderer.setSize(host.clientWidth, host.clientHeight);
        host.appendChild(renderer.domElement);

        scene.add(new THREE.HemisphereLight(0xffffff, 0x554433, 1.1));
        const key = new THREE.DirectionalLight(0xffffff, 1.2);
        key.position.set(0.6, 2.2, 1.6);
        scene.add(key);
        const rim = new THREE.DirectionalLight(0x88aaff, 0.45);
        rim.position.set(-1.5, 1.2, -1.2);
        scene.add(rim);

        setStatus("加载模型");
        const loader = new GLTFLoader();
        loader.register((parser) => new VRMLoaderPlugin(parser));
        const gltf = await loader.loadAsync(modelUrl);
        if (disposed) {
          return;
        }
        const vrm = gltf.userData.vrm;
        VRMUtils.removeUnnecessaryVertices(gltf.scene);
        VRMUtils.combineSkeletons(gltf.scene);
        vrm.scene.rotation.y = Math.PI;
        scene.add(vrm.scene);
        vrmRef.current = vrm;

        // 按包围盒调整相机，保证全身入镜
        const box = new THREE.Box3().setFromObject(vrm.scene);
        const size = box.getSize(new THREE.Vector3());
        const center = box.getCenter(new THREE.Vector3());
        const distance = Math.max(size.y, 1) * 1.9;
        camera.position.set(center.x, center.y + size.y * 0.12, distance);
        camera.lookAt(center.x, center.y + size.y * 0.05, center.z);

        const resize = () => {
          if (!renderer || !host) {
            return;
          }
          renderer.setSize(host.clientWidth, host.clientHeight);
          camera.aspect = host.clientWidth / Math.max(1, host.clientHeight);
          camera.updateProjectionMatrix();
        };
        resize();
        window.addEventListener("resize", resize);

        const { Clock } = THREE;
        clock = new Clock();
        const blinkRef = { next: 1.5, value: 0 };

        const render = () => {
          if (disposed) {
            return;
          }
          frame = requestAnimationFrame(render);
          const delta = clock.getDelta();

          const activeCue = cueRef.current;
          const manager = vrm.expressionManager;
          if (manager) {
            // 表情：仅保留当前情绪
            for (const name of Object.values(EMOTION_EXPRESSION)) {
              if (name !== "neutral" && name !== "relaxed") {
                manager.setValue(name, 0);
              }
            }
            const expressionName = activeCue ? EMOTION_EXPRESSION[activeCue.emotion] : "neutral";
            if (expressionName === "neutral") {
              manager.setValue("happy", 0);
              manager.setValue("angry", 0);
              manager.setValue("sad", 0);
              manager.setValue("relaxed", 0);
            } else {
              manager.setValue(expressionName, 0.85);
            }
            manager.setValue("aa", mouthRef.current);

            // 眨眼
            blinkRef.next -= delta;
            if (blinkRef.next <= 0) {
              blinkRef.value = 1;
              blinkRef.next = 2 + Math.random() * 3;
            }
            blinkRef.value = Math.max(0, blinkRef.value - delta * 8);
            manager.setValue("blink", blinkRef.value);
          }

          // 动作：骨骼旋转（带回弹）
          const humanoid = vrm.humanoid;
          if (humanoid) {
            const boneTarget = (name: string) => humanoid.getNormalizedBoneNode(name);
            const head = boneTarget("head");
            const spine = boneTarget("spine");
            const leftArm = boneTarget("leftUpperArm");
            const rightArm = boneTarget("rightUpperArm");
            const leftLower = boneTarget("leftLowerArm");
            const rightLower = boneTarget("rightLowerArm");

            // 待机呼吸
            const t = performance.now() / 1000;
            if (spine) {
              spine.rotation.x = Math.sin(t * 1.1) * 0.02;
            }
            if (head) {
              head.rotation.y = Math.sin(t * 0.6) * 0.05;
            }

            const spec = activeCue ? ACTION_BONES[activeCue.action ?? "idle"] : undefined;
            if (spec) {
              const progress = activeCue?.action_duration
                ? Math.min(1, Math.max(0, (performance.now() / 1000 - 0) % activeCue.action_duration) / activeCue.action_duration)
                : 0;
              const curve = Math.sin(Math.PI * Math.min(1, progress));
              const apply = (node: any, angles?: [number, number, number]) => {
                if (!node || !angles) {
                  return;
                }
                node.rotation.x += angles[0] * curve;
                node.rotation.y += angles[1] * curve;
                node.rotation.z += angles[2] * curve;
              };
              apply(head, spec.head);
              apply(spine, spec.spine);
              apply(leftArm, spec.leftUpperArm);
              apply(rightArm, spec.rightUpperArm);
              apply(leftLower, spec.leftLowerArm);
              apply(rightLower, spec.rightLowerArm);
            }
          }

          vrm.update(delta);
          renderer.render(scene, camera);
        };
        render();
        setStatus("已加载");
        setError("");
      } catch (err) {
        console.error("[vrm] load failed", err);
        setStatus("加载失败");
        setError(err instanceof Error ? err.message : "VRM 加载失败");
      }
    };

    void boot();
    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      if (vrmRef.current) {
        try {
          vrmRef.current.scene?.parent?.remove(vrmRef.current.scene);
        } catch {
          /* ignore */
        }
        vrmRef.current = null;
      }
      if (renderer) {
        renderer.dispose();
        const canvas = renderer.domElement as HTMLCanvasElement | undefined;
        canvas?.parentElement?.removeChild(canvas);
      }
    };
  }, [modelUrl]);

  return (
    <div className="absolute inset-0">
      <div ref={hostRef} className="absolute inset-0" />
      <div className="pointer-events-none absolute left-3 top-3 rounded bg-black/50 px-2 py-1 text-[10px] text-neutral-300">
        VRM 预览｜{status}
        {error ? `：${error}` : ""}
      </div>
    </div>
  );
};
