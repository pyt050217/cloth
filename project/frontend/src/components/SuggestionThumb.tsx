/**
 * 购衣建议的类别示意图形（纯 SVG）。
 *
 * 提醒：这些图是**类别示意**，不是商品照片，也不是对 AI 建议的单品还原。
 * 页面上必须与「示意」字样一起出现，不能冒充真实商品。
 */

const CATEGORY_SHAPES: Record<string, { path: string; label: string }> = {
  top: {
    label: '上衣',
    path: 'M22 12 L34 6 H46 L58 12 L52 24 L47 22 V44 H33 V22 L28 24 Z',
  },
  trousers: {
    label: '裤子',
    path: 'M30 6 H50 L54 44 H44 L40 22 L36 44 H26 Z',
  },
  skirt: {
    label: '裙子',
    path: 'M32 6 H48 L60 44 H20 Z',
  },
  dress: {
    label: '连衣裙',
    path: 'M30 6 H50 L46 22 L60 46 H20 L34 22 Z',
  },
  shoes: {
    label: '鞋',
    path: 'M18 36 H34 V28 H42 L58 36 V42 H18 Z',
  },
}

export function SuggestionThumb({
  category,
  color,
  name,
}: {
  category: string
  color: string
  name: string
}) {
  const shape = CATEGORY_SHAPES[category] ?? CATEGORY_SHAPES.top
  const fill = colorHex(color)
  return (
    <div className="suggestion-thumb" title={`${name}（类别示意，非商品照片）`}>
      <svg viewBox="0 0 80 52" role="img" aria-label={`${shape.label}类别示意`}>
        <rect x="0" y="0" width="80" height="52" rx="10" fill="#f0f2f5" />
        <path d={shape.path} fill={fill} stroke="#1f2933" strokeWidth="1.2" />
      </svg>
      <span className="suggestion-thumb-label">示意 · {shape.label}</span>
    </div>
  )
}

function colorHex(name: string): string {
  const table: Record<string, string> = {
    黑: '#1f1f22',
    白: '#f2f2f0',
    灰: '#8a8f98',
    米: '#d9cdb8',
    蓝: '#3d6fb4',
    藏青: '#28324e',
    棕: '#7a5230',
    红: '#b03a3a',
    绿: '#3f7a4f',
    黄: '#d9b23c',
    粉: '#d98fa8',
    紫: '#6b4f8a',
    橙: '#d97b3c',
  }
  for (const [key, value] of Object.entries(table)) {
    if (name.includes(key)) return value
  }
  return '#5b7cae'
}
