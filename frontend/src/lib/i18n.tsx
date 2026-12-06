"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

export type Lang = "ar" | "en";

const dict = {
  // navigation
  overview: ["Executive Overview", "النظرة التنفيذية"],
  employees: ["AI Employees", "الموظفون الأذكياء"],
  orgChart: ["Organization Chart", "الهيكل التنظيمي"],
  chat: ["Agent Chat", "محادثة الموظفين"],
  command: ["Command Center", "مركز الأوامر"],
  activity: ["Live Activity", "النشاط المباشر"],
  engineering: ["Engineering", "الإدارة الهندسية"],
  marketing: ["Marketing", "التسويق"],
  projects: ["Project Management", "إدارة المشاريع"],
  tenders: ["Tenders", "المناقصات"],
  crm: ["CRM", "العملاء المحتملون"],
  email: ["Email", "البريد"],
  social: ["Social Media", "التواصل الاجتماعي"],
  calendar: ["Content Calendar", "تقويم المحتوى"],
  profile: ["Company Profile", "ملف الشركة"],
  documents: ["Documents", "المستندات"],
  knowledge: ["Knowledge Base", "قاعدة المعرفة"],
  approvals: ["Approval Center", "مركز الموافقات"],
  notifications: ["Notifications", "الإشعارات"],
  reports: ["Reports & Analytics", "التقارير والتحليلات"],
  automation: ["Automation", "الأتمتة"],
  integrations: ["Integrations", "التكاملات"],
  settings: ["System Settings", "إعدادات النظام"],
  groupCommand: ["Command", "القيادة"],
  groupDepartments: ["Departments", "الإدارات"],
  groupBusiness: ["Business", "الأعمال"],
  groupControl: ["Control", "التحكم"],
  // common
  appName: ["AI Engineering Office", "المكتب الهندسي الذكي"],
  search: ["Search tasks, agents, documents…", "ابحث في المهام والموظفين والمستندات…"],
  logout: ["Sign out", "تسجيل الخروج"],
  login: ["Sign in", "تسجيل الدخول"],
  email_: ["Email", "البريد الإلكتروني"],
  password: ["Password", "كلمة المرور"],
  noData: ["No data", "لا توجد بيانات"],
  noDataHint: ["Not enough real data yet — nothing is estimated.", "لا توجد بيانات حقيقية كافية بعد — لا نقوم بأي تقدير."],
  empty: ["Nothing here yet", "لا يوجد شيء بعد"],
  loading: ["Loading…", "جارٍ التحميل…"],
  save: ["Save", "حفظ"],
  cancel: ["Cancel", "إلغاء"],
  create: ["Create", "إنشاء"],
  add: ["Add", "إضافة"],
  open: ["Open", "فتح"],
  close: ["Close", "إغلاق"],
  send: ["Send", "إرسال"],
  refresh: ["Refresh", "تحديث"],
  status: ["Status", "الحالة"],
  priority: ["Priority", "الأولوية"],
  due: ["Due", "الاستحقاق"],
  agent: ["Agent", "الموظف"],
  department: ["Department", "الإدارة"],
  title: ["Title", "العنوان"],
  description: ["Description", "الوصف"],
  actions: ["Actions", "إجراءات"],
  all: ["All", "الكل"],
  approve: ["Approve", "موافقة"],
  reject: ["Reject", "رفض"],
  revise: ["Request revision", "طلب تعديل"],
  pause: ["Pause", "إيقاف مؤقت"],
  resume: ["Resume", "استئناف"],
  stopAll: ["Stop all automation", "إيقاف كل الأتمتة"],
  resumeAll: ["Resume automation", "استئناف الأتمتة"],
  automationStopped: ["All automation is stopped by the CEO", "كل الأتمتة متوقفة بأمر من الرئيس التنفيذي"],
  engineOff: ["AI engine is not connected", "محرك الذكاء الاصطناعي غير متصل"],
  engineOffHint: [
    "Free option: run `python -m app.cli claude-token`, sign in with your Claude plan, put the token in .env (CLAUDE_CODE_OAUTH_TOKEN) and restart. See Settings.",
    "الخيار المجاني: شغّل `python -m app.cli claude-token` وسجّل الدخول بحساب خطة Claude، ثم ضع الرمز في ملف ‎.env باسم CLAUDE_CODE_OAUTH_TOKEN وأعد التشغيل. التفاصيل في الإعدادات.",
  ],
  demo: ["DEMO", "تجريبي"],
  current: ["Current assignment", "المهمة الحالية"],
  none: ["None", "لا يوجد"],
  openTasks: ["Open tasks", "مهام مفتوحة"],
  completed: ["Completed", "مكتملة"],
  pending: ["Pending", "معلّقة"],
  newTask: ["New task", "مهمة جديدة"],
  newConversation: ["New conversation", "محادثة جديدة"],
  typeCommand: ["Type an instruction in Arabic or English…", "اكتب تعليماتك بالعربية أو الإنجليزية…"],
  typeMessage: ["Write a message…", "اكتب رسالة…"],
  ceo: ["CEO", "الرئيس التنفيذي"],
  kpis: ["KPIs", "مؤشرات الأداء"],
  memory: ["Memory", "الذاكرة"],
  timeline: ["Timeline", "الخط الزمني"],
  history: ["Task history", "سجل المهام"],
  overviewTab: ["Overview", "نظرة عامة"],
  markAllRead: ["Mark all as read", "تعليم الكل كمقروء"],
  upload: ["Upload", "رفع ملف"],
  download: ["Download", "تنزيل"],
  preview: ["Preview", "معاينة"],
  version: ["Version", "الإصدار"],
  run: ["Run now", "تشغيل الآن"],
  enabled: ["Enabled", "مفعّل"],
  disabled: ["Disabled", "معطّل"],
  schedule: ["Schedule", "الجدول"],
  lastRuns: ["Recent runs", "آخر التشغيلات"],
  generate: ["Generate", "إنشاء"],
  start: ["Start", "بدء"],
  connect: ["Connect", "ربط"],
  revoke: ["Revoke", "إلغاء الصلاحية"],
  demoMode: ["Use demo data", "استخدام بيانات تجريبية"],
  sync: ["Sync", "مزامنة"],
  approvalRequired: ["Requires CEO approval", "يتطلب موافقة الرئيس التنفيذي"],
  theme: ["Theme", "المظهر"],
  language: ["Language", "اللغة"],
  kanban: ["Kanban", "لوحة كانبان"],
  gantt: ["Timeline (Gantt)", "المخطط الزمني"],
  list: ["List", "قائمة"],
  note: ["Note", "ملاحظة"],
} as const;

export type DictKey = keyof typeof dict;

type Ctx = { lang: Lang; dir: "rtl" | "ltr"; t: (k: DictKey) => string; setLang: (l: Lang) => void; pick: (en?: string | null, ar?: string | null) => string };
const I18n = createContext<Ctx | null>(null);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>("ar");
  useEffect(() => {
    const saved = window.localStorage.getItem("aieo_lang") as Lang | null;
    if (saved === "en" || saved === "ar") setLangState(saved);
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  }, [lang]);
  const setLang = useCallback((l: Lang) => {
    window.localStorage.setItem("aieo_lang", l);
    setLangState(l);
  }, []);
  const t = useCallback((k: DictKey) => dict[k]?.[lang === "ar" ? 1 : 0] ?? String(k), [lang]);
  const pick = useCallback((en?: string | null, ar?: string | null) => (lang === "ar" ? ar || en || "" : en || ar || ""), [lang]);
  return <I18n.Provider value={{ lang, dir: lang === "ar" ? "rtl" : "ltr", t, setLang, pick }}>{children}</I18n.Provider>;
}

export function useI18n() {
  const c = useContext(I18n);
  if (!c) throw new Error("useI18n outside provider");
  return c;
}

/** Labels for enum values coming from the backend. */
export const ENUM_AR: Record<string, string> = {
  NEW: "جديدة", ASSIGNED: "مُسندة", IN_PROGRESS: "قيد التنفيذ", INTERNAL_REVIEW: "مراجعة داخلية", REVISION: "تعديل",
  CEO_APPROVAL: "بانتظار موافقة الرئيس", COMPLETED: "مكتملة", BLOCKED: "متوقفة", OVERDUE: "متأخرة", REJECTED: "مرفوضة",
  CANCELLED: "ملغاة", low: "منخفضة", normal: "عادية", high: "عالية", urgent: "عاجلة", critical: "حرجة",
  pending: "معلّقة", approved: "موافق عليها", rejected: "مرفوضة", revision_requested: "طُلب تعديل", executed: "نُفّذت", failed: "فشلت",
  active: "نشط", paused: "متوقف مؤقتاً", working: "يعمل الآن", queued: "في الطابور", available: "متاح", busy: "مشغول", blocked: "متوقف", idle: "متاح",
  technical: "المكتب الفني", marketing: "التسويق", project_management: "إدارة المشاريع", business_development: "تطوير الأعمال",
  tenders: "المناقصات", executive: "الإدارة العليا", demo: "تجريبي", connected: "متصل", not_configured: "غير مُعد", error: "خطأ",
  revoked: "ملغى", disabled: "معطّل", succeeded: "نجح", running: "قيد التشغيل", partial: "جزئي", draft: "مسودة", info: "معلومة", warning: "تحذير", success: "نجاح",
  external_email: "إرسال بريد خارجي", social_publishing: "نشر على التواصل", tender_submission: "تقديم مناقصة",
  financial_commitment: "التزام مالي", contractual_decision: "قرار تعاقدي", paid_ads: "إعلانات مدفوعة",
  client_deliverable: "تسليم للعميل", safety_critical: "حسابات حرجة للسلامة", permanent_deletion: "حذف نهائي",
  external_sharing: "مشاركة خارجية", deliverable_signoff: "اعتماد مُخرج", desktop_modification: "تعديل رسم/موديل على جهازك", profile_update: "تحديث ملف الشركة",
};
export function useEnum() {
  const { lang } = useI18n();
  return (v?: string | null) => (!v ? "—" : lang === "ar" ? ENUM_AR[v] || v.replaceAll("_", " ") : v.replaceAll("_", " "));
}
