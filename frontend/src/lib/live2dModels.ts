/** 内置的免费 Live2D 样例模型（Free Material License，可本地/教学使用）。 */
export interface Live2DModelOption {
  label: string;
  url: string;
  note: string;
}

export const LIVE2D_MODELS: Live2DModelOption[] = [
  {
    label: "Mao（官方样例·双臂全身）",
    url: "/assets/models/mao/Mao.model3.json",
    note: "132 参数，含双臂三段与手腕，挥手/鼓掌/指向都能表现",
  },
  {
    label: "hibiki（官方样例·全身）",
    url: "/assets/models/hibiki/hibiki.model3.json",
    note: "25 参数，只有单臂，肢体表现有限",
  },
  {
    label: "Hiyori（官方样例·双臂）",
    url: "/assets/models/Hiyori/Hiyori.model3.json",
    note: "70 参数，含双臂与手部",
  },
  {
    label: "Haru（官方样例）",
    url: "/assets/models/Haru/Haru.model3.json",
    note: "表情完整，手臂参数存在但绑定较弱",
  },
  {
    label: "Natori（官方样例·男）",
    url: "/assets/models/Natori/Natori.model3.json",
    note: "96 参数，多段手臂骨骼",
  },
  {
    label: "Rice（官方样例）",
    url: "/assets/models/Rice/Rice.model3.json",
    note: "96 参数，非人类形象",
  },
  {
    label: "Mark（官方样例·男）",
    url: "/assets/models/Mark/Mark.model3.json",
    note: "轻量，参数少，只适合口型测试",
  },
];

export function modelByUrl(url: string | null | undefined): Live2DModelOption | undefined {
  if (!url) {
    return undefined;
  }
  return LIVE2D_MODELS.find((item) => item.url === url);
}
