"use client";
import { useI18n } from "@/lib/i18n";
import { PageHeader } from "@/components/ui";
import { ChatPanel } from "@/components/chat";

export default function CommandCenter() {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const examples = ar
    ? ["اطلب من مدير المكتب الفني مراجعة المشروع المعماري", "جهّز عرض مناقصة للمشروع الجديد", "ما هي المهام المتأخرة؟", "أعطني ملخص صباح اليوم"]
    : ["Ask the Technical Office Manager to review the architectural project", "Prepare a tender proposal for the new project", "What tasks are overdue?", "Give me this morning's briefing"];
  return (
    <div>
      <PageHeader
        title={`AI OFFICE COMMAND CENTER — ${t("command")}`}
        subtitle={ar ? "اكتب أي تعليمات بالعربية أو الإنجليزية. يوجّهها النظام تلقائياً للموظف أو الإدارة المناسبة، أو لمديرة المشاريع لتقسيمها." : "Write any instruction in Arabic or English. It is routed automatically to the right agent or department, or to the Project Manager to break down."}
      />
      <div className="mb-3 flex flex-wrap gap-2 text-xs text-muted">
        {examples.map((x) => (
          <span key={x} className="rounded-full border border-line bg-panel px-2.5 py-1">{x}</span>
        ))}
      </div>
      <ChatPanel agentId={null} height="h-[calc(100vh-15rem)]" />
    </div>
  );
}
