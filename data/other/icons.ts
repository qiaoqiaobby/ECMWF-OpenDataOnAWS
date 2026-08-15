/**
 * 飞机 SVG 图标集
 * 源自 FlightRadarAPINode/src/icons.js，适配 TypeScript
 * viewBox: 0 0 100 100
 */

/** 双发客机 (A320/B737) — 圆润机鼻、平滑翼尖 */
const PLANE_TWIN_ENGINE = `
  <g stroke="#1e293b" stroke-width="5" stroke-linejoin="round" stroke-linecap="round" fill="#1e293b">
    <path d="M 46 15 C 46 5, 54 5, 54 15 L 52.5 85 C 52.5 95, 47.5 95, 47.5 85 Z" />
    <path d="M 47 40 L 15 63 C 12 65, 12 68, 14 68 L 48 55 Z" />
    <path d="M 53 40 L 85 63 C 88 65, 88 68, 86 68 L 52 55 Z" />
    <path d="M 31 46 C 31 43, 35 43, 35 46 L 35 52 C 35 55, 31 55, 31 52 Z" />
    <path d="M 65 46 C 65 43, 69 43, 69 46 L 69 52 C 69 55, 65 55, 65 52 Z" />
    <path d="M 48 78 L 26 86 C 24 87, 24 89, 26 89 L 48 85 Z" />
    <path d="M 52 78 L 74 86 C 76 87, 76 89, 74 89 L 52 85 Z" />
  </g>
  <g fill="COLORPLACEHOLDER">
    <path d="M 46 15 C 46 5, 54 5, 54 15 L 52.5 85 C 52.5 95, 47.5 95, 47.5 85 Z" />
    <path d="M 47 40 L 15 63 C 12 65, 12 68, 14 68 L 48 55 Z" />
    <path d="M 53 40 L 85 63 C 88 65, 88 68, 86 68 L 52 55 Z" />
    <path d="M 31 46 C 31 43, 35 43, 35 46 L 35 52 C 35 55, 31 55, 31 52 Z" />
    <path d="M 65 46 C 65 43, 69 43, 69 46 L 69 52 C 69 55, 65 55, 65 52 Z" />
    <path d="M 48 78 L 26 86 C 24 87, 24 89, 26 89 L 48 85 Z" />
    <path d="M 52 78 L 74 86 C 76 87, 76 89, 74 89 L 52 85 Z" />
  </g>
`;

/** 四发宽体客机 (A380/B747) — 庞大机身、大后掠角双层机翼 */
const PLANE_WIDE_BODY = `
  <g stroke="#1e293b" stroke-width="5" stroke-linejoin="round" stroke-linecap="round" fill="#1e293b">
    <path d="M 44 12 C 44 -2, 56 -2, 56 12 L 53 88 C 53 98, 47 98, 47 88 Z" />
    <path d="M 45 35 L 8 68 C 5 71, 6 74, 9 73 L 47 56 Z" />
    <path d="M 55 35 L 92 68 C 95 71, 94 74, 91 73 L 53 56 Z" />
    <path d="M 31 46 C 31 43, 35 43, 35 46 L 35 54 C 35 57, 31 57, 31 54 Z" />
    <path d="M 65 46 C 65 43, 69 43, 69 46 L 69 54 C 69 57, 65 57, 65 54 Z" />
    <path d="M 18 56 C 18 53, 22 53, 22 56 L 22 62 C 22 65, 18 65, 18 62 Z" />
    <path d="M 78 56 C 78 53, 82 53, 82 56 L 82 62 C 82 65, 78 65, 78 62 Z" />
    <path d="M 48 80 L 18 92 C 15 93, 16 96, 19 95 L 48 87 Z" />
    <path d="M 52 80 L 82 92 C 85 93, 84 96, 81 95 L 52 87 Z" />
  </g>
  <g fill="COLORPLACEHOLDER">
    <path d="M 44 12 C 44 -2, 56 -2, 56 12 L 53 88 C 53 98, 47 98, 47 88 Z" />
    <path d="M 45 35 L 8 68 C 5 71, 6 74, 9 73 L 47 56 Z" />
    <path d="M 55 35 L 92 68 C 95 71, 94 74, 91 73 L 53 56 Z" />
    <path d="M 31 46 C 31 43, 35 43, 35 46 L 35 54 C 35 57, 31 57, 31 54 Z" />
    <path d="M 65 46 C 65 43, 69 43, 69 46 L 69 54 C 69 57, 65 57, 65 54 Z" />
    <path d="M 18 56 C 18 53, 22 53, 22 56 L 22 62 C 22 65, 18 65, 18 62 Z" />
    <path d="M 78 56 C 78 53, 82 53, 82 56 L 82 62 C 82 65, 78 65, 78 62 Z" />
    <path d="M 48 80 L 18 92 C 15 93, 16 96, 19 95 L 48 87 Z" />
    <path d="M 52 80 L 82 92 C 85 93, 84 96, 81 95 L 52 87 Z" />
  </g>
`;

const WIDE_BODY_CODES = ["A380", "A340", "B747", "B744", "B748", "A346", "A388"];

/**
 * 根据机型代码选择对应的 SVG 图标模板
 * @param aircraftCode - 机型代码（如 A320, B747）
 */
function getPlaneIconByType(aircraftCode: string): string {
  if (!aircraftCode) return PLANE_TWIN_ENGINE;
  const code = aircraftCode.toUpperCase();
  if (WIDE_BODY_CODES.some((t) => code.includes(t))) return PLANE_WIDE_BODY;
  return PLANE_TWIN_ENGINE;
}

/**
 * 生成完整的飞机 SVG 标签（用于 Leaflet divIcon）
 * @param size - 图标尺寸（px）
 * @param rotation - 航向旋转角度
 * @param color - 飞机填充色
 * @param aircraftCode - 机型代码，决定双发/四发图标
 */
export function makePlaneSvg(
  size: number,
  rotation: number,
  color = "#FFCC00",
  aircraftCode = "",
): string {
  const content = getPlaneIconByType(aircraftCode).replace(/COLORPLACEHOLDER/g, color);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="${size}" height="${size}">
    <g transform="rotate(${rotation}, 50, 50)">${content}</g>
  </svg>`;
}
