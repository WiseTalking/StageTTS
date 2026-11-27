/** 内置的免费 Live2D 样例模型（Free Material License，可本地/教学使用）。 */
export interface Live2DModelOption {
  label: string;
  url: string;
  note: string;
}

export const LIVE2D_MODELS: Live2DModelOption[] = [
  {
    label: "Haru（官方样例·半身）",
    url: "/assets/models/Haru/Haru.model3.json",
    note: "参数完整，口型/眉眼/头部都有；无手臂",
  },
  {
    label: "Hiyori（官方样例）",
    url: "/assets/models/Hiyori/Hiyori.model3.json",
    note: "表情丰富，适合女声对白",
  },
  {
    label: "Mark（官方样例·男）",
    url: "/assets/models/Mark/Mark.model3.json",
    note: "轻量，参数少，只适合口型测试",
  },
  {
    label: "Natori（官方样例·男）",
    url: "/assets/models/Natori/Natori.model3.json",
    note: "成熟男性形象，带表情集",
  },
  {
    label: "Rice（官方样例）",
    url: "/assets/models/Rice/Rice.model3.json",
    note: "非人类形象，演示用",
  },
];

export function modelByUrl(url: string | null | undefined): Live2DModelOption | undefined {
  if (!url) {
    return undefined;
  }
  return LIVE2D_MODELS.find((item) => item.url === url);
}
