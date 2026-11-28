"""产品配置：文案、字段、样例和主题只在这里改。"""

PRODUCT = {
  "name": "Site Walk",
  "scope": "local",
  "slug": "site-walk",
  "pkg": "site_walk",
  "cn": "现场巡检",
  "kicker": "逐项可复验的现场问题单",
  "headline": "修完没有，回到原来那一格看。",
  "deck": "按区域登记问题、责任人和修前证据；复验只认对应问题的修后记录，退回项继续留在现场。",
  "action": "汇总未结问题",
  "steps": [
    "按区域登记问题",
    "分配责任与等级",
    "复验并导出未结"
  ],
  "fields": [
    {
      "name": "items",
      "label": "问题（area,item,level,owner,status,photo）",
      "rows": 7
    },
    {
      "name": "checks",
      "label": "复验（item,result,note）",
      "rows": 6
    }
  ],
  "sample": {
    "items": "area,item,level,owner,status,photo\nA区,W01,高,水电组,待修,IMG-01\nA区,W02,中,瓦工,已修,IMG-02\nB区,W03,高,木工,待修,IMG-03\nB区,W04,低,油漆,待修,\nC区,W05,中,水电组,已修,IMG-05\nC区,W06,高,项目经理,待修,IMG-06",
    "checks": "item,result,note\nW02,pass,平整\nW05,fail,仍有划痕\nW01,fail,未到现场"
  },
  "theme": {
    "bg": "#ecece7",
    "surface": "#fbfbf6",
    "ink": "#2b302b",
    "muted": "#6c726a",
    "line": "#d4d7cc",
    "accent": "#c27a1e",
    "accent2": "#3f6350",
    "radius": "6px",
    "font": "system-ui, sans-serif",
    "serif": "Georgia, serif"
  },
  "layout": "board"
}
